"""Security regression suite covering JWT alg pinning, IDOR, magic-byte upload, SSRF, SQLi, and headers."""

import base64
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from project_watch.api.auth import create_user_session, decode_token, hash_password
from project_watch.api.main import app
from project_watch.db.models import Base, Contract
from project_watch.db.models_egov import EgovProject, Organization, User
from project_watch.db.session import get_db
from project_watch.ingest.http_client import PoliteHTTPClient


@pytest.fixture()
def sec_env() -> tuple[TestClient, Session]:
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
        future=True,
    )
    Base.metadata.create_all(bind=engine)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    db = SessionLocal()

    db.add_all(
        [
            Organization(org_id="ORG-A", name="Dept A", org_type="dept", approval_status="approved"),
            Organization(org_id="ORG-B", name="Dept B", org_type="dept", approval_status="approved"),
            User(user_id="U-A", email="a@dept.example", full_name="A", password_hash=hash_password("Pass1234!"), role="dept_officer", org_id="ORG-A"),
            User(user_id="U-B", email="b@dept.example", full_name="B", password_hash=hash_password("Pass1234!"), role="dept_officer", org_id="ORG-B"),
            User(user_id="U-CON", email="c@con.example", full_name="C", password_hash=hash_password("Pass1234!"), role="contractor", org_id="ORG-B"),
            EgovProject(
                project_id="PROJ-B-1",
                org_id="ORG-B",
                name="Org B Road",
                department="Dept B",
                district="Khordha",
                state="OD",
                road_length_km=5.0,
                admin_approval_amount=10_000_000.0,
                tech_sanction_amount=10_000_000.0,
                estimated_cost=10_000_000.0,
                approved_budget=10_000_000.0,
                status="approved",
                created_by="U-B",
            ),
        ]
    )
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


def test_jwt_alg_none_rejected() -> None:
    """JWT with alg=none must be rejected."""
    hdr = base64.urlsafe_b64encode(json.dumps({"alg": "none", "typ": "JWT"}).encode()).rstrip(b"=").decode()
    pay = base64.urlsafe_b64encode(json.dumps({"sub": "U-A", "exp": 9999999999}).encode()).rstrip(b"=").decode()
    with pytest.raises(ValueError, match="Disallowed JWT algorithm"):
        decode_token(f"{hdr}.{pay}.")


def test_idor_broken_access_control_magic_bytes_sqli_headers(sec_env: tuple[TestClient, Session]) -> None:
    """Verify IDOR protection, RBAC on /rules & /audit, magic-byte upload, SQLi safety, and headers."""
    client, db = sec_env
    tok_a, _ = create_user_session(db, db.get(User, "U-A"))
    tok_con, _ = create_user_session(db, db.get(User, "U-CON"))

    # 1. Broken Access Control on /rules PATCH and /audit
    assert client.patch("/rules/copied_bid_document", json={"action": "no_action"}).status_code == 401
    assert client.patch(
        "/rules/copied_bid_document",
        json={"action": "no_action"},
        headers={"Authorization": f"Bearer {tok_con}"},
    ).status_code == 403
    assert client.get("/audit").status_code == 401

    # 2. IDOR: Dept A officer cannot create tender on Dept B's project
    idor = client.post(
        "/egov/tenders",
        json={
            "tender_id": "T-IDOR",
            "project_id": "PROJ-B-1",
            "title": "Hijacked",
            "estimated_value": 10_000_000.0,
            "submission_deadline": "2027-01-01T00:00:00Z",
        },
        headers={"Authorization": f"Bearer {tok_a}"},
    )
    assert idor.status_code == 400

    # 3. Malicious file upload disguised as .pdf (MZ executable bytes) rejected
    evil_pdf = client.post(
        "/egov/documents/upload",
        data={"entity_type": "project", "entity_id": "PROJ-B-1", "category": "DPR"},
        files={"file": ("fake.pdf", b"MZ\x90\x00evil-exe-payload", "application/pdf")},
        headers={"Authorization": f"Bearer {tok_a}"},
    )
    assert evil_pdf.status_code == 400

    # 4. SQL injection payload in query parameter safely parameterized
    sqli = client.get("/contracts?district=' OR '1'='1'; DROP TABLE contracts; --")
    assert sqli.status_code == 200
    assert db.query(Contract).count() == 0

    # 5. Security headers present
    health = client.get("/health")
    assert health.headers["x-content-type-options"] == "nosniff"
    assert health.headers["x-frame-options"] == "DENY"
    assert "content-security-policy" in health.headers


def test_ssrf_guard_blocks_internal_and_metadata_urls(tmp_path: Path) -> None:
    """PoliteHTTPClient blocks localhost, metadata IP, private IPs, and file:// scheme."""
    http = PoliteHTTPClient(cache_dir=tmp_path, delay_seconds=0.0, obey_robots=False)
    for bad_url in [
        "http://169.254.169.254/latest/meta-data/",
        "http://127.0.0.1:8000/health",
        "http://localhost:5432/",
        "http://10.0.0.1/internal",
        "file:///etc/passwd",
    ]:
        assert http.fetch_bytes(bad_url) is None
