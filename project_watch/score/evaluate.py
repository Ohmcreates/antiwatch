"""Evaluation metrics for risk scoring (Precision@50 and Recall) -> docs/evaluation.md."""

from pathlib import Path
from typing import Optional

from sqlalchemy.orm import Session

from project_watch.config.logging import get_logger
from project_watch.db.models import GroundTruth, RiskScore

logger = get_logger(__name__)


def evaluate_scores(
    session: Session,
    version: str = "rules-v1",
    output_path: Optional[Path] = None,
) -> dict[str, float]:
    """Compute Precision@50 and Recall@top20% against `ground_truth`, writing docs/evaluation.md."""
    scores = (
        session.query(RiskScore)
        .filter(RiskScore.version == version)
        .order_by(RiskScore.score.desc(), RiskScore.contract_id.asc())
        .all()
    )
    gt_positive = {
        g.contract_id
        for g in session.query(GroundTruth).all()
        if "clean" not in g.finding.lower() and g.finding.strip() != "0"
    }

    if not scores or not gt_positive:
        return {"precision_at_50": 0.0, "recall_top_20pct": 0.0, "total_contracts": len(scores)}

    top_50 = [s.contract_id for s in scores[:50]]
    hits_50 = sum(1 for cid in top_50 if cid in gt_positive)
    p_at_50 = hits_50 / len(top_50)

    top_20pct_k = max(1, int(len(scores) * 0.20))
    top_20pct = {s.contract_id for s in scores[:top_20pct_k]}
    recall_top_20pct = len(top_20pct & gt_positive) / len(gt_positive)

    metrics = {
        "precision_at_50": round(p_at_50, 4),
        "recall_top_20pct": round(recall_top_20pct, 4),
        "ground_truth_positives": float(len(gt_positive)),
        "total_contracts": float(len(scores)),
    }

    out = output_path or Path("docs/evaluation.md")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(
        "# Project Watch — Scoring Evaluation\n\n"
        f"- **Scoring Version:** `{version}`\n"
        f"- **Total Contracts Evaluated:** {len(scores)}\n"
        f"- **Ground-Truth / Planted Positive Cases:** {len(gt_positive)}\n"
        f"- **Precision@50:** {p_at_50:.4f} ({hits_50}/{len(top_50)})\n"
        f"- **Recall (Top 20% = Top {top_20pct_k}):** {recall_top_20pct:.4f}\n\n"
        "> *Note: Risk scores are leads for audit, not evidence of wrongdoing.*\n",
        encoding="utf-8",
    )
    logger.info("Evaluation metrics (%s): %s", version, metrics)
    return metrics
