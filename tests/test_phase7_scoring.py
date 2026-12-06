"""Phase 7 tests: weighted rules, explanations, LightGBM+SHAP, and top-20% ranking."""

import json
from pathlib import Path

from sqlalchemy.orm import Session

from project_watch.db.models import FlagRecord, GroundTruth, RiskScore
from project_watch.detect.network import run_and_persist as run_network
from project_watch.detect.payments import run_and_persist as run_payments
from project_watch.detect.pricing import run_and_persist as run_pricing
from project_watch.detect.satellite import run_and_persist as run_satellite
from project_watch.detect.similarity import run_and_persist as run_similarity
from project_watch.score.evaluate import evaluate_scores
from project_watch.score.explain import DISCLAIMER, explain_contract_flags
from project_watch.score.ml import train_and_score_ml
from project_watch.score.rules import score_all_contracts


def test_full_pipeline_ranks_all_planted_fraud_in_top_20_pct(
    db_session: Session, synth_output_dir: Path, tmp_path: Path
) -> None:
    """Running all 5 detectors + rules scoring puts all 50 planted fraud contracts in top 20%."""
    run_similarity(db_session)
    run_network(db_session)
    run_pricing(db_session)
    run_payments(db_session)
    run_satellite(db_session)

    scores = score_all_contracts(db_session)
    assert len(scores) == 300

    eval_md = tmp_path / "evaluation.md"
    metrics = evaluate_scores(db_session, version="rules-v1", output_path=eval_md)
    assert eval_md.exists()
    assert metrics["recall_top_20pct"] == 1.0
    assert metrics["precision_at_50"] >= 0.8

    # Verify explanation format and mandatory disclaimer
    manifest = json.loads((synth_output_dir / "planted_fraud.json").read_text(encoding="utf-8"))
    sample_cid = manifest["payments_ahead_contracts"][0]
    sample_flags = db_session.query(FlagRecord).filter_by(contract_id=sample_cid).all()
    explanation = explain_contract_flags(sample_cid, sample_flags)
    assert explanation.endswith(DISCLAIMER)
    assert "(payments," in explanation or "(satellite," in explanation


def test_ml_skips_when_insufficient_classes_and_trains_with_shap(
    db_session: Session,
) -> None:
    """ML scorer skips without 2 classes / >=50 labels, and writes ml-v1 alongside rules-v1 when ready."""
    run_pricing(db_session)
    run_payments(db_session)
    score_all_contracts(db_session)

    # Initially ground_truth has 50 positive-only rows -> 1 class -> skipped
    skipped = train_and_score_ml(db_session)
    assert skipped == []

    # Add 25 clean ground_truth rows -> 75 total rows across 2 classes
    for idx in range(75, 100):
        db_session.add(
            GroundTruth(
                contract_id=f"PMGSY-UP-{idx:03d}",
                source="synthetic_cag_clean",
                finding="clean - no irregularities",
            )
        )
    db_session.commit()

    ml_scores = train_and_score_ml(db_session)
    assert len(ml_scores) == 300
    assert db_session.query(RiskScore).filter_by(version="rules-v1").count() == 300
    assert db_session.query(RiskScore).filter_by(version="ml-v1").count() == 300
    assert len(ml_scores[0].top_flags) == 5
    assert "shap_value" in ml_scores[0].top_flags[0]
