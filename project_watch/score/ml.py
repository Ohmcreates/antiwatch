"""Phase 2 ML scoring with LightGBM and SHAP (version `ml-v1`)."""

from collections import defaultdict
from datetime import datetime, timezone
from typing import Any

import numpy as np
from sqlalchemy.orm import Session

from project_watch.config.logging import get_logger
from project_watch.config.thresholds import get_thresholds
from project_watch.db.models import Contract, FlagRecord, GroundTruth, RiskScore

logger = get_logger(__name__)

MODULES = ["similarity", "network", "pricing", "payments", "satellite"]
FEATURE_NAMES = (
    [f"{m}_score" for m in MODULES]
    + [f"{m}_count" for m in MODULES]
    + ["max_severity", "total_flags"]
)


def _extract_features(
    contracts: list[Contract],
    flags_by_cid: dict[str, list[FlagRecord]],
) -> np.ndarray:
    rows: list[list[float]] = []
    for c in contracts:
        c_flags = [f for f in flags_by_cid.get(c.contract_id, []) if f.flag_type != "cannot_assess"]
        mod_score = defaultdict(float)
        mod_count = defaultdict(int)
        max_sev = 0
        for f in c_flags:
            mod_score[f.module] += f.score_contribution
            mod_count[f.module] += 1
            max_sev = max(max_sev, f.severity)
        row = (
            [float(mod_score[m]) for m in MODULES]
            + [float(mod_count[m]) for m in MODULES]
            + [float(max_sev), float(len(c_flags))]
        )
        rows.append(row)
    return np.array(rows, dtype=float)


def train_and_score_ml(session: Session) -> list[RiskScore]:
    """Train LightGBM on flag features using ground_truth when >= 50 labelled contracts exist.

    Computes SHAP values per contract and stores scores in `risk_scores` as
    version `ml-v1` alongside `rules-v1` (never replacing `rules-v1`).
    """
    min_labels = get_thresholds().scoring.min_ml_labelled_contracts
    gt_rows = session.query(GroundTruth).all()
    if len(gt_rows) < min_labels:
        logger.info(
            "Skipping ML scoring: found %d ground_truth rows (< %d required).",
            len(gt_rows),
            min_labels,
        )
        return []

    gt_labels: dict[str, int] = {}
    for g in gt_rows:
        low = g.finding.strip().lower()
        gt_labels[g.contract_id] = 0 if ("clean" in low or "no irregular" in low or low == "0") else 1

    if len(set(gt_labels.values())) < 2:
        logger.info(
            "Skipping ML scoring: ground_truth contains only 1 class (%s).",
            set(gt_labels.values()),
        )
        return []

    import lightgbm as lgb
    import shap

    contracts = session.query(Contract).order_by(Contract.contract_id).all()
    all_flags = session.query(FlagRecord).all()
    flags_by_cid: dict[str, list[FlagRecord]] = defaultdict(list)
    for f in all_flags:
        flags_by_cid[f.contract_id].append(f)

    X_all = _extract_features(contracts, flags_by_cid)
    cid_to_idx = {c.contract_id: i for i, c in enumerate(contracts)}

    train_indices = [cid_to_idx[cid] for cid in gt_labels if cid in cid_to_idx]
    X_train = X_all[train_indices]
    y_train = np.array([gt_labels[contracts[i].contract_id] for i in train_indices], dtype=int)

    model = lgb.LGBMClassifier(
        n_estimators=50,
        max_depth=4,
        learning_rate=0.08,
        random_state=42,
        verbose=-1,
    )
    model.fit(X_train, y_train)

    probs = model.predict_proba(X_all)[:, 1]
    explainer = shap.TreeExplainer(model)
    shap_vals = explainer.shap_values(X_all)
    if isinstance(shap_vals, list):
        shap_matrix = np.asarray(shap_vals[1])
    elif getattr(shap_vals, "ndim", 2) == 3:
        shap_matrix = shap_vals[:, :, 1]
    else:
        shap_matrix = np.asarray(shap_vals)

    session.query(RiskScore).filter(RiskScore.version == "ml-v1").delete()
    session.flush()

    now = datetime.now(timezone.utc)
    results: list[RiskScore] = []
    for idx, c in enumerate(contracts):
        sv = shap_matrix[idx]
        top_shap: list[dict[str, Any]] = sorted(
            [
                {
                    "feature": FEATURE_NAMES[j],
                    "value": float(X_all[idx, j]),
                    "shap_value": round(float(sv[j]), 4),
                }
                for j in range(len(FEATURE_NAMES))
            ],
            key=lambda x: abs(x["shap_value"]),
            reverse=True,
        )[:5]

        rs = RiskScore(
            contract_id=c.contract_id,
            version="ml-v1",
            score=round(float(probs[idx]) * 100.0, 2),
            computed_at=now,
            top_flags=top_shap,
        )
        session.add(rs)
        results.append(rs)

    session.commit()
    logger.info("Stored ml-v1 LightGBM+SHAP scores for %d contracts.", len(results))
    return results
