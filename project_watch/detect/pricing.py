"""Pricing anomaly & bid-rigging screens (Phase 5).

Computes per-tender pricing screens against a peer group (same district, scheme,
and year; falling back to state-wide peers when fewer than `min_peer_group_size`
peers exist): bid-to-estimate ratio, coefficient of variation, relative difference,
single bidder, repeated same-bidder sets, and unit-rate outliers.
"""

import statistics
from collections import Counter, defaultdict
from typing import Any, Optional

import numpy as np
from sqlalchemy.orm import Session

from project_watch.config.logging import configure_logging, get_logger
from project_watch.config.thresholds import get_thresholds
from project_watch.db.models import Bid, Contract, FlagRecord
from project_watch.db.session import get_session_factory
from project_watch.detect.base import Flag, cannot_assess_flag

logger = get_logger(__name__)


def _contract_year(c: Contract) -> Optional[int]:
    if c.tender_date:
        return c.tender_date.year
    if c.award_date:
        return c.award_date.year
    return None


def _compute_contract_metrics(
    c: Contract,
    bids: list[Bid],
) -> dict[str, Any]:
    amounts = sorted(b.bid_amount for b in bids if b.bid_amount > 0)
    n_bids = len(amounts)
    lowest = amounts[0] if n_bids >= 1 else None
    bid_to_est = (lowest / c.estimated_cost) if (lowest and c.estimated_cost > 0) else None
    cv = (statistics.stdev(amounts) / statistics.mean(amounts)) if n_bids >= 2 and statistics.mean(amounts) > 0 else None

    rel_diff: Optional[float] = None
    if n_bids >= 3:
        losing = amounts[1:]
        losing_std = statistics.stdev(losing) if len(losing) >= 2 else 0.0
        if losing_std > 0:
            rel_diff = (amounts[1] - amounts[0]) / losing_std

    unit_rate = (
        (c.awarded_cost / c.road_length_km)
        if (c.awarded_cost and c.road_length_km > 0)
        else ((lowest / c.road_length_km) if (lowest and c.road_length_km > 0) else None)
    )

    return {
        "n_bids": n_bids,
        "lowest": lowest,
        "bid_to_est": bid_to_est,
        "cv": cv,
        "rel_diff": rel_diff,
        "unit_rate": unit_rate,
        "bidder_set": frozenset(b.company_id for b in bids),
    }


def detect_pricing_anomalies(
    session: Session,
    contract_ids: Optional[list[str]] = None,
) -> list[Flag]:
    """Screen contracts for bid-rigging and pricing anomalies against peer groups.

    Inputs:
        session: SQLAlchemy session.
        contract_ids: Optional subset of `contract_id`s to return flags for.
            Peer statistics are always computed across all contracts in the session.

    Outputs:
        List of `Flag` objects (`module="pricing"`).

    Thresholds (from `config/thresholds.yaml`):
        - `pricing.min_peer_group_size` (10)
        - `pricing.bid_to_estimate_min` (0.98) & `bid_to_estimate_peer_median_max` (0.90)
        - `pricing.cv_peer_percentile` (10.0)
        - `pricing.rel_diff_peer_percentile` (90.0)
        - `pricing.single_bidder_count` (1)
        - `pricing.repeated_bidders_min_tenders` (3)
        - `pricing.unit_rate_peer_percentile` (95.0)
    """
    cfg = get_thresholds().pricing
    all_contracts = session.query(Contract).all()
    all_bids = session.query(Bid).all()
    bids_by_tender: dict[str, list[Bid]] = defaultdict(list)
    for b in all_bids:
        bids_by_tender[b.tender_id].append(b)

    metrics_by_cid: dict[str, dict[str, Any]] = {}
    bidder_set_counts: Counter[frozenset[str]] = Counter()
    for c in all_contracts:
        t_bids = bids_by_tender.get(c.tender_id, []) if c.tender_id else []
        m = _compute_contract_metrics(c, t_bids)
        metrics_by_cid[c.contract_id] = m
        if len(m["bidder_set"]) >= 2:
            bidder_set_counts[m["bidder_set"]] += 1

    target_set = set(contract_ids) if contract_ids is not None else None
    flags: list[Flag] = []

    for c in all_contracts:
        if target_set is not None and c.contract_id not in target_set:
            continue

        m = metrics_by_cid[c.contract_id]
        if not c.tender_id or m["n_bids"] == 0 or c.estimated_cost <= 0:
            flags.append(
                cannot_assess_flag(
                    c.contract_id,
                    "pricing",
                    "Missing tender_id, bids, or positive estimated_cost",
                )
            )
            continue

        # Build peer group: same district, scheme, year; fallback to state-wide
        yr = _contract_year(c)
        peers = [
            p
            for p in all_contracts
            if p.contract_id != c.contract_id
            and p.district == c.district
            and p.scheme == c.scheme
            and _contract_year(p) == yr
        ]
        peer_scope = "district_scheme_year"
        if len(peers) < cfg.min_peer_group_size:
            peers = [
                p
                for p in all_contracts
                if p.contract_id != c.contract_id
                and p.state == c.state
                and p.scheme == c.scheme
            ]
            peer_scope = "state_wide_fallback"

        peer_metrics = [metrics_by_cid[p.contract_id] for p in peers]

        # 1. Single bidder
        if m["n_bids"] <= cfg.single_bidder_count:
            flags.append(
                Flag(
                    contract_id=c.contract_id,
                    module="pricing",
                    flag_type="single_bidder",
                    severity=4,
                    score_contribution=10.0,
                    evidence={
                        "n_bidders": m["n_bids"],
                        "threshold": cfg.single_bidder_count,
                        "peer_scope": peer_scope,
                    },
                    explanation=f"Only {m['n_bids']} bidder participated on tender {c.tender_id}.",
                )
            )

        # 2. Bid-to-estimate ratio
        peer_b2e = [pm["bid_to_est"] for pm in peer_metrics if pm["bid_to_est"] is not None]
        if m["bid_to_est"] is not None and peer_b2e:
            peer_med = float(np.median(peer_b2e))
            if m["bid_to_est"] >= cfg.bid_to_estimate_min and peer_med < cfg.bid_to_estimate_peer_median_max:
                flags.append(
                    Flag(
                        contract_id=c.contract_id,
                        module="pricing",
                        flag_type="bid_to_estimate",
                        severity=3,
                        score_contribution=8.0,
                        evidence={
                            "bid_to_estimate": round(m["bid_to_est"], 4),
                            "peer_median": round(peer_med, 4),
                            "peer_scope": peer_scope,
                            "thresholds": {
                                "min_ratio": cfg.bid_to_estimate_min,
                                "peer_median_max": cfg.bid_to_estimate_peer_median_max,
                            },
                        },
                        explanation=(
                            f"Winning bid/estimate ratio ({m['bid_to_est']:.2f}) >= {cfg.bid_to_estimate_min} "
                            f"while {peer_scope} peer median is {peer_med:.2f}."
                        ),
                    )
                )

        # 3. Low coefficient of variation (CV)
        peer_cvs = [pm["cv"] for pm in peer_metrics if pm["cv"] is not None]
        if m["cv"] is not None and len(peer_cvs) >= 3:
            p10 = float(np.percentile(peer_cvs, cfg.cv_peer_percentile))
            if m["cv"] < p10:
                flags.append(
                    Flag(
                        contract_id=c.contract_id,
                        module="pricing",
                        flag_type="low_bid_cv",
                        severity=4,
                        score_contribution=15.0,
                        evidence={
                            "cv": round(m["cv"], 5),
                            "peer_p10": round(p10, 5),
                            "peer_scope": peer_scope,
                            "threshold_percentile": cfg.cv_peer_percentile,
                        },
                        explanation=(
                            f"Bid CV ({m['cv']:.4f}) is below the {cfg.cv_peer_percentile:.0f}th "
                            f"percentile of peers ({p10:.4f})."
                        ),
                    )
                )

        # 4. Relative difference
        peer_rds = [pm["rel_diff"] for pm in peer_metrics if pm["rel_diff"] is not None]
        if m["rel_diff"] is not None and len(peer_rds) >= 3:
            p90 = float(np.percentile(peer_rds, cfg.rel_diff_peer_percentile))
            if m["rel_diff"] > p90:
                flags.append(
                    Flag(
                        contract_id=c.contract_id,
                        module="pricing",
                        flag_type="relative_difference",
                        severity=3,
                        score_contribution=7.0,
                        evidence={
                            "relative_difference": round(m["rel_diff"], 4),
                            "peer_p90": round(p90, 4),
                            "peer_scope": peer_scope,
                            "threshold_percentile": cfg.rel_diff_peer_percentile,
                        },
                        explanation=(
                            f"Relative bid gap ({m['rel_diff']:.2f}) exceeds peer "
                            f"{cfg.rel_diff_peer_percentile:.0f}th percentile ({p90:.2f})."
                        ),
                    )
                )

        # 5. Repeated same bidders
        rep_count = bidder_set_counts.get(m["bidder_set"], 0)
        if rep_count >= cfg.repeated_bidders_min_tenders:
            flags.append(
                Flag(
                    contract_id=c.contract_id,
                    module="pricing",
                    flag_type="repeated_same_bidders",
                    severity=4,
                    score_contribution=9.0,
                    evidence={
                        "bidder_set": sorted(m["bidder_set"]),
                        "tender_count": rep_count,
                        "threshold": cfg.repeated_bidders_min_tenders,
                    },
                    explanation=(
                        f"Exact same {len(m['bidder_set'])} bidders appeared together on "
                        f"{rep_count} tenders."
                    ),
                )
            )

        # 6. Unit rate outlier (awarded cost per km)
        peer_rates = [pm["unit_rate"] for pm in peer_metrics if pm["unit_rate"] is not None]
        if m["unit_rate"] is not None and len(peer_rates) >= 3:
            p95 = float(np.percentile(peer_rates, cfg.unit_rate_peer_percentile))
            if m["unit_rate"] > p95:
                flags.append(
                    Flag(
                        contract_id=c.contract_id,
                        module="pricing",
                        flag_type="unit_rate_outlier",
                        severity=4,
                        score_contribution=10.0,
                        evidence={
                            "cost_per_km": round(m["unit_rate"], 2),
                            "peer_p95": round(p95, 2),
                            "peer_scope": peer_scope,
                            "threshold_percentile": cfg.unit_rate_peer_percentile,
                        },
                        explanation=(
                            f"Cost per km ({m['unit_rate']:,.0f} INR/km) exceeds peer "
                            f"{cfg.unit_rate_peer_percentile:.0f}th percentile ({p95:,.0f} INR/km)."
                        ),
                    )
                )

    return flags


def run_and_persist(session: Session) -> list[Flag]:
    """Run pricing anomaly detection and persist flags to `flags` table."""
    session.query(FlagRecord).filter(FlagRecord.module == "pricing").delete()
    flags = detect_pricing_anomalies(session)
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
    logger.info("Persisted %d pricing flags.", len(flags))
    return flags


if __name__ == "__main__":
    configure_logging()
    SessionLocal = get_session_factory()
    with SessionLocal() as db_session:
        run_and_persist(db_session)
