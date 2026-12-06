"""Tests for Phase 2 real-world AI label governance, leakage prevention, and metric reproducibility."""

from pathlib import Path

from project_watch.score.real_world_eval import (
    compute_real_world_metrics,
    run_real_world_evaluation,
    split_leakage_free,
    validate_and_prepare_records,
)


def test_real_world_missing_dataset_returns_blocked() -> None:
    res = run_real_world_evaluation(Path("data/nonexistent_real_world_cag.json"))
    assert res["status"] == "BLOCKED"


def test_label_governance_leakage_stripping_and_tender_grouped_split() -> None:
    raw = [
        {
            "record_id": f"RW-{i}",
            "tender_id": f"TEND-{i // 2}",
            "company_id": f"COMP-{i}",
            "procurement_date": f"2025-0{(i % 9) + 1}-15",
            "finding_date": "2026-01-10" if i % 2 == 0 else None,
            "source": "CAG Audit Report",
            "source_document": f"CAG-2026-{i}.pdf",
            "label": "confirmed_irregularity" if i % 2 == 0 else "no_known_adverse_finding",
            "features": {"bid_cv": 0.01 if i % 2 == 0 else 0.12, "investigation_outcome": 1.0},
        }
        for i in range(10)
    ]
    # Add an unresolved allegation that must be excluded from supervised evaluation
    raw.append(
        {
            "record_id": "RW-UNRES",
            "tender_id": "TEND-99",
            "company_id": "COMP-99",
            "procurement_date": "2025-05-01",
            "source": "Complaint",
            "source_document": "cmp.pdf",
            "label": "unresolved_allegation",
            "features": {"bid_cv": 0.02},
        }
    )

    prep = validate_and_prepare_records(raw)
    assert len(prep["records"]) == 10
    assert len(prep["excluded"]) == 1
    assert "investigation_outcome" in prep["stripped_leakage_keys"]
    assert all("investigation_outcome" not in r.features for r in prep["records"])

    splits = split_leakage_free(prep["records"])
    train_tenders = {r.tender_id for r in splits["train"]}
    val_tenders = {r.tender_id for r in splits["val"]}
    test_tenders = {r.tender_id for r in splits["test"]}
    assert not (train_tenders & val_tenders)
    assert not (train_tenders & test_tenders)
    assert not (val_tenders & test_tenders)

    m = compute_real_world_metrics([1, 0, 1, 0], [0.9, 0.2, 0.8, 0.1], threshold=0.5, top_k=2)
    assert m["precision"] == 1.0 and m["recall"] == 1.0 and m["f1"] == 1.0
