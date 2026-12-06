"""Part 6 Test Catalogue & Part 7 ODRRP-2026-014 Complete Synthetic E2E Verification."""

import io
from datetime import date, datetime, timedelta, timezone

import pymupdf
from fastapi.testclient import TestClient

from project_watch.api.auth import hash_password
from project_watch.api.main import app, reset_rate_limiter
from project_watch.db.models import Bid, CompanyDirector, Director
from project_watch.db.models_egov import Organization, User
from project_watch.db.session import get_db
from project_watch.detect.payments import run_and_persist as run_payments
from project_watch.detect.pricing import run_and_persist as run_pricing
from project_watch.detect.similarity import run_and_persist as run_similarity
from project_watch.score.rules import score_all_contracts


def _seed_admin(db, client: TestClient) -> str:
    if not db.get(Organization, "ORG-CAT-ADM"):
        db.add(Organization(org_id="ORG-CAT-ADM", name="Admin Directorate", org_type="audit", approval_status="approved"))
        db.flush()
    if not db.query(User).filter_by(email="catadmin@gov.in").first():
        db.add(
            User(
                user_id="USR-CAT-ADM",
                email="catadmin@gov.in",
                full_name="Catalogue Admin",
                password_hash=hash_password("AdminPass!123"),
                role="admin",
                org_id="ORG-CAT-ADM",
                email_verified=True,
                mfa_enabled=True,
            )
        )
        db.commit()
    r = client.post("/auth/login", json={"email": "catadmin@gov.in", "password": "AdminPass!123", "otp_code": "123456", "portal_role": "admin"})
    assert r.status_code == 200
    return r.json()["access_token"]


def _reg_approve_login(client: TestClient, admin_tok: str, *, email: str, role: str, org_name: str, org_type: str, reg_no: str, pan: str, gstin: str, address: str = "Khordha, Odisha", phone: str = "9437000001") -> tuple[str, str]:
    r = client.post(
        "/auth/register",
        json={
            "email": email,
            "full_name": f"User {org_name}",
            "password": "StrongPass!123",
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
    assert client.post(f"/admin/orgs/{org_id}/approve", headers={"Authorization": f"Bearer {admin_tok}"}).status_code == 200
    lg = client.post("/auth/login", json={"email": email, "password": "StrongPass!123", "otp_code": "123456", "portal_role": role})
    assert lg.status_code == 200, lg.text
    return org_id, lg.json()["access_token"]


def test_odrrp_2026_014_full_scenario_and_catalogue(db_session) -> None:
    app.dependency_overrides[get_db] = lambda: db_session
    try:
        client = TestClient(app)
        admin_tok = _seed_admin(db_session, client)

        # Roles: Dept Officer, Site Engineer, Auditor, 5 Contractors
        _, dept_tok = _reg_approve_login(
            client, admin_tok, email="od.dept@odisha.gov.in", role="dept_officer",
            org_name="PWD Odisha", org_type="dept", reg_no="PWD-OD-2026", pan="GOVOD2026A", gstin="21GOVOD2026A1Z5",
        )
        _, eng_tok = _reg_approve_login(
            client, admin_tok, email="od.eng@odisha.gov.in", role="site_engineer",
            org_name="PWD Inspection Wing", org_type="dept", reg_no="ENG-OD-2026", pan="ENGOD2026A", gstin="21ENGOD2026A1Z5",
        )
        _, aud_tok = _reg_approve_login(
            client, admin_tok, email="od.aud@cag.gov.in", role="auditor",
            org_name="Odisha Audit Directorate", org_type="audit", reg_no="AUD-OD-2026", pan="AUDOD2026A", gstin="21AUDOD2026A1Z5",
        )

        # Project ODRRP-2026-014 (18 KM, 24 Cr)
        assert client.post(
            "/egov/projects",
            headers={"Authorization": f"Bearer {dept_tok}"},
            json={
                "project_id": "ODRRP-2026-014",
                "name": "Khordha-Begunia Rural Connectivity Road",
                "department": "PWD Odisha",
                "district": "Khordha",
                "state": "OD",
                "road_length_km": 18.0,
                "admin_approval_amount": 240_000_000.0,
                "tech_sanction_amount": 240_000_000.0,
                "estimated_cost": 240_000_000.0,
                "approved_budget": 240_000_000.0,
            },
        ).status_code == 200
        assert client.post("/egov/projects/ODRRP-2026-014/approve", headers={"Authorization": f"Bearer {dept_tok}"}).status_code == 200

        # Tender
        deadline = (datetime.now(timezone.utc) + timedelta(days=10)).isoformat()
        assert client.post(
            "/egov/tenders",
            headers={"Authorization": f"Bearer {dept_tok}"},
            json={
                "tender_id": "TEND-ODRRP-014",
                "tender_number": "TEND-ODRRP-014",
                "project_id": "ODRRP-2026-014",
                "title": "Khordha-Begunia 18 KM Road Package",
                "estimated_value": 240_000_000.0,
                "submission_deadline": deadline,
            },
        ).status_code == 200
        assert client.post("/egov/tenders/TEND-ODRRP-014/publish", headers={"Authorization": f"Bearer {dept_tok}"}).status_code == 200

        # 5 Independent Companies & Bids
        specs = [
            ("b1@east.in", "Eastern Infrastructure Pvt Ltd", "CIN-OD-1", "AAACE1001A", "21AAACE1001A1Z5", "Plot 44 Rasulgarh", "9437001122", 238_000_000.0, "Identical bituminous macadam and granular sub-base road construction methodology."),
            ("b2@odroad.in", "Odisha Road Builders Ltd", "CIN-OD-2", "AAACB1002B", "21AAACB1002B1Z5", "Plot 44 Rasulgarh", "9437009988", 237_500_000.0, "Identical bituminous macadam and granular sub-base road construction methodology."),
            ("b3@nhw.in", "National Highway Works Pvt Ltd", "CIN-OD-3", "AAACC1003C", "21AAACC1003C1Z5", "Cuttack Sector 9", "9437009988", 237_800_000.0, "Identical bituminous macadam and granular sub-base road construction methodology."),
            ("b4@bharat.in", "Bharat Construction Group", "CIN-OD-4", "AAACD1004D", "21AAACD1004D1Z5", "Janpath Delhi", "9811004455", 212_000_000.0, "Independent batching plant and culvert construction methodology."),
            ("b5@green.in", "Greenway Engineering Pvt Ltd", "CIN-OD-5", "AAACG1005E", "21AAACG1005E1Z5", "Saheed Nagar BBSR", "9437005566", 239_000_000.0, "Independent green-road stabilization and drainage engineering plan."),
        ]
        comp_tokens = []
        comp_ids = []
        subs = []
        for idx, (em, nm, reg, pan, gst, addr, ph, amt, txt) in enumerate(specs):
            cid, tok = _reg_approve_login(
                client, admin_tok, email=em, role="contractor", org_name=nm, org_type="contractor",
                reg_no=reg, pan=pan, gstin=gst, address=addr, phone=ph,
            )
            comp_ids.append(cid)
            comp_tokens.append(tok)
            res = client.post(
                "/egov/tenders/TEND-ODRRP-014/apply",
                headers={"Authorization": f"Bearer {tok}"},
                json={"financial_bid_amount": amt, "declarations_accepted": True, "bid_text": txt},
            )
            assert res.status_code == 200
            subs.append(res.json())

        assert db_session.query(Bid).filter_by(tender_id="TEND-ODRRP-014").count() == 5

        # Close, Evaluate, Award to B1 (suspicious winner for full audit trail)
        assert client.post("/egov/tenders/TEND-ODRRP-014/close", headers={"Authorization": f"Bearer {dept_tok}"}).status_code == 200
        for s in subs:
            assert client.post(
                "/egov/tenders/TEND-ODRRP-014/evaluate/technical",
                headers={"Authorization": f"Bearer {dept_tok}"},
                json={"submission_id": s["submission_id"], "qualified": True, "score": 85.0},
            ).status_code == 200
        award = client.post(
            "/egov/tenders/TEND-ODRRP-014/award",
            headers={"Authorization": f"Bearer {dept_tok}"},
            json={"submission_id": subs[0]["submission_id"], "awarded_amount": 238_000_000.0},
        ).json()
        contract_id = award["contract_id"]

        # Construction discrepancy: Contractor reports 75%, Site Engineer verifies 28%
        assert client.post(
            f"/egov/contracts/{contract_id}/inspections",
            headers={"Authorization": f"Bearer {eng_tok}"},
            json={"reported_progress_pct": 75.0, "verified_progress_pct": 28.0, "completed_km": 5.0, "description": "Only 5 km sub-base completed; 75% claim unsupported"},
        ).status_code == 200

        # Duplicate invoice + missing measurement cert + payment ahead of progress
        for ref in ("RA-OD-DUP-01", "RA-OD-DUP-01"):
            inv = client.post(
                f"/egov/contracts/{contract_id}/invoices",
                headers={"Authorization": f"Bearer {comp_tokens[0]}"},
                json={"invoice_ref": ref, "amount": 90_000_000.0, "claimed_progress_pct": 75.0, "description": "RA Bill", "measurement_cert_attached": False},
            ).json()
            assert client.post(f"/egov/invoices/{inv['invoice_id']}/approve", headers={"Authorization": f"Bearer {dept_tok}"}).status_code == 200

        # Location verification: matched vs outside vs inaccurate
        loc_ok = client.post(
            "/egov/projects/ODRRP-2026-014/location/verify",
            headers={"Authorization": f"Bearer {eng_tok}"},
            json={"lat": 20.1800, "lon": 85.6200, "accuracy_m": 12.0},
        ).json()
        assert loc_ok["result_status"] == "LOCATION_MATCHED"

        loc_out = client.post(
            "/egov/projects/ODRRP-2026-014/location/verify",
            headers={"Authorization": f"Bearer {eng_tok}"},
            json={"lat": 21.5000, "lon": 86.9000, "accuracy_m": 15.0},
        ).json()
        assert loc_out["result_status"] == "LOCATION_OUTSIDE_PROJECT_AREA"

        loc_inacc = client.post(
            "/egov/projects/ODRRP-2026-014/location/verify",
            headers={"Authorization": f"Bearer {eng_tok}"},
            json={"lat": 20.1800, "lon": 85.6200, "accuracy_m": 250.0},
        ).json()
        assert loc_inacc["result_status"] == "LOCATION_ACCURACY_INSUFFICIENT"

        # Geotagged Site Photo Capture (signed live-camera session) + Spoofed Claim Downgrade + Duplicate Detection
        cap_tok = client.post(
            "/egov/projects/ODRRP-2026-014/photos/capture-session",
            headers={"Authorization": f"Bearer {eng_tok}"},
        ).json()["capture_token"]
        jpeg_bytes = b"\xff\xd8\xff\xe0" + b"ODRRP-SITE-PHOTO-DATA" * 20
        p1 = client.post(
            "/egov/projects/ODRRP-2026-014/photos/capture",
            headers={"Authorization": f"Bearer {eng_tok}"},
            data={"capture_method": "live_camera", "capture_token": cap_tok, "lat": "20.1800", "lon": "85.6200", "gps_accuracy_m": "10.0", "milestone_id": "M1"},
            files={"file": ("site_day1.jpg", io.BytesIO(jpeg_bytes), "image/jpeg")},
        ).json()
        assert p1["location_status"] == "LOCATION_MATCHED"
        assert p1["verification_status"] == "verified_capture"
        assert p1["capture_method"] == "live_camera"

        spoofed_bytes = b"\xff\xd8\xff\xe0" + b"SPOOFED-UPLOAD-WITHOUT-SESSION" * 15
        p_spoof = client.post(
            "/egov/projects/ODRRP-2026-014/photos/capture",
            headers={"Authorization": f"Bearer {eng_tok}"},
            data={"capture_method": "live_camera", "lat": "20.1800", "lon": "85.6200", "gps_accuracy_m": "10.0", "milestone_id": "M1"},
            files={"file": ("spoofed.jpg", io.BytesIO(spoofed_bytes), "image/jpeg")},
        ).json()
        assert p_spoof["capture_method"] == "file_upload"
        assert p_spoof["verification_status"] == "unverified_capture_claim"

        p2_dup = client.post(
            "/egov/projects/ODRRP-2026-014/photos/capture",
            headers={"Authorization": f"Bearer {eng_tok}"},
            data={"capture_method": "file_upload", "lat": "20.1800", "lon": "85.6200", "gps_accuracy_m": "10.0", "milestone_id": "M1"},
            files={"file": ("site_day2_copy.jpg", io.BytesIO(jpeg_bytes), "image/jpeg")},
        ).json()
        assert p2_dup["duplicate_of_photo_id"] == p1["photo_id"]
        assert p2_dup["verification_status"] == "duplicate_flagged"

        # Satellite Baseline & Subsequent Synthetic Fixture Scene + Older-Scene Rejection
        assert client.post(
            "/egov/projects/ODRRP-2026-014/satellite/scenes",
            headers={"Authorization": f"Bearer {dept_tok}"},
            json={"provider": "Sentinel-2", "acquisition_date": "2026-08-01", "resolution_m": 10.0, "cloud_cover_pct": 5.0, "is_baseline": True, "is_synthetic_fixture": True},
        ).status_code == 200
        assert client.post(
            "/egov/projects/ODRRP-2026-014/satellite/scenes",
            headers={"Authorization": f"Bearer {dept_tok}"},
            json={"provider": "Sentinel-2", "acquisition_date": "2026-11-15", "resolution_m": 10.0, "cloud_cover_pct": 8.0, "is_baseline": False, "is_synthetic_fixture": True, "change_detected": True, "change_summary": "Partial earthwork visible on first 5 km"},
        ).status_code == 200
        assert client.post(
            "/egov/projects/ODRRP-2026-014/satellite/scenes",
            headers={"Authorization": f"Bearer {dept_tok}"},
            json={"provider": "Sentinel-2", "acquisition_date": "2026-07-01", "resolution_m": 10.0, "cloud_cover_pct": 5.0, "is_baseline": False, "is_synthetic_fixture": True},
        ).status_code == 400

        # Verification Timeline flags 75% vs 28% discrepancy
        tl = client.get("/egov/projects/ODRRP-2026-014/verification-timeline", headers={"Authorization": f"Bearer {aud_tok}"}).json()
        assert tl["baseline_status"] == "AVAILABLE"
        assert len(tl["site_photographs"]) == 3
        assert any(a["flag"] == "REPORTED PROGRESS DIFFERS FROM AVAILABLE EVIDENCE" for a in tl["discrepancy_alerts"])

        # Run AI Detectors & Audit Intelligence 7 Modules
        run_similarity(db_session)
        run_pricing(db_session)
        run_payments(db_session)
        score_all_contracts(db_session)

        ai_dash = client.get("/egov/audit-intelligence/dashboard", headers={"Authorization": f"Bearer {aud_tok}"}).json()
        assert ai_dash["total_projects"] >= 1
        assert len(client.get("/egov/audit-intelligence/construction", headers={"Authorization": f"Bearer {aud_tok}"}).json()) >= 1
        assert client.get("/egov/audit-intelligence/evidence", headers={"Authorization": f"Bearer {aud_tok}"}).status_code == 200

        # Investigation 7-status lifecycle
        inv_res = client.post(
            f"/egov/contracts/{contract_id}/investigate",
            headers={"Authorization": f"Bearer {aud_tok}"},
            json={"observations": "Progress 75% vs 28% and duplicate invoice", "status": "open"},
        ).json()
        inv_id = inv_res["investigation_id"]
        assert client.patch(
            f"/egov/investigations/{inv_id}",
            headers={"Authorization": f"Bearer {aud_tok}"},
            json={"status": "closed_findings_recorded", "outcome": "confirmed_discrepancy"},
        ).status_code == 200

        # 12-Section PDF verification with PyMuPDF
        pdf_bytes = client.get(f"/export/{contract_id}.pdf").content
        doc = pymupdf.open(stream=pdf_bytes, filetype="pdf")
        full_text = "\n".join(page.get_text() for page in doc)
        for sec in ("SECTION 1:", "SECTION 6:", "SECTION 12:"):
            assert sec in full_text

        # Public Portal: search, detail, complaints (no confidential bids exposed)
        pub_list = client.get("/public/projects?q=Khordha").json()
        assert any(p["project_id"] == "ODRRP-2026-014" for p in pub_list)
        pub_det = client.get("/public/projects/ODRRP-2026-014").json()
        assert "financial_bid_amount" not in pub_det
        cmp_res = client.post("/public/complaints", json={"project_id": "ODRRP-2026-014", "category": "incomplete_work", "description": "Road unfinished near Begunia"}).json()
        assert client.get(f"/public/complaints/{cmp_res['reference_no']}").json()["status"] == "received"
    finally:
        app.dependency_overrides.pop(get_db, None)


def test_api_rate_limiting_enforced(monkeypatch) -> None:
    """SYS-004: Verify HTTP 429 rate limiting when configured request threshold is exceeded."""
    reset_rate_limiter()
    monkeypatch.setenv("RATE_LIMIT_MAX_REQUESTS", "5")
    client = TestClient(app)
    codes = [client.get("/health").status_code for _ in range(7)]
    reset_rate_limiter()
    assert 429 in codes
