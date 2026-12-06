"""Phase 1 tests: config, thresholds, Flag contract, DB schema, and 300-contract synthetic dataset."""

import json
import statistics
from pathlib import Path

import pytest
from pydantic import ValidationError
from sqlalchemy.orm import Session

from project_watch.config.settings import Settings
from project_watch.config.thresholds import get_thresholds
from project_watch.db.models import (
    BankAccount,
    Bid,
    Company,
    CompanyDirector,
    Contract,
    DataAccessLog,
    Director,
    Payment,
    RoadGeometry,
    Tender,
)
from project_watch.detect.base import Flag, cannot_assess_flag


def test_settings_defaults() -> None:
    """Settings load with expected pilot defaults and scraping etiquette."""
    settings = Settings(_env_file=None)
    assert settings.pilot_scheme == "PMGSY"
    assert settings.state_code == "UP"
    assert settings.scrape_delay_seconds == 2.0
    assert settings.mock_satellite is True


def test_thresholds_loaded_from_yaml() -> None:
    """All five detection modules and scoring weights load from thresholds.yaml."""
    thresholds = get_thresholds()
    assert thresholds.similarity.minhash_num_perm == 128
    assert thresholds.pricing.single_bidder_count == 1
    assert thresholds.payments.march_clustering_pct == 50.0
    assert sum(thresholds.scoring.module_weights.values()) == pytest.approx(100.0)


def test_flag_contract_valid_and_invalid() -> None:
    """Flag enforces severity 1-5 and non-negative score_contribution."""
    valid = Flag(
        contract_id="PMGSY-UP-036",
        module="pricing",
        flag_type="low_bid_cv",
        severity=4,
        score_contribution=12.5,
        evidence={"cv": 0.001, "threshold": 0.03},
        explanation="Bid coefficient of variation is below threshold.",
    )
    assert valid.severity == 4

    with pytest.raises(ValidationError):
        Flag(
            contract_id="PMGSY-UP-036",
            module="pricing",
            flag_type="invalid",
            severity=6,
            score_contribution=5.0,
            evidence={},
            explanation="Invalid severity",
        )


def test_cannot_assess_flag_helper() -> None:
    """cannot_assess_flag returns standardized non-exception missing-data flag."""
    flag = cannot_assess_flag("PMGSY-UP-001", "payments", "No payment records found")
    assert flag.flag_type == "cannot_assess"
    assert flag.severity == 1
    assert flag.score_contribution == 0.0
    assert "No payment records found" in flag.evidence["reason"]


def test_synthetic_row_counts_and_constraints(db_session: Session) -> None:
    """Verify 300 contracts across 6 districts, 40 companies, 60 directors, 3-6 bids/tender."""
    contracts = db_session.query(Contract).all()
    assert len(contracts) == 300
    assert len({c.district for c in contracts}) == 6
    assert {c.tender_date.year for c in contracts if c.tender_date} == {2020, 2021, 2022, 2023, 2024}

    assert db_session.query(Company).count() == 40
    assert db_session.query(Director).count() == 60
    assert db_session.query(Tender).count() == 300
    assert db_session.query(RoadGeometry).count() == 300
    assert db_session.query(BankAccount).count() == 40

    tenders = db_session.query(Tender).all()
    for t in tenders:
        assert 3 <= t.n_bidders <= 6
        assert len(t.bids) == t.n_bidders

    for c in contracts:
        assert len(c.payments) >= 2
        assert c.road_geometry is not None
        assert c.road_geometry.geom.startswith("LINESTRING(")


def test_planted_fraud_manifest_matches_database(
    db_session: Session, synth_output_dir: Path
) -> None:
    """Verify planted_fraud.json matches actual anomalies in the seeded database."""
    manifest_path = synth_output_dir / "planted_fraud.json"
    assert manifest_path.exists()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    # 1. 8 copied bid tenders & 20 clean tenders
    assert len(manifest["copied_bid_tenders"]) == 8
    assert len(manifest["clean_bid_tenders"]) == 20
    for tid in manifest["copied_bid_tenders"]:
        bids = db_session.query(Bid).filter(Bid.tender_id == tid).order_by(Bid.rank).all()
        t1 = Path(bids[0].document_path).read_text(encoding="utf-8")
        t2 = Path(bids[1].document_path).read_text(encoding="utf-8")
        assert "Specific Technical Execution Plan" in t1
        assert "Specific Technical Execution Plan" in t2

    # 2. 6 shared director pairs, 4 shared address pairs, 3 shared phone pairs
    assert len(manifest["shared_director_pairs"]) == 6
    for c1, c2 in manifest["shared_director_pairs"]:
        d1 = {cd.din for cd in db_session.query(CompanyDirector).filter_by(company_id=c1)}
        d2 = {cd.din for cd in db_session.query(CompanyDirector).filter_by(company_id=c2)}
        assert len(d1 & d2) >= 1

    assert len(manifest["shared_address_pairs"]) == 4
    for c1, c2 in manifest["shared_address_pairs"]:
        comp1 = db_session.get(Company, c1)
        comp2 = db_session.get(Company, c2)
        assert comp1.address_normalized == comp2.address_normalized

    assert len(manifest["shared_phone_pairs"]) == 3
    for c1, c2 in manifest["shared_phone_pairs"]:
        comp1 = db_session.get(Company, c1)
        comp2 = db_session.get(Company, c2)
        assert comp1.phone == comp2.phone

    # 3. 1 bid-rotation ring of 4 companies across 12 tenders
    ring = manifest["bid_rotation_ring"]
    assert len(ring["companies"]) == 4
    assert len(ring["tender_ids"]) == 12
    winners = [
        db_session.query(Bid).filter_by(tender_id=tid, is_winner=True).one().company_id
        for tid in ring["tender_ids"]
    ]
    assert set(winners) == set(ring["companies"])

    # 4. 10 payments ahead + 5 zero-progress 100% paid
    assert len(manifest["payments_ahead_contracts"]) == 10
    for cid in manifest["payments_ahead_contracts"]:
        c = db_session.get(Contract, cid)
        assert c.financial_progress_pct - c.physical_progress_pct >= 20.0

    assert len(manifest["zero_progress_paid_contracts"]) == 5
    for cid in manifest["zero_progress_paid_contracts"]:
        c = db_session.get(Contract, cid)
        assert c.financial_progress_pct == 100.0
        assert c.physical_progress_pct == 0.0

    # 5. 15 low bid variation contracts
    assert len(manifest["low_bid_variation_contracts"]) == 15
    for cid in manifest["low_bid_variation_contracts"]:
        c = db_session.get(Contract, cid)
        amounts = [b.bid_amount for b in db_session.query(Bid).filter_by(tender_id=c.tender_id)]
        cv = statistics.stdev(amounts) / statistics.mean(amounts)
        assert cv < 0.01


def test_data_access_log_records_views(db_session: Session) -> None:
    """data_access_log records dashboard views of company and director records."""
    log_entry = DataAccessLog(
        user="auditor_demo",
        entity_type="company",
        entity_id="COMP-001",
    )
    db_session.add(log_entry)
    db_session.commit()

    saved = db_session.query(DataAccessLog).filter(DataAccessLog.entity_id == "COMP-001").one()
    assert saved.entity_type == "company"
    assert saved.user == "auditor_demo"
