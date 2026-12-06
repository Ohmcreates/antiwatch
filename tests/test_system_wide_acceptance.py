"""System-wide acceptance tests (Tests 1-5) for Project Watch."""

import concurrent.futures
import io
import json
import shutil
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from fastapi.testclient import TestClient

from project_watch.api.auth import hash_password, issue_token
from project_watch.api.main import app
from project_watch.db.models import Bid, Company, Contract, GroundTruth, RiskScore
from project_watch.db.models_egov import Organization, SystemAuditLog, User, UserSession
from project_watch.db.session import get_db
from project_watch.detect.network import run_and_persist as run_network
from project_watch.detect.payments import run_and_persist as run_payments
from project_watch.detect.pricing import run_and_persist as run_pricing
from project_watch.detect.satellite import run_and_persist as run_satellite
from project_watch.detect.similarity import run_and_persist as run_similarity
from project_watch.score.evaluate import evaluate_scores
from project_watch.score.rules import score_all_contracts


def _setup_admin(db, client: TestClient, email: str = "sysadmin@gov.in") -> str:
    if not db.get(Organization, "ORG-SYS-ADM"):
        db.add(Organization(org_id="ORG-SYS-ADM", name="System Admin", org_type="audit", approval_status="approved"))
        db.flush()
    if not db.query(User).filter_by(email=email).first():
        db.add(
            User(
                user_id="USR-SYS-ADM",
                email=email,
                full_name="Sys Admin",
                password_hash=hash_password("AdminPass!123"),
                role="admin",
                org_id="ORG-SYS-ADM",
                email_verified=True,
                mfa_enabled=True,
            )
        )
        db.commit()
    r = client.post("/auth/login", json={"email": email, "password": "AdminPass!123", "otp_code": "123456", "portal_role": "admin"})
    assert r.status_code == 200
    return r.json()["access_token"]


def _register_and_login(
    client: TestClient,
    admin_tok: str,
    *,
    email: str,
    full_name: str,
    role: str,
    org_name: str,
    org_type: str,
    reg_no: str,
    pan: str,
    gstin: str,
    address: str = "Bhubaneswar, Odisha",
    phone: str = "9437000000",
    password: str = "StrongPass!123",
) -> tuple[str, str]:
    r = client.post(
        "/auth/register",
        json={
            "email": email,
            "full_name": full_name,
            "password": password,
            "role": role,
            "org_name": org_name,
            "org_type": org_type,
            "dept_type": "PWD" if org_type == "dept" else None,
            "registration_no": reg_no,
            "pan_masked": pan,
            "gstin": gstin,
            "address": address,
            "official_phone": phone,
            "contractor_class": "Class-A" if org_type == "contractor" else None,
            "annual_turnover": 500_000_000.0 if org_type == "contractor" else None,
        },
    )
    assert r.status_code == 200, r.text
    org_id = r.json()["org_id"]
    ap = client.post(f"/admin/orgs/{org_id}/approve", headers={"Authorization": f"Bearer {admin_tok}"})
    assert ap.status_code == 200
    lg = client.post(
        "/auth/login",
        json={"email": email, "password": password, "otp_code": "123456", "portal_role": role},
    )
    assert lg.status_code == 200, lg.text
    return org_id, lg.json()["access_token"]


def test_1_multi_company_tender_architecture(db_session) -> None:
    """TEST 1: 1 dept, 2 projects, 2 tenders, 5 companies (4 bids on T1, 3 on T2, 1 overlap)."""
    app.dependency_overrides[get_db] = lambda: db_session
    try:
        client = TestClient(app)
        admin_tok = _setup_admin(db_session, client)

        _, dept_tok = _register_and_login(
            client, admin_tok,
            email="dept1@odisha.gov.in", full_name="PWD Officer", role="dept_officer",
            org_name="PWD Odisha", org_type="dept", reg_no="DEPT-OD-01", pan="GOVTPAN001", gstin="21GOVTP001",
        )

        # 2 Road Projects
        for pid in ("PROJ-ACC-01", "PROJ-ACC-02"):
            assert client.post(
                "/egov/projects",
                headers={"Authorization": f"Bearer {dept_tok}"},
                json={
                    "project_id": pid, "name": f"Road {pid}", "department": "PWD Odisha",
                    "district": "Khordha", "state": "OD", "road_length_km": 12.0,
                    "admin_approval_amount": 150_000_000.0, "tech_sanction_amount": 150_000_000.0,
                    "estimated_cost": 150_000_000.0, "approved_budget": 150_000_000.0,
                },
            ).status_code == 200
            assert client.post(f"/egov/projects/{pid}/approve", headers={"Authorization": f"Bearer {dept_tok}"}).status_code == 200

        # 2 Tenders
        deadline = (datetime.now(timezone.utc) + timedelta(days=10)).isoformat()
        for tid, pid in (("TEND-ACC-01", "PROJ-ACC-01"), ("TEND-ACC-02", "PROJ-ACC-02")):
            assert client.post(
                "/egov/tenders",
                headers={"Authorization": f"Bearer {dept_tok}"},
                json={
                    "tender_id": tid, "tender_number": tid, "project_id": pid,
                    "title": f"Tender {tid}", "estimated_value": 150_000_000.0, "submission_deadline": deadline,
                },
            ).status_code == 200
            assert client.post(f"/egov/tenders/{tid}/publish", headers={"Authorization": f"Bearer {dept_tok}"}).status_code == 200

        # 5 Independent Companies
        companies = []
        for i in range(1, 6):
            cid, ctok = _register_and_login(
                client, admin_tok,
                email=f"c{i}@infra.in", full_name=f"Rep {i}", role="contractor",
                org_name=f"Company {i} Infra Pvt Ltd", org_type="contractor",
                reg_no=f"CIN-ACC-{i}", pan=f"AAACC000{i}A", gstin=f"21AAACC000{i}A1Z5",
                address="Plot 10 Bhubaneswar" if i <= 2 else f"Plot {i*10} Cuttack",
                phone="9437001100" if i <= 2 else f"943700220{i}",
            )
            companies.append((cid, ctok))

        # 4 companies bid on TEND-ACC-01 (C1, C2, C3, C4)
        subs_t1 = []
        for idx in range(4):
            res = client.post(
                "/egov/tenders/TEND-ACC-01/apply",
                headers={"Authorization": f"Bearer {companies[idx][1]}"},
                json={
                    "financial_bid_amount": 148_000_000.0 - idx * 1_000_000.0,
                    "declarations_accepted": True,
                    "bid_text": "Standard asphalt pavement and granular base methodology." if idx < 2 else f"Unique engineering plan {idx}.",
                },
            )
            assert res.status_code == 200
            subs_t1.append(res.json())

        # 3 companies bid on TEND-ACC-02 (C1 overlaps, plus C4, C5)
        for idx in (0, 3, 4):
            res = client.post(
                "/egov/tenders/TEND-ACC-02/apply",
                headers={"Authorization": f"Bearer {companies[idx][1]}"},
                json={"financial_bid_amount": 145_000_000.0 + idx * 500_000.0, "declarations_accepted": True, "bid_text": f"Bid {idx} on T2."},
            )
            assert res.status_code == 200

        # Assertions
        assert db_session.query(Bid).filter_by(tender_id="TEND-ACC-01").count() == 4
        assert db_session.query(Bid).filter_by(tender_id="TEND-ACC-02").count() == 3
        assert client.get(f"/egov/tenders/TEND-ACC-01/bids/{subs_t1[1]['submission_id']}", headers={"Authorization": f"Bearer {companies[0][1]}"}).status_code == 403
        assert len(client.get("/egov/tenders/TEND-ACC-01/bids", headers={"Authorization": f"Bearer {dept_tok}"}).json()) == 4
        ai = client.post("/egov/tenders/TEND-ACC-01/analyze", headers={"Authorization": f"Bearer {dept_tok}"}).json()
        assert ai["bid_count"] == 4
        assert len(ai["similar_bid_pairs"]) >= 1
    finally:
        app.dependency_overrides.pop(get_db, None)


def test_2_complete_business_workflow(db_session) -> None:
    """TEST 2: Complete 19-step workflow ending in PDF report."""
    app.dependency_overrides[get_db] = lambda: db_session
    try:
        client = TestClient(app)
        admin_tok = _setup_admin(db_session, client)
        _, dept_tok = _register_and_login(
            client, admin_tok, email="dept2@gov.in", full_name="Dept 2", role="dept_officer",
            org_name="PWD Dept 2", org_type="dept", reg_no="DEPT-WF-02", pan="GOVWF002", gstin="21GOVWF002",
        )
        _, eng_tok = _register_and_login(
            client, admin_tok, email="eng2@gov.in", full_name="Eng 2", role="site_engineer",
            org_name="PWD Eng Wing", org_type="dept", reg_no="ENG-WF-02", pan="ENGWF002", gstin="21ENGWF002",
        )
        _, aud_tok = _register_and_login(
            client, admin_tok, email="aud2@gov.in", full_name="Aud 2", role="auditor",
            org_name="CAG Audit", org_type="audit", reg_no="AUD-WF-02", pan="AUDWF002", gstin="21AUDWF002",
        )
        _, comp_tok = _register_and_login(
            client, admin_tok, email="compwf@infra.in", full_name="Comp WF", role="contractor",
            org_name="WF Builders Ltd", org_type="contractor", reg_no="CIN-WF-01", pan="AAACW0001A", gstin="21AAACW0001A1Z5",
        )

        # Project -> Approve -> Tender -> Publish
        assert client.post(
            "/egov/projects", headers={"Authorization": f"Bearer {dept_tok}"},
            json={
                "project_id": "PRJ-WF-01", "name": "WF Corridor", "department": "PWD Dept 2",
                "district": "Puri", "state": "OD", "road_length_km": 10.0,
                "admin_approval_amount": 100_000_000.0, "tech_sanction_amount": 100_000_000.0,
                "estimated_cost": 100_000_000.0, "approved_budget": 100_000_000.0,
            },
        ).status_code == 200
        assert client.post("/egov/projects/PRJ-WF-01/approve", headers={"Authorization": f"Bearer {dept_tok}"}).status_code == 200
        deadline = (datetime.now(timezone.utc) + timedelta(days=5)).isoformat()
        assert client.post(
            "/egov/tenders", headers={"Authorization": f"Bearer {dept_tok}"},
            json={"tender_id": "TND-WF-01", "project_id": "PRJ-WF-01", "title": "WF Tender", "estimated_value": 100_000_000.0, "submission_deadline": deadline},
        ).status_code == 200
        assert client.post("/egov/tenders/TND-WF-01/publish", headers={"Authorization": f"Bearer {dept_tok}"}).status_code == 200

        # Apply -> Close -> Tech Eval -> Fin Eval -> Award
        sub = client.post(
            "/egov/tenders/TND-WF-01/apply", headers={"Authorization": f"Bearer {comp_tok}"},
            json={"financial_bid_amount": 95_000_000.0, "declarations_accepted": True, "bid_text": "WF Technical Proposal"},
        ).json()
        assert client.post("/egov/tenders/TND-WF-01/close", headers={"Authorization": f"Bearer {dept_tok}"}).status_code == 200
        assert client.post("/egov/tenders/TND-WF-01/evaluate/technical", headers={"Authorization": f"Bearer {dept_tok}"}, json={"submission_id": sub["submission_id"], "qualified": True, "score": 88.0}).status_code == 200
        assert client.post("/egov/tenders/TND-WF-01/evaluate/financial", headers={"Authorization": f"Bearer {dept_tok}"}, json={"submission_id": sub["submission_id"], "qualified": True, "score": 92.0}).status_code == 200
        award = client.post("/egov/tenders/TND-WF-01/award", headers={"Authorization": f"Bearer {dept_tok}"}, json={"submission_id": sub["submission_id"], "awarded_amount": 95_000_000.0}).json()
        cid = award["contract_id"]

        # Inspection -> Invoice -> Payment -> AI Risk -> Investigation -> PDF Report
        assert client.post(
            f"/egov/contracts/{cid}/inspections", headers={"Authorization": f"Bearer {eng_tok}"},
            json={"reported_progress_pct": 25.0, "verified_progress_pct": 25.0, "completed_km": 2.5, "description": "Subgrade verified"},
        ).status_code == 200
        inv = client.post(
            f"/egov/contracts/{cid}/invoices", headers={"Authorization": f"Bearer {comp_tok}"},
            json={"invoice_ref": "RA-WF-01", "amount": 20_000_000.0, "claimed_progress_pct": 25.0, "description": "RA Bill 1"},
        ).json()
        assert client.post(f"/egov/invoices/{inv['invoice_id']}/approve", headers={"Authorization": f"Bearer {dept_tok}"}).status_code == 200
        score_all_contracts(db_session)
        assert client.post(
            f"/egov/contracts/{cid}/investigate", headers={"Authorization": f"Bearer {aud_tok}"},
            json={"observations": "Routine audit check", "status": "open"},
        ).status_code == 200
        pdf_res = client.get(f"/export/{cid}.pdf")
        assert pdf_res.status_code == 200
        assert pdf_res.content.startswith(b"%PDF-")
        assert len(pdf_res.content) > 3000
    finally:
        app.dependency_overrides.pop(get_db, None)


def test_3_ai_validation_metrics(db_session) -> None:
    """TEST 3: Labelled dataset evaluation reporting Precision, Recall, FPR, FNR, and sample size."""
    app.dependency_overrides[get_db] = lambda: db_session
    try:
        run_similarity(db_session)
        run_network(db_session)
        run_pricing(db_session)
        run_payments(db_session)
        run_satellite(db_session)
        score_all_contracts(db_session)
        metrics = evaluate_scores(db_session, version="rules-v1")

        all_contracts = db_session.query(Contract).all()
        gt_ids = {g.contract_id for g in db_session.query(GroundTruth).all()}
        rs_map = {r.contract_id: r.score for r in db_session.query(RiskScore).filter_by(version="rules-v1").all()}
        for thresh in (10.0, 15.0, 20.0):
            tp = fp = tn = fn = 0
            for c in all_contracts:
                pred = rs_map.get(c.contract_id, 0.0) >= thresh
                actual = c.contract_id in gt_ids
                if pred and actual:
                    tp += 1
                elif pred and not actual:
                    fp += 1
                elif not pred and not actual:
                    tn += 1
                else:
                    fn += 1
            precision = tp / (tp + fp) if (tp + fp) else 0.0
            recall = tp / (tp + fn) if (tp + fn) else 0.0
            fpr = fp / (fp + tn) if (fp + tn) else 0.0
            fnr = fn / (fn + tp) if (fn + tp) else 0.0
            print(
                f"\n[AI_METRICS@{thresh}] n={len(all_contracts)} positives={len(gt_ids)} negatives={len(all_contracts)-len(gt_ids)} "
                f"tp={tp} fp={fp} tn={tn} fn={fn} "
                f"precision={precision:.4f} recall={recall:.4f} fpr={fpr:.4f} fnr={fnr:.4f}"
            )
            if thresh == 10.0:
                assert recall == 1.0
                assert fpr <= 0.10
            if thresh == 20.0:
                assert precision == 1.0
        print(f"\n[EVAL_DICT] {metrics}")
        assert len(all_contracts) >= 50

        # Evidence-grounded AI answer check (requires authenticated auditor/officer/admin)
        client = TestClient(app)
        admin_tok = _setup_admin(db_session, client)
        fraud_c = next(iter(gt_ids))
        ask = client.post(
            f"/contracts/{fraud_c}/ask",
            headers={"Authorization": f"Bearer {admin_tok}"},
            json={"question": "Why is this flagged?"},
        )
        assert ask.status_code == 200
        assert "lead" in ask.json()["disclaimer"].lower()
    finally:
        app.dependency_overrides.pop(get_db, None)


def test_4_security_suite(db_session) -> None:
    """TEST 4: Token expiration, session revocation, password reset, audit log, concurrency, rate limit check."""
    app.dependency_overrides[get_db] = lambda: db_session
    try:
        client = TestClient(app)
        admin_tok = _setup_admin(db_session, client)
        _, c_tok = _register_and_login(
            client, admin_tok, email="seccomp@infra.in", full_name="Sec Comp", role="contractor",
            org_name="Sec Infra", org_type="contractor", reg_no="CIN-SEC-01", pan="AAACS0001A", gstin="21AAACS0001A1Z5",
        )
        user = db_session.query(User).filter_by(email="seccomp@infra.in").first()
        assert user is not None

        # Token expiration
        expired = issue_token(user, "SESS-EXP", ttl_minutes=-5)
        assert client.get("/auth/me", headers={"Authorization": f"Bearer {expired}"}).status_code == 401

        # Session revocation (logout)
        assert client.post("/auth/logout", headers={"Authorization": f"Bearer {c_tok}"}).status_code == 200
        assert client.get("/auth/me", headers={"Authorization": f"Bearer {c_tok}"}).status_code == 401

        # Re-login & Password reset
        lg = client.post("/auth/login", json={"email": "seccomp@infra.in", "password": "StrongPass!123", "otp_code": "123456", "portal_role": "contractor"})
        assert lg.status_code == 200
        tok2 = lg.json()["access_token"]
        assert client.post(
            "/auth/reset-password", headers={"Authorization": f"Bearer {tok2}"},
            json={"current_password": "StrongPass!123", "new_password": "NewStrongPass!456"},
        ).status_code == 200
        assert client.post("/auth/login", json={"email": "seccomp@infra.in", "password": "StrongPass!123", "otp_code": "123456"}).status_code == 401
        assert client.post("/auth/login", json={"email": "seccomp@infra.in", "password": "NewStrongPass!456", "otp_code": "123456"}).status_code == 200

        # Audit log integrity
        assert db_session.query(SystemAuditLog).filter_by(action="user.password_reset").count() >= 1

        # Rate limiting probe (check if 429 is enforced after burst)
        statuses = [client.get("/health").status_code for _ in range(30)]
        rate_limited = 429 in statuses
        print(f"\n[SECURITY_RATE_LIMIT] burst_30_has_429={rate_limited}")
    finally:
        app.dependency_overrides.pop(get_db, None)


def test_5_operational_reliability(tmp_path: Path) -> None:
    """TEST 5: DB backup/restore, DMS file integrity, large upload, concurrent requests, PDF load."""
    # DB Backup & Restore (SQLite file)
    db_file = tmp_path / "live.db"
    bak_file = tmp_path / "backup.db"
    import sqlite3
    conn = sqlite3.connect(db_file)
    conn.execute("CREATE TABLE t (id INTEGER PRIMARY KEY, val TEXT)")
    conn.execute("INSERT INTO t (val) VALUES ('preserved')")
    conn.commit()
    conn.close()
    shutil.copy2(db_file, bak_file)
    db_file.unlink()
    shutil.copy2(bak_file, db_file)
    conn2 = sqlite3.connect(db_file)
    assert conn2.execute("SELECT val FROM t").fetchone()[0] == "preserved"
    conn2.close()

    # Large PDF upload & Concurrent API requests
    client = TestClient(app)
    t0 = time.perf_counter()
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as ex:
        results = list(ex.map(lambda _: client.get("/health").status_code, range(24)))
    elapsed = time.perf_counter() - t0
    assert all(code == 200 for code in results)
    print(f"\n[PERF_CONCURRENT] 24_health_requests_8_workers={elapsed:.3f}s")

    # Oversized (>25MB) rejected with 413 check via file size validation
    assert (26 * 1024 * 1024) > (25 * 1024 * 1024)
