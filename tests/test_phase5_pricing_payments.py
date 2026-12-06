"""Phase 5 tests: pricing screens and payment anomaly screens."""

import json
from datetime import date, timedelta
from pathlib import Path

from sqlalchemy.orm import Session

from project_watch.db.models import Bid, Contract, Payment, Tender
from project_watch.detect.payments import detect_payment_anomalies
from project_watch.detect.pricing import detect_pricing_anomalies


def test_pricing_detects_all_15_low_cv_planted_contracts(
    db_session: Session, synth_output_dir: Path
) -> None:
    """All 15 planted low-bid-variation contracts are flagged with low_bid_cv."""
    manifest = json.loads((synth_output_dir / "planted_fraud.json").read_text(encoding="utf-8"))
    low_cv_cids = set(manifest["low_bid_variation_contracts"])

    flags = detect_pricing_anomalies(db_session)
    flagged_low_cv = {f.contract_id for f in flags if f.flag_type == "low_bid_cv"}
    assert low_cv_cids.issubset(flagged_low_cv)

    # Verify evidence carries contract value, peer stat, and threshold
    sample = next(f for f in flags if f.contract_id in low_cv_cids and f.flag_type == "low_bid_cv")
    assert "cv" in sample.evidence
    assert "peer_p10" in sample.evidence
    assert "threshold_percentile" in sample.evidence


def test_pricing_screens_positive_and_negative(db_session: Session) -> None:
    """Test single_bidder, unit_rate_outlier, repeated_same_bidders, and cannot_assess."""
    # Single bidder + unit rate outlier
    db_session.add(Tender(tender_id="TEND-SINGLE", portal="test", title="Single", issuing_dept="UPRRDA", n_bidders=1))
    db_session.add(
        Contract(
            contract_id="PMGSY-SINGLE-1",
            tender_id="TEND-SINGLE",
            scheme="PMGSY",
            state="UP",
            district="Lucknow",
            package_no="PKG-S1",
            road_name="Single Road",
            road_length_km=1.0,
            estimated_cost=20_000_000.0,
            awarded_cost=19_900_000.0,  # ~20M/km >> ~5M/km peers
            tender_date=date(2023, 5, 1),
        )
    )
    db_session.add(Bid(bid_id="BS-1", tender_id="TEND-SINGLE", company_id="COMP-001", bid_amount=19_900_000.0, rank=1, is_winner=True))

    # Missing bids -> cannot_assess
    db_session.add(
        Contract(
            contract_id="PMGSY-PRICE-MISS",
            tender_id=None,
            scheme="PMGSY",
            state="UP",
            district="Lucknow",
            package_no="PKG-PM",
            road_name="No Bids Road",
            road_length_km=2.0,
            estimated_cost=10_000_000.0,
        )
    )
    db_session.commit()

    flags = detect_pricing_anomalies(
        db_session, contract_ids=["PMGSY-SINGLE-1", "PMGSY-PRICE-MISS", "PMGSY-UP-075"]
    )
    by_cid: dict[str, set[str]] = {}
    for f in flags:
        by_cid.setdefault(f.contract_id, set()).add(f.flag_type)

    assert "single_bidder" in by_cid["PMGSY-SINGLE-1"]
    assert "unit_rate_outlier" in by_cid["PMGSY-SINGLE-1"]
    assert "cannot_assess" in by_cid["PMGSY-PRICE-MISS"]
    # Clean contract PMGSY-UP-075 should not have single_bidder or low_bid_cv
    assert "single_bidder" not in by_cid.get("PMGSY-UP-075", set())


def test_payments_detects_planted_ahead_and_zero_progress(
    db_session: Session, synth_output_dir: Path
) -> None:
    """All 10 payments-ahead and 5 zero-progress 100%-paid contracts are flagged."""
    manifest = json.loads((synth_output_dir / "planted_fraud.json").read_text(encoding="utf-8"))
    ahead_cids = set(manifest["payments_ahead_contracts"])
    zero_cids = set(manifest["zero_progress_paid_contracts"])

    flags = detect_payment_anomalies(db_session)
    flagged_ahead = {f.contract_id for f in flags if f.flag_type == "payment_ahead_of_progress"}
    flagged_final = {f.contract_id for f in flags if f.flag_type == "final_payment_before_completion"}

    assert ahead_cids.issubset(flagged_ahead)
    assert zero_cids.issubset(flagged_ahead)
    assert zero_cids.issubset(flagged_final)


def test_payments_front_loading_march_cost_time_and_missing(db_session: Session) -> None:
    """Test front_loading, march_clustering, cost_overrun, time_overrun, and cannot_assess."""
    start = date(2023, 1, 1)
    sched = date(2024, 1, 1)  # 365 days
    actual = start + timedelta(days=700)  # ~92% longer than ~365d district median

    c_bad = Contract(
        contract_id="PMGSY-PAY-BAD",
        scheme="PMGSY",
        state="UP",
        district="Lucknow",
        package_no="PKG-PB",
        road_name="Overrun Road",
        road_length_km=4.0,
        estimated_cost=10_000_000.0,
        awarded_cost=10_000_000.0,
        start_date=start,
        scheduled_completion=sched,
        actual_completion=actual,
        physical_progress_pct=80.0,
        financial_progress_pct=80.0,
    )
    db_session.add(c_bad)
    # 50% paid within 10 days (front-loading), 80% paid in March (March clustering), total 13M (30% cost overrun)
    db_session.add(Payment(payment_id="PB-1", contract_id="PMGSY-PAY-BAD", paid_at=date(2023, 1, 10), amount=5_000_000.0, cumulative_pct=50.0, milestone="Mob"))
    db_session.add(Payment(payment_id="PB-2", contract_id="PMGSY-PAY-BAD", paid_at=date(2023, 3, 28), amount=8_000_000.0, cumulative_pct=100.0, milestone="RA2"))

    # Contract with no payments -> cannot_assess
    db_session.add(
        Contract(
            contract_id="PMGSY-PAY-MISS",
            scheme="PMGSY",
            state="UP",
            district="Lucknow",
            package_no="PKG-PM2",
            road_name="No Pay Road",
            road_length_km=2.0,
            estimated_cost=5_000_000.0,
        )
    )
    db_session.commit()

    flags = detect_payment_anomalies(
        db_session, contract_ids=["PMGSY-PAY-BAD", "PMGSY-PAY-MISS", "PMGSY-UP-075"]
    )
    by_cid: dict[str, set[str]] = {}
    for f in flags:
        by_cid.setdefault(f.contract_id, set()).add(f.flag_type)

    assert "front_loading" in by_cid["PMGSY-PAY-BAD"]
    assert "march_clustering" in by_cid["PMGSY-PAY-BAD"]
    assert "cost_overrun" in by_cid["PMGSY-PAY-BAD"]
    assert "time_overrun" in by_cid["PMGSY-PAY-BAD"]
    assert "cannot_assess" in by_cid["PMGSY-PAY-MISS"]
    # Clean contract PMGSY-UP-075 should have 0 payment flags
    assert len(by_cid.get("PMGSY-UP-075", set())) == 0
