"""Payment anomaly screens (Phase 5).

Detects payments ahead of physical progress, front-loading, March clustering,
final payment before completion, cost overruns, and time overruns vs district median.
"""

from collections import Counter, defaultdict
from typing import Optional

import numpy as np
from sqlalchemy.orm import Session

from project_watch.config.logging import configure_logging, get_logger
from project_watch.config.thresholds import get_thresholds
from project_watch.db.models import Contract, FlagRecord, Payment
from project_watch.db.models_egov import Invoice
from project_watch.db.session import get_session_factory
from project_watch.detect.base import Flag, cannot_assess_flag

logger = get_logger(__name__)


def _duration_days(c: Contract) -> Optional[int]:
    if not c.start_date:
        return None
    end = c.actual_completion or c.scheduled_completion
    if not end:
        return None
    return max(1, (end - c.start_date).days)


def detect_payment_anomalies(
    session: Session,
    contract_ids: Optional[list[str]] = None,
) -> list[Flag]:
    """Screen contracts for disbursement, progress-lag, clustering, and overrun anomalies.

    Inputs:
        session: SQLAlchemy session.
        contract_ids: Optional subset of `contract_id`s to return flags for.

    Outputs:
        List of `Flag` objects (`module="payments"`).

    Thresholds (from `config/thresholds.yaml`):
        - `payments.progress_lag_pct_threshold` (20.0)
        - `payments.front_loading_pct` (40.0) within `front_loading_period_pct` (10.0)
        - `payments.march_clustering_pct` (50.0)
        - `payments.final_payment_min_progress_pct` (95.0)
        - `payments.cost_overrun_pct` (25.0)
        - `payments.time_overrun_pct` (50.0) vs district median
    """
    cfg = get_thresholds().payments
    all_contracts = session.query(Contract).all()
    all_payments = session.query(Payment).order_by(Payment.paid_at).all()
    all_invoices = session.query(Invoice).all()

    payments_by_cid: dict[str, list[Payment]] = defaultdict(list)
    for p in all_payments:
        payments_by_cid[p.contract_id].append(p)

    invoices_by_cid: dict[str, list[Invoice]] = defaultdict(list)
    for inv in all_invoices:
        invoices_by_cid[inv.contract_id].append(inv)

    # District median duration for time_overrun comparison
    district_durations: dict[str, list[int]] = defaultdict(list)
    for c in all_contracts:
        d = _duration_days(c)
        if d is not None:
            district_durations[c.district].append(d)

    target_set = set(contract_ids) if contract_ids is not None else None
    flags: list[Flag] = []

    for c in all_contracts:
        if target_set is not None and c.contract_id not in target_set:
            continue

        c_payments = payments_by_cid.get(c.contract_id, [])
        if not c_payments:
            flags.append(
                cannot_assess_flag(c.contract_id, "payments", "No payment records found")
            )
            continue

        base_cost = c.awarded_cost or c.estimated_cost
        total_paid = sum(p.amount for p in c_payments)

        # 1. Payment ahead of physical progress
        lag = c.financial_progress_pct - c.physical_progress_pct
        if lag >= cfg.progress_lag_pct_threshold:
            is_zero_prog = c.physical_progress_pct == 0.0 and c.financial_progress_pct >= 95.0
            sev = 5 if is_zero_prog else (4 if lag >= 40.0 else 3)
            score = 20.0 if is_zero_prog else 14.0
            flags.append(
                Flag(
                    contract_id=c.contract_id,
                    module="payments",
                    flag_type="payment_ahead_of_progress",
                    severity=sev,
                    score_contribution=score,
                    evidence={
                        "financial_progress_pct": c.financial_progress_pct,
                        "physical_progress_pct": c.physical_progress_pct,
                        "gap_pct": round(lag, 2),
                        "threshold": cfg.progress_lag_pct_threshold,
                    },
                    explanation=(
                        f"Financial progress ({c.financial_progress_pct:.1f}%) exceeds physical "
                        f"progress ({c.physical_progress_pct:.1f}%) by {lag:.1f} percentage points."
                    ),
                )
            )

        # 2. Front-loading: >= 40% paid within first 10% of contract period
        if c.start_date and c.scheduled_completion and base_cost > 0:
            sched_days = max(1, (c.scheduled_completion - c.start_date).days)
            cutoff_days = sched_days * (cfg.front_loading_period_pct / 100.0)
            early_paid = sum(
                p.amount for p in c_payments if (p.paid_at - c.start_date).days <= cutoff_days
            )
            early_pct = (early_paid / base_cost) * 100.0
            if early_pct >= cfg.front_loading_pct:
                flags.append(
                    Flag(
                        contract_id=c.contract_id,
                        module="payments",
                        flag_type="front_loading",
                        severity=4,
                        score_contribution=12.0,
                        evidence={
                            "early_paid_pct": round(early_pct, 2),
                            "early_period_pct": cfg.front_loading_period_pct,
                            "threshold_pct": cfg.front_loading_pct,
                        },
                        explanation=(
                            f"{early_pct:.1f}% of contract value paid within the first "
                            f"{cfg.front_loading_period_pct:.0f}% of the scheduled period."
                        ),
                    )
                )

        # 3. March clustering: >= 50% of payments in March
        if total_paid > 0:
            march_paid = sum(p.amount for p in c_payments if p.paid_at.month == 3)
            march_pct = (march_paid / total_paid) * 100.0
            if march_pct >= cfg.march_clustering_pct:
                flags.append(
                    Flag(
                        contract_id=c.contract_id,
                        module="payments",
                        flag_type="march_clustering",
                        severity=3,
                        score_contribution=8.0,
                        evidence={
                            "march_paid_pct": round(march_pct, 2),
                            "march_amount": round(march_paid, 2),
                            "total_paid": round(total_paid, 2),
                            "threshold_pct": cfg.march_clustering_pct,
                        },
                        explanation=(
                            f"{march_pct:.1f}% of total disbursements occurred in March "
                            f"(fiscal year-end rush)."
                        ),
                    )
                )

        # 4. Final payment before completion
        has_final = any(
            (p.milestone and "final" in p.milestone.lower()) or p.cumulative_pct >= 99.0
            for p in c_payments
        )
        if has_final and (
            c.physical_progress_pct < cfg.final_payment_min_progress_pct
            or c.actual_completion is None
        ):
            flags.append(
                Flag(
                    contract_id=c.contract_id,
                    module="payments",
                    flag_type="final_payment_before_completion",
                    severity=5,
                    score_contribution=15.0,
                    evidence={
                        "physical_progress_pct": c.physical_progress_pct,
                        "actual_completion": c.actual_completion.isoformat()
                        if c.actual_completion
                        else None,
                        "threshold_min_progress_pct": cfg.final_payment_min_progress_pct,
                    },
                    explanation=(
                        f"Final/100% payment recorded while physical progress is "
                        f"{c.physical_progress_pct:.1f}% and actual_completion={c.actual_completion}."
                    ),
                )
            )

        # 5. Cost overrun >= 25%
        if base_cost > 0:
            cost_overrun_pct = ((total_paid - base_cost) / base_cost) * 100.0
            if cost_overrun_pct >= cfg.cost_overrun_pct:
                flags.append(
                    Flag(
                        contract_id=c.contract_id,
                        module="payments",
                        flag_type="cost_overrun",
                        severity=4,
                        score_contribution=12.0,
                        evidence={
                            "total_paid": round(total_paid, 2),
                            "awarded_cost": round(base_cost, 2),
                            "overrun_pct": round(cost_overrun_pct, 2),
                            "threshold_pct": cfg.cost_overrun_pct,
                        },
                        explanation=(
                            f"Total payments ({total_paid:,.0f}) exceed awarded cost "
                            f"({base_cost:,.0f}) by {cost_overrun_pct:.1f}%."
                        ),
                    )
                )

        # 6. Time overrun >= 50% vs district median
        dur = _duration_days(c)
        d_durs = district_durations.get(c.district, [])
        if dur is not None and d_durs:
            dist_med = float(np.median(d_durs))
            if dist_med > 0:
                time_overrun_pct = ((dur - dist_med) / dist_med) * 100.0
                if time_overrun_pct >= cfg.time_overrun_pct:
                    flags.append(
                        Flag(
                            contract_id=c.contract_id,
                            module="payments",
                            flag_type="time_overrun",
                            severity=3,
                            score_contribution=8.0,
                            evidence={
                                "duration_days": dur,
                                "district_median_days": round(dist_med, 1),
                                "overrun_pct": round(time_overrun_pct, 2),
                                "threshold_pct": cfg.time_overrun_pct,
                            },
                            explanation=(
                                f"Contract duration ({dur} days) exceeds {c.district} district "
                                f"median ({dist_med:.0f} days) by {time_overrun_pct:.1f}%."
                            ),
                        )
                    )

        # 7. Duplicate bill_ref / invoice_ref across payments or invoices
        refs = [p.bill_ref for p in c_payments if p.bill_ref] + [
            inv.invoice_ref for inv in invoices_by_cid.get(c.contract_id, []) if inv.invoice_ref
        ]
        dup_refs = [ref for ref, cnt in Counter(refs).items() if cnt >= 2]
        if dup_refs:
            flags.append(
                Flag(
                    contract_id=c.contract_id,
                    module="payments",
                    flag_type="duplicate_invoice_ref",
                    severity=5,
                    score_contribution=15.0,
                    evidence={"duplicate_refs": sorted(dup_refs)},
                    explanation=f"Duplicate invoice/bill reference(s) detected: {', '.join(sorted(dup_refs))}.",
                )
            )

        # 8. Invoice documentation & description checks
        c_invs = invoices_by_cid.get(c.contract_id, [])
        if c_invs:
            desc_counts = Counter(inv.description.strip().lower() for inv in c_invs if inv.description)
            if any(cnt >= 2 for cnt in desc_counts.values()):
                flags.append(
                    Flag(
                        contract_id=c.contract_id,
                        module="payments",
                        flag_type="similar_invoice_description",
                        severity=3,
                        score_contribution=8.0,
                        evidence={"invoice_ids": [inv.invoice_id for inv in c_invs]},
                        explanation="Multiple invoices contain identical supporting descriptions.",
                    )
                )
            missing_certs = [inv.invoice_id for inv in c_invs if not inv.measurement_cert_attached]
            if missing_certs:
                flags.append(
                    Flag(
                        contract_id=c.contract_id,
                        module="payments",
                        flag_type="missing_measurement_cert",
                        severity=4,
                        score_contribution=10.0,
                        evidence={"invoice_ids": missing_certs},
                        explanation=f"Measurement certificate missing on invoice(s): {', '.join(missing_certs)}.",
                    )
                )
            incomplete_docs = [inv.invoice_id for inv in c_invs if not inv.supporting_doc_complete]
            if incomplete_docs:
                flags.append(
                    Flag(
                        contract_id=c.contract_id,
                        module="payments",
                        flag_type="incomplete_supporting_doc",
                        severity=4,
                        score_contribution=10.0,
                        evidence={"invoice_ids": incomplete_docs},
                        explanation=f"Incomplete supporting documentation on invoice(s): {', '.join(incomplete_docs)}.",
                    )
                )
            amt_vendor_counts = Counter((round(inv.amount, 2), inv.contractor_org_id) for inv in c_invs)
            dup_av = [k for k, cnt in amt_vendor_counts.items() if cnt >= 2]
            if dup_av:
                flags.append(
                    Flag(
                        contract_id=c.contract_id,
                        module="payments",
                        flag_type="duplicate_amount_vendor",
                        severity=4,
                        score_contribution=10.0,
                        evidence={"duplicate_amount_vendor": [{"amount": a, "vendor": v} for a, v in dup_av]},
                        explanation="Duplicate invoice amount and vendor combination detected.",
                    )
                )

    return flags


def run_and_persist(session: Session) -> list[Flag]:
    """Run payment anomaly detection and persist flags to `flags` table."""
    session.query(FlagRecord).filter(FlagRecord.module == "payments").delete()
    flags = detect_payment_anomalies(session)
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
    logger.info("Persisted %d payment flags.", len(flags))
    return flags


if __name__ == "__main__":
    configure_logging()
    SessionLocal = get_session_factory()
    with SessionLocal() as db_session:
        run_and_persist(db_session)
