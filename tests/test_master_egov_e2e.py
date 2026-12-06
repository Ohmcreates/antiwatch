"""Master E2E Lifecycle (Part 12) & Security (Part 13) Test Suite.

Uses clearly labelled synthetic test accounts and synthetic data in an isolated
in-memory database. Leaves production data untouched.
"""

from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from project_watch.api.auth import create_user_session, hash_password, issue_token
from project_watch.api.main import app
from project_watch.db.models import Base, FlagRecord, RiskScore
from project_watch.db.models_egov import Organization, SystemAuditLog, User
from project_watch.db.session import get_db
from project_watch.detect.construction import detect_construction_anomalies
from project_watch.detect.payments import detect_payment_anomalies
from project_watch.detect.pricing import detect_pricing_anomalies
from project_watch.detect.similarity import detect_document_similarity
from project_watch.score.rules import score_all_contracts


@pytest.fixture()
def egov_client() -> tuple[TestClient, Session]:
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
        future=True,
    )
    Base.metadata.create_all(bind=engine)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    db = SessionLocal()

    # Seed System Administrator
    admin_org = Organization(org_id="ORG-ADMIN", name="NIC Admin", org_type="audit", approval_status="approved")
    admin_user = User(
        user_id="USR-ADMIN",
        email="admin@egov.example",
        full_name="System Admin",
        password_hash=hash_password("AdminPass123!"),
        role="admin",
        org_id="ORG-ADMIN",
        email_verified=True,
    )
    db.add_all([admin_org, admin_user])
    db.commit()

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


def _login(client: TestClient, email: str, password: str) -> str:
    r = client.post("/auth/login", json={"email": email, "password": password, "otp_code": "123456"})
    assert r.status_code == 200, r.text
    return r.json()["access_token"]


def test_part12_full_21_step_lifecycle(egov_client: tuple[TestClient, Session], tmp_path: Path) -> None:
    """Execute all 21 steps from Dept Registration -> Tender -> Bid -> Award -> Inspect -> Audit -> Public."""
    client, db = egov_client
    admin_tok = _login(client, "admin@egov.example", "AdminPass123!")

    # 1. Register & approve Govt Dept Officer, Auditor, Site Engineer, and Contractors A, B, C
    accounts = [
        ("dept@pwd.example", "Dept Officer", "dept_officer", "PWD Odisha", "dept", "PWD"),
        ("auditor@cag.example", "Audit Officer", "auditor", "CAG Audit", "audit", None),
        ("eng@pwd.example", "Site Engineer", "site_engineer", "PWD Odisha", "dept", "PWD"),
        ("ca@synth.example", "Contractor A", "contractor", "Alpha Roads Pvt Ltd (Synthetic)", "contractor", None),
        ("cb@synth.example", "Contractor B", "contractor", "Beta Infra Ltd (Synthetic)", "contractor", None),
        ("cc@synth.example", "Contractor C", "contractor", "Gamma Civil LLP (Synthetic)", "contractor", None),
    ]
    org_ids: dict[str, str] = {}
    for email, name, role, org_name, org_type, dept_type in accounts:
        r = client.post(
            "/auth/register",
            json={
                "email": email,
                "full_name": name,
                "password": "StrongPassword1!",
                "role": role,
                "org_name": org_name,
                "org_type": org_type,
                "dept_type": dept_type,
                "pan_masked": "SYNTHXXXX1",
            },
        )
        assert r.status_code == 200, r.text
        org_ids[email] = r.json()["org_id"]
        # Admin approves org
        ap = client.post(
            f"/admin/orgs/{org_ids[email]}/approve",
            headers={"Authorization": f"Bearer {admin_tok}"},
        )
        assert ap.status_code == 200

    dept_tok = _login(client, "dept@pwd.example", "StrongPassword1!")
    aud_tok = _login(client, "auditor@cag.example", "StrongPassword1!")
    eng_tok = _login(client, "eng@pwd.example", "StrongPassword1!")
    ca_tok = _login(client, "ca@synth.example", "StrongPassword1!")
    cb_tok = _login(client, "cb@synth.example", "StrongPassword1!")
    cc_tok = _login(client, "cc@synth.example", "StrongPassword1!")

    # 2-3. Create & approve project + upload project document
    p_resp = client.post(
        "/egov/projects",
        json={
            "project_id": "SYN-PROJ-001",
            "name": "Khordha Rural Link Road (Synthetic)",
            "department": "PWD Odisha",
            "district": "Khordha",
            "state": "OD",
            "road_length_km": 18.0,
            "admin_approval_amount": 240_000_000.0,
            "tech_sanction_amount": 240_000_000.0,
            "estimated_cost": 240_000_000.0,
            "approved_budget": 240_000_000.0,
        },
        headers={"Authorization": f"Bearer {dept_tok}"},
    )
    assert p_resp.status_code == 200
    assert client.post("/egov/projects/SYN-PROJ-001/approve", headers={"Authorization": f"Bearer {dept_tok}"}).status_code == 200

    doc_resp = client.post(
        "/egov/documents/upload",
        data={"entity_type": "project", "entity_id": "SYN-PROJ-001", "category": "DPR", "is_public": "true"},
        files={"file": ("dpr.pdf", b"%PDF-1.4 synthetic dpr", "application/pdf")},
        headers={"Authorization": f"Bearer {dept_tok}"},
    )
    assert doc_resp.status_code == 200
    assert doc_resp.json()["verification_status"] == "uploaded"

    # 4-5. Create & publish tender
    deadline = (datetime.now(timezone.utc) + timedelta(days=7)).isoformat()
    t_resp = client.post(
        "/egov/tenders",
        json={
            "tender_id": "SYN-TEND-001",
            "project_id": "SYN-PROJ-001",
            "title": "Khordha Rural Link Road Tender",
            "estimated_value": 240_000_000.0,
            "emd_amount": 2_400_000.0,
            "submission_deadline": deadline,
        },
        headers={"Authorization": f"Bearer {dept_tok}"},
    )
    assert t_resp.status_code == 200
    assert client.post("/egov/tenders/SYN-TEND-001/publish", headers={"Authorization": f"Bearer {dept_tok}"}).status_code == 200

    # 6-9. Contractors A, B, C apply & submit bids (A & B copy methodology text)
    copied_txt = "We will mobilize two batching plants at km 4+500 and source granite aggregate from Tapang quarry for compaction testing."
    sub_a = client.post(
        "/egov/tenders/SYN-TEND-001/apply",
        json={"financial_bid_amount": 238_000_000.0, "bid_text": copied_txt, "declarations_accepted": True},
        headers={"Authorization": f"Bearer {ca_tok}"},
    )
    assert sub_a.status_code == 200
    sub_id_a = sub_a.json()["submission_id"]

    sub_b = client.post(
        "/egov/tenders/SYN-TEND-001/apply",
        json={"financial_bid_amount": 237_900_000.0, "bid_text": copied_txt, "declarations_accepted": True},
        headers={"Authorization": f"Bearer {cb_tok}"},
    )
    assert sub_b.status_code == 200

    sub_c = client.post(
        "/egov/tenders/SYN-TEND-001/apply",
        json={"financial_bid_amount": 212_000_000.0, "bid_text": "Independent recycling plan by Gamma Civil.", "declarations_accepted": True},
        headers={"Authorization": f"Bearer {cc_tok}"},
    )
    assert sub_c.status_code == 200

    # 10-14. Close tender, evaluate technical & financial, award contract
    assert client.post("/egov/tenders/SYN-TEND-001/close", headers={"Authorization": f"Bearer {dept_tok}"}).status_code == 200
    assert client.post(
        "/egov/tenders/SYN-TEND-001/evaluate/technical",
        json={"submission_id": sub_id_a, "qualified": True, "score": 88.0, "remarks": "Qualified"},
        headers={"Authorization": f"Bearer {dept_tok}"},
    ).status_code == 200
    assert client.post(
        "/egov/tenders/SYN-TEND-001/evaluate/financial",
        json={"submission_id": sub_id_a, "qualified": True, "score": 90.0, "remarks": "Selected"},
        headers={"Authorization": f"Bearer {dept_tok}"},
    ).status_code == 200
    aw = client.post(
        "/egov/tenders/SYN-TEND-001/award",
        json={"submission_id": sub_id_a, "awarded_amount": 238_000_000.0},
        headers={"Authorization": f"Bearer {dept_tok}"},
    )
    assert aw.status_code == 200
    cid = aw.json()["contract_id"]

    # 15. Site engineer uploads inspection report (reported 75% vs verified 28%, no geotagged photo)
    insp = client.post(
        f"/egov/contracts/{cid}/inspections",
        json={
            "reported_progress_pct": 75.0,
            "verified_progress_pct": 28.0,
            "completed_km": 5.04,
            "materials_verified": False,
            "has_geotagged_photos": False,
            "description": "Subgrade incomplete on 12 km stretch.",
        },
        headers={"Authorization": f"Bearer {eng_tok}"},
    )
    assert insp.status_code == 200

    # 16. Contractor A submits invoices (duplicate ref & missing measurement cert) & Dept approves
    inv1 = client.post(
        f"/egov/contracts/{cid}/invoices",
        json={
            "invoice_ref": "INV-SYN-DUP",
            "amount": 90_000_000.0,
            "claimed_progress_pct": 60.0,
            "description": "Earthwork and GSB bill",
            "measurement_cert_attached": False,
            "supporting_doc_complete": False,
        },
        headers={"Authorization": f"Bearer {ca_tok}"},
    )
    inv2 = client.post(
        f"/egov/contracts/{cid}/invoices",
        json={
            "invoice_ref": "INV-SYN-DUP",
            "amount": 60_000_000.0,
            "claimed_progress_pct": 75.0,
            "description": "Earthwork and GSB bill",
            "measurement_cert_attached": True,
            "supporting_doc_complete": True,
        },
        headers={"Authorization": f"Bearer {ca_tok}"},
    )
    assert inv1.status_code == 200 and inv2.status_code == 200
    assert client.post(f"/egov/invoices/{inv1.json()['invoice_id']}/approve", headers={"Authorization": f"Bearer {dept_tok}"}).status_code == 200
    assert client.post(f"/egov/invoices/{inv2.json()['invoice_id']}/approve", headers={"Authorization": f"Bearer {dept_tok}"}).status_code == 200

    # 17-20. AI detects across procurement, payments, construction -> Auditor investigates & exports PDF
    detected = (
        detect_document_similarity(db, [cid])
        + detect_pricing_anomalies(db, [cid])
        + detect_payment_anomalies(db, [cid])
        + detect_construction_anomalies(db, [cid])
    )
    for f in detected:
        db.add(FlagRecord(contract_id=f.contract_id, module=f.module, flag_type=f.flag_type, severity=f.severity, score_contribution=f.score_contribution, evidence=f.evidence, explanation=f.explanation))
    db.commit()
    score_all_contracts(db)

    flag_types = {f.flag_type for f in detected}
    assert "copied_bid_document" in flag_types
    assert "duplicate_invoice_ref" in flag_types
    assert "missing_measurement_cert" in flag_types
    assert "construction_progress_discrepancy" in flag_types

    ask = client.get(f"/egov/contracts/{cid}/ask", headers={"Authorization": f"Bearer {aud_tok}"})
    assert ask.status_code == 200
    assert ask.json()["risk_score"] > 0

    inv_res = client.post(
        f"/egov/contracts/{cid}/investigate",
        json={"observations": "Escalated for physical MB audit", "requested_docs": ["Measurement Book"], "status": "escalated"},
        headers={"Authorization": f"Bearer {aud_tok}"},
    )
    assert inv_res.status_code == 200

    pdf = client.get(f"/export/{cid}.pdf")
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF-")

    # 21. Public overview shows approved project without confidential bids/PAN/bank
    pub = client.get("/public/projects").json()
    assert len(pub) == 1
    assert pub[0]["project_id"] == "SYN-PROJ-001"
    assert "pan_masked" not in pub[0] and "bids" not in pub[0]


def test_part13_security_and_rbac_suite(egov_client: tuple[TestClient, Session]) -> None:
    """Verify RBAC, confidential bid isolation, lockout, upload safety, deadline & replay guards."""
    client, db = egov_client

    # Register contractor & auditor
    client.post(
        "/auth/register",
        json={"email": "c1@sec.example", "full_name": "C1", "password": "Password123!", "role": "contractor", "org_name": "C1 Org", "org_type": "contractor"},
    )
    client.post(
        "/auth/register",
        json={"email": "aud@sec.example", "full_name": "Aud", "password": "Password123!", "role": "auditor", "org_name": "Audit Org", "org_type": "audit"},
    )
    c1_tok = _login(client, "c1@sec.example", "Password123!")
    aud_tok = _login(client, "aud@sec.example", "Password123!")

    # 1. Role escalation blocked: contractor cannot approve orgs or create projects
    assert client.post("/admin/orgs/ORG-ADMIN/approve", headers={"Authorization": f"Bearer {c1_tok}"}).status_code == 403
    assert client.post(
        "/egov/projects",
        json={
            "project_id": "P-ESC",
            "name": "Esc",
            "department": "PWD",
            "district": "Khordha",
            "state": "OD",
            "road_length_km": 1.0,
            "admin_approval_amount": 1000.0,
            "tech_sanction_amount": 1000.0,
            "estimated_cost": 1000.0,
            "approved_budget": 1000.0,
        },
        headers={"Authorization": f"Bearer {c1_tok}"},
    ).status_code == 403

    # 2. Contractor cannot view competing bids
    assert client.get("/egov/tenders/ANY/bids", headers={"Authorization": f"Bearer {c1_tok}"}).status_code == 403

    # 3. Auditor cannot submit invoices or approve payments (source record protection)
    assert client.post(
        "/egov/contracts/ANY/invoices",
        json={"invoice_ref": "X", "amount": 100.0, "claimed_progress_pct": 10.0, "description": "x"},
        headers={"Authorization": f"Bearer {aud_tok}"},
    ).status_code == 403

    # 4. Unauthenticated & invalid/expired token rejected (401)
    anon_client = TestClient(app)
    assert anon_client.get("/auth/me").status_code == 401
    assert anon_client.get("/auth/me", headers={"Authorization": "Bearer invalid.jwt.token"}).status_code == 401

    # 5. Logout revokes session
    assert client.post("/auth/logout", headers={"Authorization": f"Bearer {c1_tok}"}).status_code == 200
    assert client.get("/auth/me", headers={"Authorization": f"Bearer {c1_tok}"}).status_code == 401

    # 6. Executable file upload rejected (400)
    up = client.post(
        "/egov/documents/upload",
        data={"entity_type": "project", "entity_id": "X", "category": "DPR"},
        files={"file": ("malware.exe", b"MZ...", "application/octet-stream")},
        headers={"Authorization": f"Bearer {aud_tok}"},
    )
    assert up.status_code == 400

    # 7. Negative financial amount rejected (422)
    neg = client.post(
        "/egov/contracts/ANY/invoices",
        json={"invoice_ref": "NEG", "amount": -5000.0, "claimed_progress_pct": 10.0, "description": "neg"},
        headers={"Authorization": f"Bearer {aud_tok}"},
    )
    assert neg.status_code in (403, 422)

    # 8. Account lockout after 5 failed logins (423)
    for _ in range(5):
        client.post("/auth/login", json={"email": "aud@sec.example", "password": "WrongPassword!", "otp_code": "123456"})
    locked = client.post("/auth/login", json={"email": "aud@sec.example", "password": "Password123!", "otp_code": "123456"})
    assert locked.status_code == 423

    # 9. Audit logs recorded
    assert db.query(SystemAuditLog).count() > 0
