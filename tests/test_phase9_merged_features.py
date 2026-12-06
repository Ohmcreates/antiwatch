"""Phase 9 tests: merged features (observations/GPS, stylometry, rules, audit, CSV, datagov)."""

import io
from pathlib import Path

from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy.orm import Session

from project_watch.api.auth import create_user_session, hash_password
from project_watch.api.main import app, escape_csv_cell
from project_watch.config.settings import get_settings
from project_watch.core.geo import geometry_centroid, haversine_m
from project_watch.db.models import RoadGeometry
from project_watch.db.models_egov import User
from project_watch.db.session import get_db
from project_watch.detect.stylometry import style_similarity
from project_watch.ingest.datagov import normalize_pmgsy_row


def test_haversine_and_stylometry_and_datagov_and_csv_escape() -> None:
    """Verify geodesy, stylometry, data.gov.in normalization, and CSV formula escaping."""
    assert haversine_m(26.8467, 80.9462, 26.8467, 80.9462) == 0.0
    assert haversine_m(26.8467, 80.9462, 26.8567, 80.9462) > 1000.0

    sim_same = style_similarity(
        "The bidder shall hereby execute the road work under the prescribed norms.",
        "The bidder shall hereby execute the link work under the prescribed norms.",
    )
    assert sim_same > 0.95

    norm = normalize_pmgsy_row(
        {
            "work_id": "UP-DG-001",
            "road_name": "Test Link Road",
            "district_name": "Lucknow",
            "sanctioned_cost": "12,500,000",
            "latitude": "26.85",
            "longitude": "80.95",
        }
    )
    assert norm is not None
    assert norm["package_no"] == "UP-DG-001"
    assert norm["estimated_cost"] == 12500000.0

    assert escape_csv_cell("=CMD|'/C calc'!A0") == "'=CMD|'/C calc'!A0"
    assert escape_csv_cell("PMGSY-UP-001") == "PMGSY-UP-001"


def test_observations_rules_audit_and_csv_endpoints(
    db_session: Session, tmp_path: Path, monkeypatch
) -> None:
    """Verify field photo upload+GPS match, rules PATCH, audit trail, and CSV export."""
    monkeypatch.setattr(get_settings(), "upload_dir", tmp_path)

    def _override_db():
        yield db_session

    app.dependency_overrides[get_db] = _override_db
    client = TestClient(app)
    try:
        geom = db_session.get(RoadGeometry, "PMGSY-UP-031")
        assert geom is not None
        lat, lon = geometry_centroid(geom.geom)  # type: ignore[misc]

        img_buf = io.BytesIO()
        Image.new("RGB", (64, 64), color=(80, 120, 80)).save(img_buf, format="JPEG")
        img_buf.seek(0)

        # On-site photo upload -> matched == 1
        resp = client.post(
            "/contracts/PMGSY-UP-031/observations",
            files={"file": ("site.jpg", img_buf, "image/jpeg")},
            data={"lat": str(lat), "lon": str(lon), "note": "Verified on site"},
        )
        assert resp.status_code == 200
        assert resp.json()["matched"] == 1
        assert resp.json()["distance_m"] == 0.0

        # List observations
        list_resp = client.get("/contracts/PMGSY-UP-031/observations")
        assert list_resp.status_code == 200
        assert len(list_resp.json()) == 1

        # Rules GET & PATCH (authenticated admin/auditor)
        adm = User(
            user_id="USR-P9-ADM",
            email="adm@p9.example",
            full_name="P9 Admin",
            password_hash=hash_password("Pass1234!"),
            role="admin",
        )
        db_session.add(adm)
        db_session.commit()
        adm_tok, _ = create_user_session(db_session, adm)
        hdrs = {"Authorization": f"Bearer {adm_tok}"}

        rules_resp = client.get("/rules")
        assert rules_resp.status_code == 200
        assert len(rules_resp.json()) >= 5
        patch_resp = client.patch("/rules/copied_bid_document", json={"action": "escalate"}, headers=hdrs)
        assert patch_resp.status_code == 200
        assert patch_resp.json()["action"] == "escalate"

        # Audit trail & CSV export
        audit_resp = client.get("/audit", headers=hdrs)
        assert audit_resp.status_code == 200
        csv_resp = client.get("/export/contracts.csv")
        assert csv_resp.status_code == 200
        assert "PMGSY-UP-031" in csv_resp.text
    finally:
        app.dependency_overrides.clear()
