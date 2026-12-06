"""Tests for Google Earth Engine (GEE) auth, live scene fetch, change detection, and outage handling."""

import os
import sys
import types
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from project_watch.api.auth import hash_password
from project_watch.api.main import app
from project_watch.config.settings import get_settings
from project_watch.db.models import RoadGeometry
from project_watch.db.models_egov import EgovProject, Organization, SatelliteScene, User
from project_watch.db.session import get_db
from project_watch.detect.satellite import check_gee_health


def _seed_dept_and_project(db, client: TestClient) -> str:
    if not db.get(Organization, "ORG-GEE-DEPT"):
        db.add(Organization(org_id="ORG-GEE-DEPT", name="PWD GEE", org_type="dept", approval_status="approved"))
        db.flush()
    if not db.query(User).filter_by(email="gee.dept@gov.in").first():
        db.add(
            User(
                user_id="USR-GEE-DEPT",
                email="gee.dept@gov.in",
                full_name="GEE Officer",
                password_hash=hash_password("DeptPass!123"),
                role="dept_officer",
                org_id="ORG-GEE-DEPT",
                email_verified=True,
                mfa_enabled=True,
            )
        )
    if not db.get(EgovProject, "PRJ-GEE-001"):
        db.add(
            EgovProject(
                project_id="PRJ-GEE-001",
                org_id="ORG-GEE-DEPT",
                name="GEE Test Corridor",
                department="PWD GEE",
                district="Khordha",
                state="OD",
                road_length_km=12.0,
                admin_approval_amount=100_000_000.0,
                tech_sanction_amount=100_000_000.0,
                estimated_cost=100_000_000.0,
                approved_budget=100_000_000.0,
                status="under_construction",
                contract_id="CNT-PRJ-GEE-001",
                created_by="USR-GEE-DEPT",
            )
        )
    if not db.get(RoadGeometry, "PRJ-GEE-001"):
        db.add(RoadGeometry(contract_id="PRJ-GEE-001", geom="LINESTRING(85.6200 20.1800, 85.4800 20.1950)", source="egov", confidence="high"))
    db.commit()
    lg = client.post("/auth/login", json={"email": "gee.dept@gov.in", "password": "DeptPass!123", "otp_code": "123456"})
    assert lg.status_code == 200
    return lg.json()["access_token"]


def test_gee_missing_credentials_and_outage(db_session, monkeypatch) -> None:
    app.dependency_overrides[get_db] = lambda: db_session
    try:
        get_settings.cache_clear()
        client = TestClient(app)
        tok = _seed_dept_and_project(db_session, client)

        health = check_gee_health()
        assert health["authenticated"] is False
        assert health["status"] in ("package_missing", "credentials_missing")

        res = client.post("/egov/projects/PRJ-GEE-001/satellite/fetch-latest", headers={"Authorization": f"Bearer {tok}"})
        assert res.status_code == 503
    finally:
        get_settings.cache_clear()
        app.dependency_overrides.pop(get_db, None)


def test_gee_mocked_provider_lifecycle_baseline_compare_and_duplicate(db_session, monkeypatch) -> None:
    app.dependency_overrides[get_db] = lambda: db_session
    scenes_queue = [
        {
            "properties": {
                "system:index": "S2_SR_20260801_T45QUD",
                "system:time_start": int(datetime(2026, 8, 1, tzinfo=timezone.utc).timestamp() * 1000),
                "CLOUDY_PIXEL_PERCENTAGE": 4.5,
                "RESOLUTION_M": 10.0,
            },
            "ndvi": 0.62,
        },
        {
            "properties": {
                "system:index": "S2_SR_20260801_T45QUD",
                "system:time_start": int(datetime(2026, 8, 1, tzinfo=timezone.utc).timestamp() * 1000),
                "CLOUDY_PIXEL_PERCENTAGE": 4.5,
                "RESOLUTION_M": 10.0,
            },
            "ndvi": 0.62,
        },
        {
            "properties": {
                "system:index": "S2_SR_20261115_T45QUD",
                "system:time_start": int(datetime(2026, 11, 15, tzinfo=timezone.utc).timestamp() * 1000),
                "CLOUDY_PIXEL_PERCENTAGE": 7.2,
                "RESOLUTION_M": 10.0,
            },
            "ndvi": 0.41,
        },
    ]
    current_idx = {"i": 0}

    class _MockNum:
        def __init__(self, val):
            self._val = val

        def getInfo(self):
            return self._val

    class _MockImg:
        def __init__(self, data):
            self._data = data

        def getInfo(self):
            return {"properties": self._data["properties"]}

        def normalizedDifference(self, _bands):
            return self

        def rename(self, _name):
            return self

        def reduceRegion(self, *_args):
            return _MockNum({"NDVI": self._data["ndvi"]})

    class _MockCol:
        def filterBounds(self, _aoi):
            return self

        def filter(self, _f):
            return self

        def sort(self, _k, _asc):
            return self

        def size(self):
            return _MockNum(1)

        def first(self):
            idx = min(current_idx["i"], len(scenes_queue) - 1)
            current_idx["i"] += 1
            return _MockImg(scenes_queue[idx])

    fake_ee = types.SimpleNamespace(
        ServiceAccountCredentials=lambda sa, key_data=None: ("creds", sa, key_data),
        Initialize=lambda *_a, **_kw: None,
        Geometry=types.SimpleNamespace(Polygon=lambda coords: coords),
        Filter=types.SimpleNamespace(lt=lambda k, v: (k, v)),
        Reducer=types.SimpleNamespace(mean=lambda: "mean"),
        ImageCollection=lambda _name: _MockCol(),
        Image=lambda img: img,
    )

    monkeypatch.setitem(sys.modules, "ee", fake_ee)
    monkeypatch.setenv("GEE_PROJECT_ID", "watch-gee-test")
    monkeypatch.setenv("GEE_SERVICE_ACCOUNT", "gee-bot@watch-gee-test.iam.gserviceaccount.com")
    monkeypatch.setenv("GEE_PRIVATE_KEY", '{"type":"service_account","private_key":"fake"}')
    get_settings.cache_clear()

    try:
        client = TestClient(app)
        tok = _seed_dept_and_project(db_session, client)

        # Health check
        h = client.get("/egov/satellite/health", headers={"Authorization": f"Bearer {tok}"}).json()
        assert h["status"] == "connected"
        assert h["authenticated"] is True

        # 1. Baseline acquisition
        r1 = client.post("/egov/projects/PRJ-GEE-001/satellite/fetch-latest", headers={"Authorization": f"Bearer {tok}"}).json()
        assert r1["status"] == "ACQUIRED"
        assert r1["scene_id"] == "S2_SR_20260801_T45QUD"

        # 2. Duplicate scene detection
        r2 = client.post("/egov/projects/PRJ-GEE-001/satellite/fetch-latest", headers={"Authorization": f"Bearer {tok}"}).json()
        assert r2["status"] == "DUPLICATE_SCENE"

        # 3. Newer scene acquisition + historical preservation + change detection
        r3 = client.post("/egov/projects/PRJ-GEE-001/satellite/fetch-latest", headers={"Authorization": f"Bearer {tok}"}).json()
        assert r3["status"] == "ACQUIRED"
        assert r3["scene_id"] == "S2_SR_20261115_T45QUD"
        assert r3["change_detected"] is True

        scenes = client.get("/egov/projects/PRJ-GEE-001/satellite/scenes", headers={"Authorization": f"Bearer {tok}"}).json()
        assert len(scenes) == 2

        cmp_res = client.get("/egov/projects/PRJ-GEE-001/satellite/compare", headers={"Authorization": f"Bearer {tok}"}).json()
        assert cmp_res["status"] == "COMPARED"
        assert cmp_res["ndvi_delta"] == pytest.approx(-0.21, abs=1e-4)
        assert cmp_res["change_detected"] is True
    finally:
        get_settings.cache_clear()
        app.dependency_overrides.pop(get_db, None)


@pytest.mark.skipif(
    not (os.getenv("GEE_SERVICE_ACCOUNT") and (os.getenv("GEE_PRIVATE_KEY") or os.getenv("GEE_CREDENTIALS_PATH"))),
    reason="Live GEE credentials not configured in environment",
)
def test_gee_live_provider_real_credentials() -> None:
    health = check_gee_health()
    assert health["status"] == "connected"
    assert health["authenticated"] is True
