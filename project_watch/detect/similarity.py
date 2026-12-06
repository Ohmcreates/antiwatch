"""Tender document similarity detection (Phase 3).

Removes issuer-level boilerplate, indexes non-template bid texts with MinHash/LSH
on 5-character shingles to avoid O(n^2) embedding calls, and evaluates candidate
pairs using Jaccard, TF-IDF cosine, sentence-embedding cosine, PDF metadata, and
shared distinctive typos.
"""

import json
import re
from collections import defaultdict
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from typing import Any, Optional

from datasketch import MinHash, MinHashLSH
from rapidfuzz import fuzz
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity
from sqlalchemy.orm import Session

from project_watch.config.logging import configure_logging, get_logger
from project_watch.config.thresholds import get_thresholds
from project_watch.db.models import Bid, Contract, FlagRecord, Tender
from project_watch.db.session import get_session_factory
from project_watch.detect.base import Flag, cannot_assess_flag

logger = get_logger(__name__)

PAGE_MARKER_RE = re.compile(r"^---\s*PAGE\s+\d+\s*---$", re.MULTILINE)
WORD_RE = re.compile(r"[a-z]{5,}")


def _clean_and_split_paragraphs(text: str) -> list[str]:
    cleaned = PAGE_MARKER_RE.sub("", text)
    paras = [p.strip() for p in re.split(r"\n\s*\n+|\n", cleaned) if p.strip()]
    return paras


def _normalize_para(p: str) -> str:
    return " ".join(p.lower().split())


def _char_shingles(text: str, k: int = 5) -> set[str]:
    norm = " ".join(text.lower().split())
    if len(norm) < k:
        return {norm} if norm else set()
    return {norm[i : i + k] for i in range(len(norm) - k + 1)}


def _build_minhash(shingles: set[str], num_perm: int) -> MinHash:
    mh = MinHash(num_perm=num_perm)
    for s in shingles:
        mh.update(s.encode("utf-8"))
    return mh


@lru_cache(maxsize=1)
def _get_sentence_model() -> Any:
    """Lazy-load SentenceTransformer('all-MiniLM-L6-v2'); return None if unavailable offline."""
    try:
        from sentence_transformers import SentenceTransformer

        return SentenceTransformer("all-MiniLM-L6-v2", local_files_only=True)
    except Exception as exc:
        logger.warning(
            "SentenceTransformer all-MiniLM-L6-v2 unavailable locally (%s); "
            "falling back to TF-IDF cosine for semantic score.",
            exc,
        )
        return None


def _compute_embedding_cosine(text_a: str, text_b: str, fallback_tfidf: float) -> float:
    model = _get_sentence_model()
    if model is None:
        return fallback_tfidf
    embs = model.encode([text_a, text_b], normalize_embeddings=True)
    return float(embs[0] @ embs[1])


def _load_bid_text(bid: Bid) -> str:
    if not bid.document_path:
        return ""
    path = Path(bid.document_path)
    if not path.exists():
        return ""
    if path.suffix.lower() == ".pdf":
        # Check extracted text path first
        txt_candidate = Path("data/processed/text") / f"{bid.bid_id}.txt"
        if txt_candidate.exists():
            return txt_candidate.read_text(encoding="utf-8", errors="replace")
        return ""
    return path.read_text(encoding="utf-8", errors="replace")


def _load_pdf_metadata(bid: Bid) -> dict[str, Any]:
    if not bid.document_path:
        return {}
    path = Path(bid.document_path)
    meta_sidecar = path.with_suffix(".meta.json")
    if meta_sidecar.exists():
        try:
            return json.loads(meta_sidecar.read_text(encoding="utf-8"))
        except Exception:
            return {}
    if path.exists() and path.suffix.lower() == ".pdf":
        try:
            import fitz

            doc = fitz.open(str(path))
            meta = dict(doc.metadata or {})
            doc.close()
            return meta
        except Exception:
            return {}
    return {}


def _parse_pdf_dt(raw: Optional[str]) -> Optional[datetime]:
    if not raw:
        return None
    cleaned = raw.strip()
    if cleaned.startswith("D:"):
        cleaned = cleaned[2:16]
        try:
            return datetime.strptime(cleaned, "%Y%m%d%H%M%S")
        except ValueError:
            pass
    try:
        return datetime.fromisoformat(cleaned.replace("Z", "+00:00")).replace(tzinfo=None)
    except ValueError:
        return None


def _extract_boilerplate_templates(
    bid_paras_by_issuer: dict[str, dict[str, list[str]]],
    doc_freq_ratio: float,
) -> dict[str, list[str]]:
    """Identify boilerplate paragraphs appearing in > doc_freq_ratio of tenders per issuer."""
    templates: dict[str, list[str]] = {}
    for issuer, tender_map in bid_paras_by_issuer.items():
        n_tenders = len(tender_map)
        if n_tenders < 2:
            templates[issuer] = []
            continue
        para_tender_counts: dict[str, int] = defaultdict(int)
        for paras_list in tender_map.values():
            seen_in_tender = {_normalize_para(p) for p in paras_list}
            for np in seen_in_tender:
                para_tender_counts[np] += 1
        templates[issuer] = [
            np
            for np, count in para_tender_counts.items()
            if (count / n_tenders) > doc_freq_ratio
        ]
    return templates


def _strip_boilerplate(
    paragraphs: list[str],
    template_paras: list[str],
    sim_threshold: float,
) -> list[str]:
    if not template_paras:
        return paragraphs
    kept: list[str] = []
    for p in paragraphs:
        np = _normalize_para(p)
        if any(fuzz.ratio(np, tpl) / 100.0 >= sim_threshold for tpl in template_paras):
            continue
        kept.append(p)
    return kept


def _top_matching_paragraphs(
    paras_a: list[str], paras_b: list[str], top_k: int = 5
) -> list[dict[str, Any]]:
    pairs: list[dict[str, Any]] = []
    for pa in paras_a:
        best_score = 0.0
        best_pb = ""
        for pb in paras_b:
            score = fuzz.token_set_ratio(pa, pb) / 100.0
            if score > best_score:
                best_score = score
                best_pb = pb
        if best_pb and best_score >= 0.5:
            pairs.append(
                {
                    "bid_a_paragraph": pa[:300],
                    "bid_b_paragraph": best_pb[:300],
                    "similarity": round(best_score, 4),
                }
            )
    pairs.sort(key=lambda x: x["similarity"], reverse=True)
    return pairs[:top_k]


def detect_document_similarity(
    session: Session,
    contract_ids: Optional[list[str]] = None,
) -> list[Flag]:
    """Detect copied or suspiciously similar bid documents across contracts.

    Inputs:
        session: SQLAlchemy session with `Contract`, `Tender`, and `Bid` records.
        contract_ids: Optional subset of `contract_id`s to evaluate.

    Outputs:
        List of `Flag` objects (`module="similarity"`). Emits `cannot_assess` when
        a contract has fewer than 2 readable bid documents.

    Thresholds (from `config/thresholds.yaml`):
        - `similarity.boilerplate_doc_freq_ratio` (default 0.60)
        - `similarity.boilerplate_sim_threshold` (default 0.90)
        - `similarity.jaccard` (default 0.80)
        - `similarity.embedding_cosine` (default 0.90)
        - `similarity.metadata_time_window_hours` (default 24)
        - `similarity.min_shared_typos` (default 3)
    """
    cfg = get_thresholds().similarity
    query = session.query(Contract)
    if contract_ids is not None:
        query = query.filter(Contract.contract_id.in_(contract_ids))
    contracts = query.all()

    tender_to_contract: dict[str, str] = {
        c.tender_id: c.contract_id for c in contracts if c.tender_id
    }
    tenders_by_id: dict[str, Tender] = {
        t.tender_id: t
        for t in session.query(Tender).filter(Tender.tender_id.in_(tender_to_contract.keys())).all()
    }
    bids = (
        session.query(Bid)
        .filter(Bid.tender_id.in_(tender_to_contract.keys()))
        .all()
    )
    bids_by_tender: dict[str, list[Bid]] = defaultdict(list)
    for b in bids:
        bids_by_tender[b.tender_id].append(b)

    # 1. Load raw paragraphs & build issuer boilerplate templates
    raw_paras: dict[str, list[str]] = {}
    bid_paras_by_issuer: dict[str, dict[str, list[str]]] = defaultdict(lambda: defaultdict(list))
    for b in bids:
        text = _load_bid_text(b)
        paras = _clean_and_split_paragraphs(text)
        raw_paras[b.bid_id] = paras
        issuer = tenders_by_id[b.tender_id].issuing_dept if b.tender_id in tenders_by_id else "default"
        bid_paras_by_issuer[issuer][b.tender_id].extend(paras)

    templates = _extract_boilerplate_templates(bid_paras_by_issuer, cfg.boilerplate_doc_freq_ratio)

    # 2. Strip boilerplate and compute rare corpus tokens (for distinctive typo detection)
    non_template_paras: dict[str, list[str]] = {}
    non_template_text: dict[str, str] = {}
    word_tender_freq: dict[str, set[str]] = defaultdict(set)

    for b in bids:
        issuer = tenders_by_id[b.tender_id].issuing_dept if b.tender_id in tenders_by_id else "default"
        kept = _strip_boilerplate(raw_paras[b.bid_id], templates.get(issuer, []), cfg.boilerplate_sim_threshold)
        non_template_paras[b.bid_id] = kept
        joined = "\n".join(kept)
        non_template_text[b.bid_id] = joined
        for w in set(WORD_RE.findall(joined.lower())):
            word_tender_freq[w].add(b.tender_id)

    rare_words = {w for w, tids in word_tender_freq.items() if len(tids) == 1}

    # 3. Build MinHash LSH index on 5-char shingles of non-template text
    lsh = MinHashLSH(threshold=cfg.jaccard, num_perm=cfg.minhash_num_perm)
    minhashes: dict[str, MinHash] = {}
    shingles_map: dict[str, set[str]] = {}

    for b in bids:
        txt = non_template_text[b.bid_id]
        if len(txt) < cfg.min_token_length:
            continue
        shingles = _char_shingles(txt, k=cfg.shingle_size)
        if not shingles:
            continue
        mh = _build_minhash(shingles, cfg.minhash_num_perm)
        minhashes[b.bid_id] = mh
        shingles_map[b.bid_id] = shingles
        lsh.insert(b.bid_id, mh)

    # 4. Evaluate contracts
    flags: list[Flag] = []
    for contract in contracts:
        if not contract.tender_id:
            flags.append(cannot_assess_flag(contract.contract_id, "similarity", "Contract has no linked tender_id"))
            continue

        t_bids = bids_by_tender.get(contract.tender_id, [])
        readable_bids = [b for b in t_bids if len(non_template_text.get(b.bid_id, "")) >= cfg.min_token_length]
        if len(readable_bids) < 2:
            flags.append(
                cannot_assess_flag(
                    contract.contract_id,
                    "similarity",
                    f"Fewer than 2 readable non-template bid documents ({len(readable_bids)} found)",
                )
            )
            continue

        bid_lookup = {b.bid_id: b for b in readable_bids}
        candidate_pairs: set[tuple[str, str]] = set()

        # LSH candidates within the same tender
        for b in readable_bids:
            if b.bid_id not in minhashes:
                continue
            matches = lsh.query(minhashes[b.bid_id])
            for m_id in matches:
                if m_id != b.bid_id and m_id in bid_lookup:
                    pair = tuple(sorted((b.bid_id, m_id)))
                    candidate_pairs.add((pair[0], pair[1]))

        # Also check lightweight metadata & typo signals within the same tender
        for i in range(len(readable_bids)):
            for j in range(i + 1, len(readable_bids)):
                ba, bb = readable_bids[i], readable_bids[j]
                pair = tuple(sorted((ba.bid_id, bb.bid_id)))
                if (pair[0], pair[1]) in candidate_pairs:
                    continue
                meta_a, meta_b = _load_pdf_metadata(ba), _load_pdf_metadata(bb)
                if meta_a.get("author") and meta_a.get("author") == meta_b.get("author"):
                    candidate_pairs.add((pair[0], pair[1]))
                    continue
                words_a = set(WORD_RE.findall(non_template_text[ba.bid_id].lower())) & rare_words
                words_b = set(WORD_RE.findall(non_template_text[bb.bid_id].lower())) & rare_words
                if len(words_a & words_b) >= cfg.min_shared_typos:
                    candidate_pairs.add((pair[0], pair[1]))

        for bid_a_id, bid_b_id in sorted(candidate_pairs):
            ba, bb = bid_lookup[bid_a_id], bid_lookup[bid_b_id]
            txt_a, txt_b = non_template_text[bid_a_id], non_template_text[bid_b_id]

            sh_a = shingles_map.get(bid_a_id, set())
            sh_b = shingles_map.get(bid_b_id, set())
            jaccard = len(sh_a & sh_b) / len(sh_a | sh_b) if (sh_a and sh_b) else 0.0

            vec = TfidfVectorizer()
            tfidf_mat = vec.fit_transform([txt_a, txt_b])
            tfidf_cos = float(cosine_similarity(tfidf_mat[0:1], tfidf_mat[1:2])[0][0])

            emb_cos = _compute_embedding_cosine(txt_a, txt_b, fallback_tfidf=tfidf_cos)

            meta_a, meta_b = _load_pdf_metadata(ba), _load_pdf_metadata(bb)
            author_a, author_b = (meta_a.get("author") or "").strip(), (meta_b.get("author") or "").strip()
            dt_a = _parse_pdf_dt(meta_a.get("creationDate"))
            dt_b = _parse_pdf_dt(meta_b.get("creationDate"))
            metadata_match = bool(
                author_a
                and author_a == author_b
                and dt_a is not None
                and dt_b is not None
                and abs((dt_a - dt_b).total_seconds()) <= cfg.metadata_time_window_hours * 3600
            )

            words_a = set(WORD_RE.findall(txt_a.lower())) & rare_words
            words_b = set(WORD_RE.findall(txt_b.lower())) & rare_words
            shared_typos = sorted(words_a & words_b)

            triggered = (
                jaccard >= cfg.jaccard
                or emb_cos >= cfg.embedding_cosine
                or metadata_match
                or len(shared_typos) >= cfg.min_shared_typos
            )
            if not triggered:
                continue

            top_paras = _top_matching_paragraphs(
                non_template_paras[bid_a_id], non_template_paras[bid_b_id], top_k=5
            )
            flag_type = "copied_bid_document"
            if jaccard < cfg.jaccard and emb_cos < cfg.embedding_cosine:
                flag_type = "metadata_author_time_match" if metadata_match else "shared_distinctive_typos"

            severity = 5 if (jaccard >= 0.9 or emb_cos >= 0.95) else 4
            score_contrib = 20.0 if severity == 5 else 15.0

            flags.append(
                Flag(
                    contract_id=contract.contract_id,
                    module="similarity",
                    flag_type=flag_type,
                    severity=severity,
                    score_contribution=score_contrib,
                    evidence={
                        "bid_a": bid_a_id,
                        "bid_b": bid_b_id,
                        "company_a": ba.company_id,
                        "company_b": bb.company_id,
                        "jaccard": round(jaccard, 4),
                        "tfidf_cosine": round(tfidf_cos, 4),
                        "embedding_cosine": round(emb_cos, 4),
                        "thresholds": {
                            "jaccard": cfg.jaccard,
                            "embedding_cosine": cfg.embedding_cosine,
                            "min_shared_typos": cfg.min_shared_typos,
                        },
                        "metadata_match": metadata_match,
                        "shared_typos": shared_typos[:10],
                        "top_matching_paragraphs": top_paras,
                    },
                    explanation=(
                        f"Bids {bid_a_id} ({ba.company_id}) and {bid_b_id} ({bb.company_id}) "
                        f"show high non-template similarity (Jaccard={jaccard:.2f}, "
                        f"embedding={emb_cos:.2f}, metadata_match={metadata_match}, "
                        f"shared_typos={len(shared_typos)})."
                    ),
                )
            )

    return flags


def run_and_persist(session: Session) -> list[Flag]:
    """Run similarity detection across all contracts and persist flags to `flags` table."""
    session.query(FlagRecord).filter(FlagRecord.module == "similarity").delete()
    flags = detect_document_similarity(session)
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
    logger.info("Persisted %d similarity flags.", len(flags))
    return flags


if __name__ == "__main__":
    configure_logging()
    SessionLocal = get_session_factory()
    with SessionLocal() as db_session:
        run_and_persist(db_session)
