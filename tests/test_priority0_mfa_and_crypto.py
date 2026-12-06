"""Priority 0 tests: External SMTP/SMS MFA, AES-256-GCM bid encryption, key rotation, and admin user management."""

import base64
import json
import os
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from project_watch.api.auth import decrypt_bid_amount, encrypt_bid_amount, hash_password
from project_watch.api.main import app
from project_watch.api.mfa import create_and_deliver_otp
from project_watch.config.settings import get_settings
from project_watch.db.models import Bid
from project_watch.db.models_egov import Organization, OtpChallenge, SystemAuditLog, TenderApplication, User
from project_watch.db.session import get_db


def _seed_admin_and_user(db, client: TestClient) -> tuple[str, User]:
    if not db.get(Organization, "ORG-P0-ADM"):
        db.add(Organization(org_id="ORG-P0-ADM", name="Admin Org", org_type="audit", approval_status="approved"))
        db.flush()
    adm = db.query(User).filter_by(email="p0admin@gov.in").first()
    if not adm:
        adm = User(
            user_id="USR-P0-ADM",
            email="p0admin@gov.in",
            full_name="P0 Admin",
            password_hash=hash_password("AdminPass!123"),
            role="admin",
            org_id="ORG-P0-ADM",
            email_verified=True,
            mfa_enabled=True,
        )
        db.add(adm)
    target = db.query(User).filter_by(email="p0user@infra.in").first()
    if not target:
        target = User(
            user_id="USR-P0-USER",
            email="p0user@infra.in",
            full_name="P0 Contractor",
            password_hash=hash_password("UserPass!123"),
            role="contractor",
            org_id="ORG-P0-ADM",
            email_verified=True,
            mfa_enabled=True,
        )
        db.add(target)
    db.commit()
    lg = client.post("/auth/login", json={"email": "p0admin@gov.in", "password": "AdminPass!123", "otp_code": "123456"})
    assert lg.status_code == 200
    return lg.json()["access_token"], target


def test_production_rejects_dev_otp_and_enforces_smtp_sms_challenge(db_session, monkeypatch) -> None:
    app.dependency_overrides[get_db] = lambda: db_session
    try:
        client = TestClient(app)
        _, user = _seed_admin_and_user(db_session, client)

        # Production mode rejects hardcoded 123456
        monkeypatch.setenv("APP_ENV", "production")
        get_settings.cache_clear()
        r_prod = client.post("/auth/login", json={"email": "p0user@infra.in", "password": "UserPass!123", "otp_code": "123456"})
        assert r_prod.status_code == 401

        # Delivery failure when SMTP_HOST missing -> 502 (not fake success)
        r_fail = client.post("/auth/otp/request", json={"email": "p0user@infra.in", "channel": "email"})
        assert r_fail.status_code == 502

        # Mock SMTP delivery & capture sent OTP
        sent_codes: list[str] = []
        monkeypatch.setattr(
            "project_watch.api.mfa.deliver_otp_email",
            lambda _rec, code: (sent_codes.append(code) or True, "sent"),
        )
        assert client.post("/auth/otp/request", json={"email": "p0user@infra.in", "channel": "email"}).status_code == 200
        otp_code = sent_codes[-1]

        # Challenge stored as hash, never plaintext
        ch = db_session.query(OtpChallenge).filter_by(user_id=user.user_id).order_by(OtpChallenge.created_at.desc()).first()
        assert ch is not None and ch.otp_hash != otp_code

        # Wrong OTP increments attempts; 5th wrong attempt locks challenge
        for _ in range(5):
            assert client.post("/auth/login", json={"email": "p0user@infra.in", "password": "UserPass!123", "otp_code": "000000"}).status_code == 401
        assert client.post("/auth/login", json={"email": "p0user@infra.in", "password": "UserPass!123", "otp_code": otp_code}).status_code == 401

        # Fresh OTP succeeds once, then reuse is rejected
        assert client.post("/auth/otp/request", json={"email": "p0user@infra.in", "channel": "email"}).status_code == 200
        otp2 = sent_codes[-1]
        assert client.post("/auth/login", json={"email": "p0user@infra.in", "password": "UserPass!123", "otp_code": otp2}).status_code == 200
        assert client.post("/auth/login", json={"email": "p0user@infra.in", "password": "UserPass!123", "otp_code": otp2}).status_code == 401

        # 4th OTP request within window is throttled (429)
        assert client.post("/auth/otp/request", json={"email": "p0user@infra.in", "channel": "email"}).status_code == 429
    finally:
        get_settings.cache_clear()
        app.dependency_overrides.pop(get_db, None)


def test_aes256_gcm_bid_encryption_tamper_and_key_rotation(db_session, monkeypatch) -> None:
    k1 = base64.b64encode(os.urandom(32)).decode()
    k2 = base64.b64encode(os.urandom(32)).decode()
    monkeypatch.setenv("BID_ENCRYPTION_KEYS", json.dumps({"v1": k1, "v2": k2}))
    monkeypatch.setenv("BID_ENCRYPTION_ACTIVE_VERSION", "v1")

    ct = encrypt_bid_amount(238_000_000.0, "TEND-CRYPTO-1", "ORG-A")
    assert ct.startswith("v1:")
    assert decrypt_bid_amount(ct, "TEND-CRYPTO-1", "ORG-A") == 238_000_000.0

    # Tampered ciphertext rejected
    parts = ct.split(":")
    tampered = f"{parts[0]}:{parts[1]}:{parts[2][:-2]}AA"
    with pytest.raises(Exception):
        decrypt_bid_amount(tampered, "TEND-CRYPTO-1", "ORG-A")

    # Key rotation via admin endpoint with real persisted TenderApplication + Bid records
    from project_watch.db.models import Company, Tender

    app.dependency_overrides[get_db] = lambda: db_session
    try:
        client = TestClient(app)
        admin_tok, _ = _seed_admin_and_user(db_session, client)
        if not db_session.get(Company, "ORG-ROT-A"):
            db_session.add(Company(company_id="ORG-ROT-A", name="Rotate Infra", organization_id="ORG-P0-ADM"))
        if not db_session.get(Tender, "TEND-CRYPTO-1"):
            db_session.add(Tender(tender_id="TEND-CRYPTO-1", title="Crypto Tender", issuing_dept="PWD"))
        db_session.flush()
        db_session.add(
            TenderApplication(
                submission_id="SUB-ROT-1",
                tender_id="TEND-CRYPTO-1",
                contractor_org_id="ORG-P0-ADM",
                bid_id="BID-ROT-1",
                financial_bid_amount=238_000_000.0,
                encrypted_financial_bid=encrypt_bid_amount(238_000_000.0, "TEND-CRYPTO-1", "ORG-P0-ADM", key_version="v1"),
                submission_hash="h" * 64,
            )
        )
        db_session.add(
            Bid(
                bid_id="BID-ROT-1",
                tender_id="TEND-CRYPTO-1",
                company_id="ORG-ROT-A",
                application_id="SUB-ROT-1",
                bid_amount=238_000_000.0,
                encrypted_financial_bid=encrypt_bid_amount(238_000_000.0, "TEND-CRYPTO-1", "ORG-ROT-A", key_version="v1"),
            )
        )
        db_session.commit()

        monkeypatch.setenv("BID_ENCRYPTION_ACTIVE_VERSION", "v2")
        rot = client.post("/admin/crypto/rotate-bid-keys", headers={"Authorization": f"Bearer {admin_tok}"})
        assert rot.status_code == 200
        assert rot.json()["rotated_applications"] >= 1
        assert rot.json()["rotated_bids"] >= 1

        app_after = db_session.get(TenderApplication, "SUB-ROT-1")
        bid_after = db_session.get(Bid, "BID-ROT-1")
        assert app_after is not None and app_after.encrypted_financial_bid.startswith("v2:")
        assert bid_after is not None and bid_after.encrypted_financial_bid.startswith("v2:")
        assert decrypt_bid_amount(app_after.encrypted_financial_bid, "TEND-CRYPTO-1", "ORG-P0-ADM") == 238_000_000.0
        assert decrypt_bid_amount(bid_after.encrypted_financial_bid, "TEND-CRYPTO-1", "ORG-ROT-A") == 238_000_000.0
    finally:
        app.dependency_overrides.pop(get_db, None)


def test_admin_user_management_and_session_revocation(db_session) -> None:
    app.dependency_overrides[get_db] = lambda: db_session
    try:
        client = TestClient(app)
        admin_tok, user = _seed_admin_and_user(db_session, client)
        u_tok = client.post("/auth/login", json={"email": "p0user@infra.in", "password": "UserPass!123", "otp_code": "123456"}).json()["access_token"]

        assert len(client.get("/admin/users?role=contractor", headers={"Authorization": f"Bearer {admin_tok}"}).json()) >= 1
        assert client.post(f"/admin/users/{user.user_id}/suspend", headers={"Authorization": f"Bearer {admin_tok}"}).status_code == 200
        assert client.get("/auth/me", headers={"Authorization": f"Bearer {u_tok}"}).status_code == 401
        assert client.post(f"/admin/users/{user.user_id}/reactivate", headers={"Authorization": f"Bearer {admin_tok}"}).status_code == 200
        assert client.post(f"/admin/users/{user.user_id}/role", headers={"Authorization": f"Bearer {admin_tok}"}, json={"role": "auditor"}).json()["role"] == "auditor"
    finally:
        app.dependency_overrides.pop(get_db, None)
