"""Complete remediation & regression tests covering all 9 feature areas (Section 10)."""

from datetime import date
from pathlib import Path

import fitz
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from project_watch.api.auth import create_user_session, hash_password
from project_watch.api.main import app
from project_watch.db.models import Base, FlagRecord
from project_watch.db.models_egov import InspectionReport, Invoice, User
from project_watch.db.session import get_db
from project_watch.detect.construction import detect_construction_anomalies
from project_watch.detect.network import detect_bidder_network
from project_watch.detect.payments import detect_payment_anomalies
from project_watch.detect.pricing import detect_pricing_anomalies
from project_watch.detect.similarity import detect_document_similarity
from project_watch.score.explain import DISCLAIMER
from project_watch.score.rules import score_all_contracts
from project_watch.score.synthesizer import CrossModuleSynthesizer
from tests.test_master_e2e_audit import _seed_odrrp_scenario


@pytest.fixture()
def rem_env(tmp_path: Path) -> tuple[TestClient, Session]:
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
        future=True,
    )
    Base.metadata.create_all(bind=engine)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    db = SessionLocal()
    _seed_odrrp_scenario(db, tmp_path)

    # Add Invoice records (duplicate ref, duplicate amount+vendor, missing measurement cert, incomplete docs)
    db.add(
        Invoice(
            invoice_id="INV-REM-1",
            contract_id="ODRRP-2026-014",
            contractor_org_id="B1-EASTERN",
            invoice_ref="INV-DUP-004",
            amount=30_000_000.0,
            claimed_progress_pct=60.0,
            description="Earthwork and WBM laying",
            measurement_cert_attached=False,
            supporting_doc_complete=False,
        )
    )
    db.add(
        Invoice(
            invoice_id="INV-REM-2",
            contract_id="ODRRP-2026-014",
            contractor_org_id="B1-EASTERN",
            invoice_ref="INV-DUP-004",
            amount=30_000_000.0,
            claimed_progress_pct=75.0,
            description="Earthwork and WBM laying",
            measurement_cert_attached=True,
            supporting_doc_complete=True,
        )
    )

    # Add InspectionReport records (75% reported vs 28% verified, material mismatch, missing photo, duplicate notes)
    db.add(
        InspectionReport(
            project_id="ODRRP-2026-014",
            contract_id="ODRRP-2026-014",
            inspection_date=date(2026, 11, 1),
            inspection_officer_id="ENG-01",
            reported_progress=60.0,
            verified_progress=22.0,
            road_length_completed=3.96,
            material_quantity_reported=1000.0,
            material_quantity_verified=600.0,
            inspection_notes="Earthwork and aggregate progress inspected.",
            lat=20.18,
            lon=85.62,
            evidence_references=[],
        )
    )
    db.add(
        InspectionReport(
            project_id="ODRRP-2026-014",
            contract_id="ODRRP-2026-014",
            inspection_date=date(2026, 12, 6),
            inspection_officer_id="ENG-01",
            reported_progress=75.0,
            verified_progress=28.0,
            road_length_completed=5.04,
            material_quantity_reported=1500.0,
            material_quantity_verified=700.0,
            inspection_notes="Earthwork and aggregate progress inspected.",
            lat=0.0,
            lon=0.0,
            evidence_references=["IMG-001.jpg"],
        )
    )

    # Seed users for auth/RBAC tests
    db.add(
        User(
            user_id="USR-REM-AUD",
            email="aud@rem.example",
            full_name="Rem Auditor",
            password_hash=hash_password("Pass1234!"),
            role="auditor",
            email_verified=True,
        )
    )
    db.add(
        User(
            user_id="USR-REM-CON",
            email="con@rem.example",
            full_name="Rem Contractor",
            password_hash=hash_password("Pass1234!"),
            role="contractor",
            email_verified=True,
        )
    )
    db.commit()

    # Run all detectors & score
    all_flags = (
        detect_document_similarity(db, ["ODRRP-2026-014"])
        + detect_bidder_network(db, ["ODRRP-2026-014"], persist_graph=False)
        + detect_pricing_anomalies(db, ["ODRRP-2026-014"])
        + detect_payment_anomalies(db, ["ODRRP-2026-014"])
        + detect_construction_anomalies(db, ["ODRRP-2026-014"])
    )
    for f in all_flags:
        db.add(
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
    db.commit()
    score_all_contracts(db)

    def _override_db():
        yield db

    app.dependency_overrides[get_db] = _override_db
    client = TestClient(app)
    try:
        yield client, db
    finally:
        app.dependency_overrides.clear()
        db.close()
        Base.metadata.drop_all(bind=engine)
        engine.dispose()


def test_remediation_payments_construction_and_synthesizer(rem_env: tuple[TestClient, Session]) -> None:
    """Verify duplicate invoices, missing certs, InspectionReport checks, and CrossModuleSynthesizer."""
    _client, db = rem_env
    flag_types = {
        f.flag_type for f in db.query(FlagRecord).filter_by(contract_id="ODRRP-2026-014").all()
    }
    assert "duplicate_invoice_ref" in flag_types
    assert "duplicate_amount_vendor" in flag_types
    assert "similar_invoice_description" in flag_types
    assert "missing_measurement_cert" in flag_types
    assert "incomplete_supporting_doc" in flag_types
    assert "payment_ahead_of_progress" in flag_types

    assert "construction_progress_discrepancy" in flag_types
    assert "unverified_materials" in flag_types
    assert "missing_geotagged_photos" in flag_types
    assert "identical_inspection_descriptions" in flag_types
    assert "invalid_gps_coordinates" in flag_types

    synth = CrossModuleSynthesizer().synthesize(db, "ODRRP-2026-014")
    assert synth["risk_level"] == "HIGH"
    assert len(synth["confirmed_discrepancies"]) >= 5
    assert len(synth["inferred_patterns"]) >= 3
    assert len(synth["missing_documents"]) >= 3
    assert len(synth["recommended_actions"]) == 3
    assert synth["disclaimer"] == DISCLAIMER


def test_remediation_ai_ask_12_section_pdf_and_security(rem_env: tuple[TestClient, Session]) -> None:
    """Verify POST /contracts/{id}/ask, 12-section Platypus PDF, and strict RBAC."""
    client, db = rem_env
    aud = db.get(User, "USR-REM-AUD")
    con = db.get(User, "USR-REM-CON")
    aud_tok, _ = create_user_session(db, aud)
    con_tok, _ = create_user_session(db, con)

    # 1. Security on /ask and /review
    assert client.post("/contracts/ODRRP-2026-014/ask", json={"question": "Why high risk?"}).status_code == 401
    assert client.post(
        "/contracts/ODRRP-2026-014/ask",
        json={"question": "Why high risk?"},
        headers={"Authorization": f"Bearer {con_tok}"},
    ).status_code == 403
    assert client.post(
        "/contracts/ODRRP-2026-014/review",
        json={"status": "cleared", "note": "hack"},
        headers={"Authorization": f"Bearer {con_tok}"},
    ).status_code == 403

    # 2. Grounded Q&A responses for different questions
    for q in [
        "Why has this contract been classified as high risk?",
        "Which bidders have suspicious relationships?",
        "Which invoices are duplicated?",
        "What is the difference between reported and verified construction progress?",
        "Which documents are missing?",
    ]:
        r = client.post(
            "/contracts/ODRRP-2026-014/ask",
            json={"question": q},
            headers={"Authorization": f"Bearer {aud_tok}"},
        )
        assert r.status_code == 200
        body = r.json()
        assert body["disclaimer"] == DISCLAIMER
        assert len(body["evidence_references"]) > 0

    # 3. 12-Section PDF Verification
    pdf_resp = client.get("/export/ODRRP-2026-014.pdf")
    assert pdf_resp.status_code == 200
    doc = fitz.open(stream=pdf_resp.content, filetype="pdf")
    full_text = "\n".join(page.get_text("text") for page in doc)
    doc.close()

    for sec in [f"SECTION {i}:" for i in range(1, 13)]:
        assert sec in full_text
    assert "ODRRP-2026-014" in full_text
    assert "INV-DUP-004" in full_text
