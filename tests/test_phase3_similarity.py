"""Phase 3 tests: document similarity detection, boilerplate removal, metadata, typos, and recall/precision."""

import json
from pathlib import Path

from sqlalchemy.orm import Session

from project_watch.db.models import Bid, Contract, Tender
from project_watch.detect.similarity import detect_document_similarity


def test_similarity_detects_all_planted_and_zero_clean(
    db_session: Session, synth_output_dir: Path
) -> None:
    """All 8 planted copy tenders are flagged and all 20 clean tenders have 0 flags."""
    manifest = json.loads((synth_output_dir / "planted_fraud.json").read_text(encoding="utf-8"))
    copied_tenders = set(manifest["copied_bid_tenders"])
    clean_tenders = set(manifest["clean_bid_tenders"])

    # Map tender_id -> contract_id for evaluation
    eval_contracts = (
        db_session.query(Contract)
        .filter(Contract.tender_id.in_(copied_tenders | clean_tenders))
        .all()
    )
    eval_cids = [c.contract_id for c in eval_contracts]
    cid_to_tid = {c.contract_id: c.tender_id for c in eval_contracts}

    flags = detect_document_similarity(db_session, contract_ids=eval_cids)
    flagged_tids = {
        cid_to_tid[f.contract_id]
        for f in flags
        if f.flag_type != "cannot_assess"
    }

    tp = len(flagged_tids & copied_tenders)
    fp = len(flagged_tids & clean_tenders)
    fn = len(copied_tenders - flagged_tids)

    precision = tp / (tp + fp) if (tp + fp) else 0.0
    recall = tp / (tp + fn) if (tp + fn) else 0.0

    assert tp == 8
    assert fp == 0
    assert precision == 1.0
    assert recall == 1.0

    # Verify evidence structure on a flagged contract
    sample_flag = next(f for f in flags if f.flag_type == "copied_bid_document")
    assert "top_matching_paragraphs" in sample_flag.evidence
    assert len(sample_flag.evidence["top_matching_paragraphs"]) >= 1
    assert "jaccard" in sample_flag.evidence
    assert "tfidf_cosine" in sample_flag.evidence
    assert "embedding_cosine" in sample_flag.evidence


def test_similarity_metadata_and_typos_and_missing_data(
    db_session: Session, tmp_path: Path
) -> None:
    """Test PDF metadata author+time match, 3+ shared typos, and cannot_assess on missing text."""
    # Metadata match case (different text, same author within 24h)
    t_meta = Tender(
        tender_id="TEND-META-1",
        portal="eprocure",
        title="Meta Test",
        issuing_dept="UPRRDA",
        n_bidders=2,
    )
    c_meta = Contract(
        contract_id="PMGSY-META-1",
        tender_id="TEND-META-1",
        scheme="PMGSY",
        state="UP",
        district="Lucknow",
        package_no="PKG-M1",
        road_name="Meta Road",
        road_length_km=2.0,
        estimated_cost=10_000_000.0,
    )
    f1 = tmp_path / "m1.txt"
    f2 = tmp_path / "m2.txt"
    f1.write_text("Alpha contractor proposes stone crusher deployment at northern end of Lucknow.", encoding="utf-8")
    f2.write_text("Beta builders plans hot-mix batching plant near southern junction in Agra.", encoding="utf-8")
    f1.with_suffix(".meta.json").write_text(
        json.dumps({"author": "ConsultantX", "creationDate": "D:20240110100000"}), encoding="utf-8"
    )
    f2.with_suffix(".meta.json").write_text(
        json.dumps({"author": "ConsultantX", "creationDate": "D:20240110150000"}), encoding="utf-8"
    )
    b1 = Bid(bid_id="BM-1", tender_id="TEND-META-1", company_id="COMP-001", bid_amount=9_500_000.0, rank=1, is_winner=True, document_path=str(f1))
    b2 = Bid(bid_id="BM-2", tender_id="TEND-META-1", company_id="COMP-002", bid_amount=9_800_000.0, rank=2, is_winner=False, document_path=str(f2))

    # Shared distinctive typos case
    t_typo = Tender(
        tender_id="TEND-TYPO-1",
        portal="eprocure",
        title="Typo Test",
        issuing_dept="UPRRDA",
        n_bidders=2,
    )
    c_typo = Contract(
        contract_id="PMGSY-TYPO-1",
        tender_id="TEND-TYPO-1",
        scheme="PMGSY",
        state="UP",
        district="Agra",
        package_no="PKG-T1",
        road_name="Typo Road",
        road_length_km=2.0,
        estimated_cost=10_000_000.0,
    )
    ft1 = tmp_path / "t1.txt"
    ft2 = tmp_path / "t2.txt"
    ft1.write_text("First bidder will execute bituminus macadum and agregates compaction promptly.", encoding="utf-8")
    ft2.write_text("Second bidder guarantees bituminus macadum plus agregates surfacing on schedule.", encoding="utf-8")
    bt1 = Bid(bid_id="BT-1", tender_id="TEND-TYPO-1", company_id="COMP-003", bid_amount=9_500_000.0, rank=1, is_winner=True, document_path=str(ft1))
    bt2 = Bid(bid_id="BT-2", tender_id="TEND-TYPO-1", company_id="COMP-004", bid_amount=9_900_000.0, rank=2, is_winner=False, document_path=str(ft2))

    # Missing text case -> cannot_assess
    c_miss = Contract(
        contract_id="PMGSY-MISS-1",
        tender_id=None,
        scheme="PMGSY",
        state="UP",
        district="Jhansi",
        package_no="PKG-MISS",
        road_name="Missing Tender Road",
        road_length_km=2.0,
        estimated_cost=10_000_000.0,
    )

    db_session.add_all([t_meta, c_meta, b1, b2, t_typo, c_typo, bt1, bt2, c_miss])
    db_session.commit()

    flags = detect_document_similarity(
        db_session, contract_ids=["PMGSY-META-1", "PMGSY-TYPO-1", "PMGSY-MISS-1"]
    )
    by_cid = {f.contract_id: f for f in flags}
    assert by_cid["PMGSY-META-1"].flag_type == "metadata_author_time_match"
    assert by_cid["PMGSY-TYPO-1"].flag_type == "shared_distinctive_typos"
    assert by_cid["PMGSY-MISS-1"].flag_type == "cannot_assess"
