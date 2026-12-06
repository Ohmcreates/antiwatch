"""Integration test for One Tender - Multiple Companies - Independent Bidding Accounts."""

from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

from project_watch.api.auth import hash_password
from project_watch.api.main import app
from project_watch.db.models import Bid, CompanyDirector, Contract, Director
from project_watch.db.models_egov import Organization, SystemAuditLog, User
from project_watch.db.session import get_db


def _seed_admin(db, client: TestClient, email: str = "admin-arch@gov.in") -> str:
    if not db.get(Organization, "ORG-ARCH-ADM"):
        db.add(
            Organization(
                org_id="ORG-ARCH-ADM",
                name="System Admin Directorate",
                org_type="audit",
                approval_status="approved",
            )
        )
        db.flush()
    if not db.query(User).filter_by(email=email).first():
        db.add(
            User(
                user_id="USR-ARCH-ADM",
                email=email,
                full_name="System Administrator",
                password_hash=hash_password("AdminPass!123"),
                role="admin",
                org_id="ORG-ARCH-ADM",
                email_verified=True,
                mfa_enabled=True,
            )
        )
        db.commit()
    res = client.post(
        "/auth/login",
        json={"email": email, "password": "AdminPass!123", "otp_code": "123456", "portal_role": "admin"},
    )
    assert res.status_code == 200
    return res.json()["access_token"]


def test_one_tender_multiple_companies_end_to_end(db_session) -> None:
    app.dependency_overrides[get_db] = lambda: db_session
    try:
        _run_multi_company_e2e(db_session)
    finally:
        app.dependency_overrides.pop(get_db, None)


def _run_multi_company_e2e(db_session) -> None:
    client = TestClient(app)
    admin_tok = _seed_admin(db_session, client)

    # 1. Register one government department and approve it
    r_dept = client.post(
        "/auth/register",
        json={
            "email": "pwd.arch@odisha.gov.in",
            "full_name": "Chief Engineer PWD",
            "password": "DeptPass!123",
            "role": "dept_officer",
            "org_name": "Public Works Department Odisha",
            "org_type": "dept",
            "dept_type": "PWD",
            "registration_no": "GOV-OD-PWD-01",
            "address": "Nirman Soudha, Bhubaneswar",
        },
    )
    assert r_dept.status_code == 200
    dept_org_id = r_dept.json()["org_id"]
    assert client.post(
        f"/admin/orgs/{dept_org_id}/approve",
        headers={"Authorization": f"Bearer {admin_tok}"},
    ).status_code == 200

    # Wrong portal role rejected
    bad_portal = client.post(
        "/auth/login",
        json={
            "email": "pwd.arch@odisha.gov.in",
            "password": "DeptPass!123",
            "otp_code": "123456",
            "portal_role": "contractor",
        },
    )
    assert bad_portal.status_code == 403

    dept_login = client.post(
        "/auth/login",
        json={
            "email": "pwd.arch@odisha.gov.in",
            "password": "DeptPass!123",
            "otp_code": "123456",
            "portal_role": "dept_officer",
        },
    )
    assert dept_login.status_code == 200
    dept_tok = dept_login.json()["access_token"]

    # 2. Create one road project and approve it
    r_proj = client.post(
        "/egov/projects",
        headers={"Authorization": f"Bearer {dept_tok}"},
        json={
            "project_id": "ODRRP-ARCH-001",
            "name": "Khordha-Begunia Rural Road",
            "department": "Public Works Department Odisha",
            "district": "Khordha",
            "state": "OD",
            "road_length_km": 18.0,
            "admin_approval_amount": 240_000_000.0,
            "tech_sanction_amount": 240_000_000.0,
            "estimated_cost": 240_000_000.0,
            "approved_budget": 240_000_000.0,
        },
    )
    assert r_proj.status_code == 200
    assert client.post(
        "/egov/projects/ODRRP-ARCH-001/approve",
        headers={"Authorization": f"Bearer {dept_tok}"},
    ).status_code == 200

    # 3. Publish one tender (and verify same dept can create a second tender too)
    deadline = (datetime.now(timezone.utc) + timedelta(days=14)).isoformat()
    r_tend = client.post(
        "/egov/tenders",
        headers={"Authorization": f"Bearer {dept_tok}"},
        json={
            "tender_id": "TENDER-OD-001",
            "tender_number": "TENDER-OD-001",
            "project_id": "ODRRP-ARCH-001",
            "title": "Construction of 18 KM Khordha-Begunia Road",
            "estimated_value": 240_000_000.0,
            "min_turnover": 100_000_000.0,
            "required_class": "Class-A",
            "required_docs": ["registration_cert", "pan", "gstin"],
            "submission_deadline": deadline,
        },
    )
    assert r_tend.status_code == 200
    assert client.post(
        "/egov/tenders/TENDER-OD-001/publish",
        headers={"Authorization": f"Bearer {dept_tok}"},
    ).status_code == 200

    # Second tender by same department (1:N Department -> Tender)
    r_tend2 = client.post(
        "/egov/tenders",
        headers={"Authorization": f"Bearer {dept_tok}"},
        json={
            "tender_id": "TENDER-OD-002",
            "tender_number": "TENDER-OD-002",
            "project_id": "ODRRP-ARCH-001",
            "title": "Maintenance Package Khordha",
            "estimated_value": 50_000_000.0,
            "submission_deadline": deadline,
        },
    )
    assert r_tend2.status_code == 200
    assert client.post(
        "/egov/tenders/TENDER-OD-002/publish",
        headers={"Authorization": f"Bearer {dept_tok}"},
    ).status_code == 200

    # 4-7. Register Company A, B, C, D independently
    companies_spec = [
        ("compa@eastern.in", "Eastern Infrastructure Pvt Ltd", "CIN-A-001", "AAACE0001A", "21AAACE0001A1Z5", "Plot 44 Rasulgarh Bhubaneswar", "9437001122", 238_000_000.0, "Detailed asphalt methodology with granular sub-base and bitumen macadam layer specification."),
        ("compb@odisharoad.in", "Odisha Road Builders Ltd", "CIN-B-002", "AAACB0002B", "21AAACB0002B1Z5", "Plot 44 Rasulgarh Bhubaneswar", "9437009988", 237_500_000.0, "Detailed asphalt methodology with granular sub-base and bitumen macadam layer specification."),
        ("compc@nhw.in", "National Highway Works Pvt Ltd", "CIN-C-003", "AAACC0003C", "21AAACC0003C1Z5", "Sector 9 Cuttack", "9437009988", 237_800_000.0, "Independent bridge and culvert reinforced concrete construction plan with drainage."),
        ("compd@bharat.in", "Bharat Construction Group", "CIN-D-004", "AAACD0004D", "21AAACD0004D1Z5", "78 Janpath New Delhi", "9811004455", 212_000_000.0, "Independent highway engineering plan with automated batching and quality assurance."),
    ]

    # Verify duplicate company registration is blocked
    dup_payload = {
        "email": "compa@eastern.in",
        "full_name": "Director A",
        "password": "CompPass!123",
        "role": "contractor",
        "org_name": "Eastern Infrastructure Pvt Ltd",
        "org_type": "contractor",
        "registration_no": "CIN-A-001",
        "pan_masked": "AAACE0001A",
        "gstin": "21AAACE0001A1Z5",
        "address": "Plot 44 Rasulgarh Bhubaneswar",
        "official_phone": "9437001122",
        "contractor_class": "Class-A",
        "annual_turnover": 500_000_000.0,
    }
    reg_a = client.post("/auth/register", json=dup_payload)
    assert reg_a.status_code == 200
    dup_payload["email"] = "duplicate@eastern.in"
    assert client.post("/auth/register", json=dup_payload).status_code == 409

    company_tokens: list[str] = []
    company_org_ids: list[str] = [reg_a.json()["org_id"]]
    assert client.post(
        f"/admin/orgs/{company_org_ids[0]}/approve",
        headers={"Authorization": f"Bearer {admin_tok}"},
    ).status_code == 200

    for idx, (email, name, cin, pan, gstin, addr, phone, _amt, _txt) in enumerate(companies_spec):
        if idx > 0:
            r_c = client.post(
                "/auth/register",
                json={
                    "email": email,
                    "full_name": f"Rep {name}",
                    "password": "CompPass!123",
                    "role": "contractor",
                    "org_name": name,
                    "org_type": "contractor",
                    "registration_no": cin,
                    "pan_masked": pan,
                    "gstin": gstin,
                    "address": addr,
                    "official_phone": phone,
                    "contractor_class": "Class-A",
                    "annual_turnover": 500_000_000.0,
                },
            )
            assert r_c.status_code == 200
            cid = r_c.json()["org_id"]
            company_org_ids.append(cid)
            assert client.post(
                f"/admin/orgs/{cid}/approve",
                headers={"Authorization": f"Bearer {admin_tok}"},
            ).status_code == 200

        # 8. Log in separately as each company
        lg = client.post(
            "/auth/login",
            json={"email": email, "password": "CompPass!123", "otp_code": "123456", "portal_role": "contractor"},
        )
        assert lg.status_code == 200
        assert lg.json()["user"]["org_id"] == company_org_ids[idx]
        company_tokens.append(lg.json()["access_token"])

    # Link common director between Company A and Company C
    db_session.add(Director(din="DIN-99887766", name="Ramesh Patnaik"))
    db_session.flush()
    db_session.add(CompanyDirector(company_id=company_org_ids[0], din="DIN-99887766"))
    db_session.add(CompanyDirector(company_id=company_org_ids[2], din="DIN-99887766"))
    db_session.commit()

    # 9-10. Submit four applications & four independent bids for TENDER-OD-001
    submissions = []
    for idx, tok in enumerate(company_tokens):
        elig = client.get("/egov/tenders/TENDER-OD-001/eligibility", headers={"Authorization": f"Bearer {tok}"})
        assert elig.status_code == 200
        assert elig.json()["eligible"] is True

        app_res = client.post(
            "/egov/tenders/TENDER-OD-001/apply",
            headers={"Authorization": f"Bearer {tok}"},
            json={
                "financial_bid_amount": companies_spec[idx][7],
                "declarations_accepted": True,
                "bid_text": companies_spec[idx][8],
            },
        )
        assert app_res.status_code == 200
        submissions.append(app_res.json())

    # Verify Company A can also apply to a second tender (1:N Company -> Application)
    app_a2 = client.post(
        "/egov/tenders/TENDER-OD-002/apply",
        headers={"Authorization": f"Bearer {company_tokens[0]}"},
        json={"financial_bid_amount": 48_000_000.0, "declarations_accepted": True, "bid_text": "Maintenance bid"},
    )
    assert app_a2.status_code == 200

    # 11-12. Confirm all 4 bids reference the same tender_id and 4 distinct company_ids
    bids = db_session.query(Bid).filter_by(tender_id="TENDER-OD-001").all()
    assert len(bids) == 4
    assert {b.tender_id for b in bids} == {"TENDER-OD-001"}
    assert len({b.company_id for b in bids}) == 4
    assert all(b.encrypted_financial_bid for b in bids)

    # 13. Confirm Company A cannot access Company B's bid or list tender bids
    sub_b = submissions[1]["submission_id"]
    assert client.get(f"/egov/tenders/TENDER-OD-001/bids/{sub_b}", headers={"Authorization": f"Bearer {company_tokens[0]}"}).status_code == 403
    assert client.get("/egov/tenders/TENDER-OD-001/bids", headers={"Authorization": f"Bearer {company_tokens[0]}"}).status_code == 403
    # Company A can view its own bid
    sub_a = submissions[0]["submission_id"]
    own_bid = client.get(f"/egov/tenders/TENDER-OD-001/bids/{sub_a}", headers={"Authorization": f"Bearer {company_tokens[0]}"})
    assert own_bid.status_code == 200
    assert own_bid.json()["contractor_org_id"] == company_org_ids[0]

    # Financial bids remain sealed before financial_evaluation
    sealed_list = client.get("/egov/tenders/TENDER-OD-001/bids", headers={"Authorization": f"Bearer {dept_tok}"})
    assert sealed_list.status_code == 200
    assert len(sealed_list.json()) == 4
    assert all(row["financial_bid_sealed"] is True and row["financial_bid_amount"] is None for row in sealed_list.json())

    # 14. Confirm government officer sees 4 submitted bids on department dashboard
    dept_dash = client.get("/egov/department/dashboard", headers={"Authorization": f"Bearer {dept_tok}"})
    assert dept_dash.status_code == 200
    t_row = next(t for t in dept_dash.json()["tenders"] if t["tender_id"] == "TENDER-OD-001")
    assert t_row["applications_count"] == 4
    assert t_row["submitted_bids_count"] == 4

    # 15-16. Run AI procurement analysis across all 4 bids & verify bidder relationship graph
    ai_res = client.post("/egov/tenders/TENDER-OD-001/analyze", headers={"Authorization": f"Bearer {dept_tok}"})
    assert ai_res.status_code == 200
    ai_data = ai_res.json()
    assert ai_data["bid_count"] == 4
    assert len(ai_data["company_ids"]) == 4
    assert len(ai_data["similar_bid_pairs"]) >= 1  # Company A & B identical text
    relations = {e["relation"] for e in ai_data["graph"]["edges"]}
    assert "shared_address" in relations
    assert "shared_phone" in relations
    assert "common_director" in relations

    # 17-18. Close tender, evaluate, award to Company D, verify Contract & single-award enforcement
    assert client.post("/egov/tenders/TENDER-OD-001/close", headers={"Authorization": f"Bearer {dept_tok}"}).status_code == 200
    for s in submissions:
        assert client.post(
            "/egov/tenders/TENDER-OD-001/evaluate/technical",
            headers={"Authorization": f"Bearer {dept_tok}"},
            json={"submission_id": s["submission_id"], "qualified": True, "score": 90.0},
        ).status_code == 200

    # Now financial bids are decrypted for authorized officer
    opened_list = client.get("/egov/tenders/TENDER-OD-001/bids", headers={"Authorization": f"Bearer {dept_tok}"})
    assert opened_list.status_code == 200
    assert all(row["financial_bid_sealed"] is False and row["financial_bid_amount"] is not None for row in opened_list.json())

    sub_d = submissions[3]["submission_id"]
    award_res = client.post(
        "/egov/tenders/TENDER-OD-001/award",
        headers={"Authorization": f"Bearer {dept_tok}"},
        json={"submission_id": sub_d, "awarded_amount": 212_000_000.0},
    )
    assert award_res.status_code == 200
    award_data = award_res.json()
    assert award_data["tender_id"] == "TENDER-OD-001"
    assert award_data["winning_company_id"] == company_org_ids[3]

    # Single-award enforcement: second award on same tender is rejected
    assert client.post(
        "/egov/tenders/TENDER-OD-001/award",
        headers={"Authorization": f"Bearer {dept_tok}"},
        json={"submission_id": sub_a, "awarded_amount": 238_000_000.0},
    ).status_code == 409

    c = db_session.get(Contract, award_data["contract_id"])
    assert c is not None
    assert c.tender_id == "TENDER-OD-001"
    assert c.contractor_company_id == company_org_ids[3]
    assert db_session.query(SystemAuditLog).filter(SystemAuditLog.action.in_(["bid.viewed", "bids.listed"])).count() >= 3

    # Verify Contractor D sees its awarded contract on its own dashboard, while Contractor A does not
    dash_d = client.get("/egov/contractor/dashboard", headers={"Authorization": f"Bearer {company_tokens[3]}"}).json()
    dash_a = client.get("/egov/contractor/dashboard", headers={"Authorization": f"Bearer {company_tokens[0]}"}).json()
    assert len(dash_d["contracts"]) == 1
    assert dash_d["contracts"][0]["contract_id"] == award_data["contract_id"]
    assert len(dash_a["contracts"]) == 0
