"""Hidden bidder connections & collusion network detection (Phase 4).

Performs entity resolution on addresses, phones, and emails; builds a NetworkX
bipartite graph (persisted to `graph_nodes`/`graph_edges` so Neo4j can replace it
later); screens for 1-hop and 2-hop bidder links, bid rotation, cover bidding,
and shell-company signals; and exports pyvis subgraphs for the dashboard.
"""

import hashlib
import re
from collections import Counter, defaultdict
from itertools import combinations
from pathlib import Path
from typing import Any, Optional

import networkx as nx
from pyvis.network import Network
from rapidfuzz import fuzz
from sqlalchemy.orm import Session

from project_watch.config.logging import configure_logging, get_logger
from project_watch.config.settings import get_settings
from project_watch.config.thresholds import get_thresholds
from project_watch.db.models import (
    BankAccount,
    Bid,
    Company,
    CompanyDirector,
    Contract,
    Director,
    FlagRecord,
    GraphEdge,
    GraphNode,
)
from project_watch.db.session import get_session_factory
from project_watch.detect.base import Flag, cannot_assess_flag

logger = get_logger(__name__)

ABBREVIATIONS = {
    r"\brd\b": "road",
    r"\bst\b": "street",
    r"\bopp\b": "opposite",
    r"\bnr\b": "near",
    r"\bbldg\b": "building",
    r"\bdist\b": "district",
    r"\bapt\b": "apartment",
}
PIN_RE = re.compile(r"\b\d{6}\b")
PUNCT_RE = re.compile(r"[^\w\s]")


def normalize_address(raw: Optional[str]) -> str:
    """Lowercase, expand abbreviations, strip punctuation and PIN code formatting."""
    if not raw:
        return ""
    text = raw.lower()
    text = PIN_RE.sub("", text)
    text = PUNCT_RE.sub(" ", text)
    for pattern, repl in ABBREVIATIONS.items():
        text = re.sub(pattern, repl, text)
    return " ".join(text.split())


def normalize_phone_e164(raw: Optional[str], default_cc: str = "+91") -> str:
    """Normalize Indian phone numbers to E.164 format (+91XXXXXXXXXX)."""
    if not raw:
        return ""
    digits = re.sub(r"\D", "", raw)
    if len(digits) == 10:
        return f"{default_cc}{digits}"
    if len(digits) == 11 and digits.startswith("0"):
        return f"{default_cc}{digits[1:]}"
    if len(digits) == 12 and digits.startswith("91"):
        return f"+{digits}"
    return f"+{digits}" if digits else ""


def normalize_email(raw: Optional[str]) -> str:
    """Lowercase and strip whitespace from email."""
    return raw.strip().lower() if raw else ""


def _attr_node_id(prefix: str, value: str) -> str:
    digest = hashlib.sha1(value.encode("utf-8")).hexdigest()[:12]
    return f"{prefix}:{digest}"


def build_network_graph(session: Session, persist: bool = True) -> nx.Graph:
    """Build NetworkX bipartite graph of companies and attributes, optionally persisting to DB."""
    cfg = get_thresholds().network
    g = nx.Graph()

    companies = session.query(Company).all()
    directors = {d.din: d for d in session.query(Director).all()}
    comp_dirs = session.query(CompanyDirector).all()
    bank_accounts = session.query(BankAccount).all()

    # Cluster normalized addresses with rapidfuzz token_set_ratio >= threshold
    canonical_addrs: list[str] = []
    comp_addr_cluster: dict[str, str] = {}
    addr_company_counts: Counter[str] = Counter()

    for comp in companies:
        norm = normalize_address(comp.registered_address or comp.address_normalized)
        if not norm:
            continue
        lead_num = norm.split()[0] if norm.split()[0].isdigit() else None
        matched_canon = None
        for canon in canonical_addrs:
            canon_num = canon.split()[0] if canon.split()[0].isdigit() else None
            if lead_num and canon_num and lead_num != canon_num:
                continue
            if fuzz.token_sort_ratio(norm, canon) >= cfg.address_fuzzy_threshold:
                matched_canon = canon
                break
        if matched_canon is None:
            canonical_addrs.append(norm)
            matched_canon = norm
        comp_addr_cluster[comp.company_id] = matched_canon
        addr_company_counts[matched_canon] += 1

    # Add company nodes & attribute nodes/edges
    for comp in companies:
        c_node = f"company:{comp.company_id}"
        g.add_node(c_node, node_type="company", label=comp.name, company_id=comp.company_id)

        if comp.company_id in comp_addr_cluster:
            canon_addr = comp_addr_cluster[comp.company_id]
            is_complex = addr_company_counts[canon_addr] > cfg.commercial_complex_min_companies
            a_node = _attr_node_id("address", canon_addr)
            g.add_node(
                a_node,
                node_type="address",
                label=canon_addr,
                commercial_complex=is_complex,
                company_count=addr_company_counts[canon_addr],
            )
            g.add_edge(c_node, a_node, edge_type="registered_at")

        phone_e164 = normalize_phone_e164(comp.phone)
        if phone_e164:
            p_node = f"phone:{phone_e164}"
            g.add_node(p_node, node_type="phone", label=phone_e164)
            g.add_edge(c_node, p_node, edge_type="uses_phone")

        email_norm = normalize_email(comp.email)
        if email_norm:
            e_node = f"email:{email_norm}"
            g.add_node(e_node, node_type="email", label=email_norm)
            g.add_edge(c_node, e_node, edge_type="uses_email")

    for cd in comp_dirs:
        c_node = f"company:{cd.company_id}"
        d_node = f"director:{cd.din}"
        d_name = directors[cd.din].name if cd.din in directors else cd.din
        g.add_node(d_node, node_type="director", label=f"{d_name} (DIN {cd.din})", din=cd.din)
        if g.has_node(c_node):
            g.add_edge(c_node, d_node, edge_type="has_director")

    for ba in bank_accounts:
        c_node = f"company:{ba.company_id}"
        b_node = f"bank_account:{ba.account_hash}"
        g.add_node(b_node, node_type="bank_account", label=f"Bank:{ba.account_hash[:8]}", synthetic_only=True)
        if g.has_node(c_node):
            g.add_edge(c_node, b_node, edge_type="uses_bank_account")

    if persist:
        session.query(GraphEdge).delete()
        session.query(GraphNode).delete()
        session.flush()
        for node_id, attrs in g.nodes(data=True):
            props = {k: v for k, v in attrs.items() if k not in ("node_type", "label")}
            session.add(
                GraphNode(
                    node_id=node_id,
                    node_type=attrs.get("node_type", "unknown"),
                    label=str(attrs.get("label", node_id))[:255],
                    properties=props,
                )
            )
        session.flush()
        for u, v, attrs in g.edges(data=True):
            session.add(
                GraphEdge(
                    source_id=u,
                    target_id=v,
                    edge_type=attrs.get("edge_type", "related"),
                    properties={},
                )
            )
        session.commit()

    return g


def _format_path(g: nx.Graph, path: list[str]) -> list[dict[str, str]]:
    steps: list[dict[str, str]] = []
    for idx, nid in enumerate(path):
        node_data = g.nodes[nid]
        entry = {
            "node_id": nid,
            "node_type": node_data.get("node_type", ""),
            "label": str(node_data.get("label", nid)),
        }
        if idx + 1 < len(path):
            entry["edge_to_next"] = g.edges[nid, path[idx + 1]].get("edge_type", "")
        steps.append(entry)
    return steps


def _detect_bid_rotation(
    bids_by_tender: dict[str, list[Bid]],
    min_companies: int,
    min_tenders: int,
    max_win_share: float,
) -> dict[str, list[dict[str, Any]]]:
    """Find groups of 3+ companies co-bidding on 5+ tenders with rotating wins."""
    company_tenders: dict[str, set[str]] = defaultdict(set)
    tender_winners: dict[str, str] = {}
    for tid, t_bids in bids_by_tender.items():
        for b in t_bids:
            company_tenders[b.company_id].add(tid)
            if b.is_winner:
                tender_winners[tid] = b.company_id

    # Candidate companies active in >= min_tenders
    active = sorted(cid for cid, tids in company_tenders.items() if len(tids) >= min_tenders)
    ring_by_tender: dict[str, list[dict[str, Any]]] = defaultdict(list)

    # Check groups of size min_companies..min(6, len(active))
    # Build co-bidding clusters via maximal shared tender sets
    seen_groups: set[tuple[str, ...]] = set()
    for size in range(min(len(active), 5), min_companies - 1, -1):
        for group in combinations(active, size):
            if any(set(group).issubset(set(sg)) for sg in seen_groups):
                continue
            shared_tenders = set.intersection(*(company_tenders[c] for c in group))
            if len(shared_tenders) < min_tenders:
                continue
            win_counts = Counter(
                tender_winners[tid]
                for tid in shared_tenders
                if tender_winners.get(tid) in group
            )
            total_group_wins = sum(win_counts.values())
            if total_group_wins < min_tenders or len(win_counts) < min_companies:
                continue
            top_share = max(win_counts.values()) / total_group_wins
            if top_share <= max_win_share:
                seen_groups.add(group)
                info = {
                    "ring_companies": list(group),
                    "shared_tender_count": len(shared_tenders),
                    "win_distribution": dict(win_counts),
                    "max_win_share": round(top_share, 4),
                }
                for tid in shared_tenders:
                    ring_by_tender[tid].append(info)
    return ring_by_tender


def detect_bidder_network(
    session: Session,
    contract_ids: Optional[list[str]] = None,
    persist_graph: bool = True,
) -> list[Flag]:
    """Detect hidden bidder connections, bid rotation, cover bidding, and shell signals.

    Inputs:
        session: SQLAlchemy session.
        contract_ids: Optional subset of `contract_id`s to evaluate.
        persist_graph: Whether to persist `graph_nodes` and `graph_edges`.

    Outputs:
        List of `Flag` objects (`module="network"`).

    Thresholds (from `config/thresholds.yaml`):
        - `network.address_fuzzy_threshold` (90.0)
        - `network.commercial_complex_min_companies` (10)
        - `network.commercial_complex_weight_factor` (0.3)
        - `network.max_company_hops` (2)
        - `network.bid_rotation_min_companies` (3)
        - `network.bid_rotation_min_tenders` (5)
        - `network.bid_rotation_win_share_max` (0.55)
        - `network.cover_bidder_min_bids` (8)
        - `network.shell_company_max_age_days` (180)
    """
    cfg = get_thresholds().network
    g = build_network_graph(session, persist=persist_graph)

    query = session.query(Contract)
    if contract_ids is not None:
        query = query.filter(Contract.contract_id.in_(contract_ids))
    contracts = query.all()

    all_bids = session.query(Bid).all()
    bids_by_tender: dict[str, list[Bid]] = defaultdict(list)
    company_bid_stats: dict[str, dict[str, int]] = defaultdict(lambda: {"bids": 0, "wins": 0})
    for b in all_bids:
        bids_by_tender[b.tender_id].append(b)
        company_bid_stats[b.company_id]["bids"] += 1
        if b.is_winner:
            company_bid_stats[b.company_id]["wins"] += 1

    companies_by_id = {c.company_id: c for c in session.query(Company).all()}
    cover_bidders = {
        cid
        for cid, st in company_bid_stats.items()
        if st["bids"] >= cfg.cover_bidder_min_bids and st["wins"] == 0
    }
    rotation_by_tender = _detect_bid_rotation(
        bids_by_tender,
        min_companies=cfg.bid_rotation_min_companies,
        min_tenders=cfg.bid_rotation_min_tenders,
        max_win_share=cfg.bid_rotation_win_share_max,
    )

    attr_to_flag = {
        "director": ("shared_director", 4, 15.0),
        "bank_account": ("shared_bank_account", 5, 20.0),
        "phone": ("shared_phone", 4, 12.0),
        "email": ("shared_email", 4, 12.0),
        "address": ("shared_address", 3, 10.0),
    }

    flags: list[Flag] = []
    for contract in contracts:
        if not contract.tender_id:
            flags.append(cannot_assess_flag(contract.contract_id, "network", "No linked tender_id"))
            continue

        t_bids = bids_by_tender.get(contract.tender_id, [])
        if len(t_bids) < 2:
            flags.append(
                cannot_assess_flag(
                    contract.contract_id,
                    "network",
                    f"Fewer than 2 bidders on tender {contract.tender_id}",
                )
            )
            continue

        bidders = sorted({b.company_id for b in t_bids})

        # 1. Pairwise graph connections within max_company_hops (<= 4 bipartite edges)
        max_bipartite_len = cfg.max_company_hops * 2
        for c1, c2 in combinations(bidders, 2):
            n1, n2 = f"company:{c1}", f"company:{c2}"
            if not (g.has_node(n1) and g.has_node(n2)):
                continue
            if not nx.has_path(g, n1, n2):
                continue
            dist = nx.shortest_path_length(g, n1, n2)
            if dist > max_bipartite_len:
                continue

            if dist == 2:
                # Direct shared attribute(s)
                common_attrs = sorted(set(g.neighbors(n1)) & set(g.neighbors(n2)))
                for attr_id in common_attrs:
                    atype = g.nodes[attr_id].get("node_type", "")
                    if atype not in attr_to_flag:
                        continue
                    ftype, sev, score = attr_to_flag[atype]
                    is_complex = bool(g.nodes[attr_id].get("commercial_complex", False))
                    if atype == "address" and is_complex:
                        sev = max(1, sev - 2)
                        score = round(score * cfg.commercial_complex_weight_factor, 2)
                    path = _format_path(g, [n1, attr_id, n2])
                    flags.append(
                        Flag(
                            contract_id=contract.contract_id,
                            module="network",
                            flag_type=ftype,
                            severity=sev,
                            score_contribution=score,
                            evidence={
                                "company_a": c1,
                                "company_b": c2,
                                "attribute_type": atype,
                                "attribute_label": g.nodes[attr_id].get("label"),
                                "commercial_complex": is_complex,
                                "path": path,
                                "hops": 1,
                            },
                            explanation=(
                                f"Bidders {c1} and {c2} share {atype} "
                                f"({g.nodes[attr_id].get('label')})."
                            ),
                        )
                    )
            else:
                # 2-hop indirect link
                sp = nx.shortest_path(g, n1, n2)
                flags.append(
                    Flag(
                        contract_id=contract.contract_id,
                        module="network",
                        flag_type="indirect_link",
                        severity=3,
                        score_contribution=8.0,
                        evidence={
                            "company_a": c1,
                            "company_b": c2,
                            "path": _format_path(g, sp),
                            "hops": dist // 2,
                        },
                        explanation=(
                            f"Bidders {c1} and {c2} are indirectly connected within "
                            f"{dist // 2} company hops."
                        ),
                    )
                )

        # 2. Bid rotation screen
        for ring_info in rotation_by_tender.get(contract.tender_id, []):
            flags.append(
                Flag(
                    contract_id=contract.contract_id,
                    module="network",
                    flag_type="bid_rotation",
                    severity=5,
                    score_contribution=18.0,
                    evidence={
                        **ring_info,
                        "thresholds": {
                            "min_companies": cfg.bid_rotation_min_companies,
                            "min_tenders": cfg.bid_rotation_min_tenders,
                            "max_win_share": cfg.bid_rotation_win_share_max,
                        },
                    },
                    explanation=(
                        f"Bid rotation ring of {len(ring_info['ring_companies'])} companies "
                        f"co-bid across {ring_info['shared_tender_count']} tenders with rotating wins."
                    ),
                )
            )

        # 3. Cover bidder screen
        for cid in bidders:
            if cid in cover_bidders:
                st = company_bid_stats[cid]
                flags.append(
                    Flag(
                        contract_id=contract.contract_id,
                        module="network",
                        flag_type="cover_bidder",
                        severity=3,
                        score_contribution=8.0,
                        evidence={
                            "company_id": cid,
                            "total_bids": st["bids"],
                            "total_wins": st["wins"],
                            "threshold_min_bids": cfg.cover_bidder_min_bids,
                        },
                        explanation=(
                            f"Bidder {cid} has {st['bids']} bids and 0 wins in the dataset "
                            f"(cover-bidding signal)."
                        ),
                    )
                )

        # 4. Shell company signal on contractor
        winner_cid = contract.contractor_company_id
        if winner_cid and winner_cid in companies_by_id:
            comp = companies_by_id[winner_cid]
            reasons: list[str] = []
            age_days: Optional[int] = None
            if comp.incorporation_date and contract.tender_date:
                age_days = (contract.tender_date - comp.incorporation_date).days
                if age_days < cfg.shell_company_max_age_days:
                    reasons.append(f"incorporated {age_days} days before tender")
            addr_low = (comp.registered_address or "").lower()
            matched_kw = [kw for kw in cfg.shell_residential_keywords if kw in addr_low]
            if matched_kw:
                reasons.append(f"residential address keywords: {matched_kw}")
            if reasons:
                flags.append(
                    Flag(
                        contract_id=contract.contract_id,
                        module="network",
                        flag_type="shell_signal",
                        severity=4,
                        score_contribution=12.0,
                        evidence={
                            "company_id": winner_cid,
                            "incorporation_date": comp.incorporation_date.isoformat()
                            if comp.incorporation_date
                            else None,
                            "tender_date": contract.tender_date.isoformat()
                            if contract.tender_date
                            else None,
                            "age_days": age_days,
                            "matched_keywords": matched_kw,
                            "threshold_max_age_days": cfg.shell_company_max_age_days,
                        },
                        explanation=f"Winner {winner_cid} shows shell-company signals: {'; '.join(reasons)}.",
                    )
                )

    return flags


def export_contract_subgraph_html(
    session: Session,
    contract_id: str,
    output_path: Optional[Path] = None,
) -> Path:
    """Export a pyvis interactive HTML subgraph around `contract_id`'s bidders."""
    settings = get_settings()
    out = output_path or (settings.processed_data_dir / "graphs" / f"{contract_id}.html")
    out.parent.mkdir(parents=True, exist_ok=True)

    g = build_network_graph(session, persist=False)
    contract = session.get(Contract, contract_id)
    seed_nodes: set[str] = set()
    if contract and contract.tender_id:
        for b in session.query(Bid).filter_by(tender_id=contract.tender_id).all():
            nid = f"company:{b.company_id}"
            if g.has_node(nid):
                seed_nodes.add(nid)

    sub_nodes: set[str] = set(seed_nodes)
    for sn in seed_nodes:
        for nbr in g.neighbors(sn):
            sub_nodes.add(nbr)
            for nbr2 in g.neighbors(nbr):
                sub_nodes.add(nbr2)

    sub = g.subgraph(sub_nodes)
    net = Network(height="500px", width="100%", bgcolor="#ffffff", font_color="#222222")
    color_map = {
        "company": "#2563eb",
        "director": "#dc2626",
        "address": "#d97706",
        "phone": "#7c3aed",
        "email": "#059669",
        "bank_account": "#db2777",
    }
    for nid, attrs in sub.nodes(data=True):
        ntype = attrs.get("node_type", "unknown")
        net.add_node(
            nid,
            label=str(attrs.get("label", nid)),
            color=color_map.get(ntype, "#6b7280"),
            title=f"{ntype}: {attrs.get('label', nid)}",
        )
    for u, v, attrs in sub.edges(data=True):
        net.add_edge(u, v, label=attrs.get("edge_type", ""))

    net.save_graph(str(out))
    return out


def run_and_persist(session: Session) -> list[Flag]:
    """Run bidder network detection and persist flags to `flags` table."""
    session.query(FlagRecord).filter(FlagRecord.module == "network").delete()
    flags = detect_bidder_network(session, persist_graph=True)
    for f in flags:
        session.add(
            FlagRecord(
                contract_id=f.contract_id,
                module=f.module,
                flag_type=f.flag_type,
                severity=f.severity,
                score_contribution=f.score_contribution,
                evidence=f.evidence,
                explanation=f.explanation,
            )
        )
    session.commit()
    logger.info("Persisted %d network flags.", len(flags))
    return flags


if __name__ == "__main__":
    configure_logging()
    SessionLocal = get_session_factory()
    with SessionLocal() as db_session:
        run_and_persist(db_session)
