"""Weighted-rules risk scoring (Phase 7)."""

from collections import defaultdict
from datetime import datetime, timezone
from typing import Any

from sqlalchemy.orm import Session

from project_watch.config.logging import get_logger
from project_watch.config.thresholds import get_thresholds
from project_watch.db.models import Contract, FlagRecord, RiskScore

logger = get_logger(__name__)


def score_all_contracts(session: Session) -> list[RiskScore]:
    """Compute 0-100 weighted-rules risk scores for all contracts and store as `rules-v1`.

    Loads module weights from `config/thresholds.yaml`, sums `score_contribution`
    per module, caps each module at its weight, scales to 0-100, and stores in
    `risk_scores` with `version="rules-v1"` and `top_flags` sorted by contribution.
    """
    cfg = get_thresholds().scoring
    weights = cfg.module_weights
    total_weight = sum(weights.values()) or 100.0
    max_score = cfg.max_score

    contracts = session.query(Contract).all()
    all_flags = session.query(FlagRecord).all()
    flags_by_cid: dict[str, list[FlagRecord]] = defaultdict(list)
    for f in all_flags:
        flags_by_cid[f.contract_id].append(f)

    # Replace only rules-v1 scores (never touch ml-v1)
    session.query(RiskScore).filter(RiskScore.version == "rules-v1").delete()
    session.flush()

    now = datetime.now(timezone.utc)
    results: list[RiskScore] = []

    for c in contracts:
        c_flags = flags_by_cid.get(c.contract_id, [])
        module_sums: dict[str, float] = defaultdict(float)
        for f in c_flags:
            if f.flag_type == "cannot_assess":
                continue
            module_sums[f.module] += f.score_contribution

        capped_sum = 0.0
        for mod, w in weights.items():
            capped_sum += min(w, module_sums.get(mod, 0.0))

        scaled = round(min(max_score, (capped_sum / total_weight) * max_score), 2)

        sorted_flags = sorted(
            (f for f in c_flags if f.flag_type != "cannot_assess"),
            key=lambda x: x.score_contribution,
            reverse=True,
        )
        top_flags: list[dict[str, Any]] = [
            {
                "module": f.module,
                "flag_type": f.flag_type,
                "severity": f.severity,
                "score_contribution": f.score_contribution,
                "explanation": f.explanation,
                "evidence": f.evidence,
            }
            for f in sorted_flags[:10]
        ]

        rs = RiskScore(
            contract_id=c.contract_id,
            version="rules-v1",
            score=scaled,
            computed_at=now,
            top_flags=top_flags,
        )
        session.add(rs)
        results.append(rs)

    session.commit()
    logger.info("Computed rules-v1 risk scores for %d contracts.", len(results))
    return results
