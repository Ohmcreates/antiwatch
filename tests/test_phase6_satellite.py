"""Phase 6 tests: satellite verification in mock mode + skipped GEE integration test."""

import json
import os
from pathlib import Path

import pytest
from sqlalchemy.orm import Session

from project_watch.db.models import Contract, SatelliteResult
from project_watch.detect.satellite import (
    build_road_and_control_buffers,
    classify_satellite_change,
    detect_satellite_anomalies,
)


def test_road_and_control_buffers_and_classification() -> None:
    """Verify 25m road buffer, 150-250m control ring, and classification logic."""
    road_buf, ctrl_ring = build_road_and_control_buffers(
        "LINESTRING(80.9000 26.8000, 80.9200 26.8100)",
        road_buffer_m=25.0,
        control_inner_m=150.0,
        control_outer_m=250.0,
    )
    assert road_buf.area > 0
    assert ctrl_ring.area > road_buf.area
    assert road_buf.intersection(ctrl_ring).area == 0.0

    assert classify_satellite_change(-0.20, 0.08, 0.15, 0.05) == "change_detected"
    assert classify_satellite_change(-0.20, 0.01, 0.15, 0.05) == "partial"
    assert classify_satellite_change(-0.02, 0.01, 0.15, 0.05) == "no_change"


def test_satellite_mock_mode_positive_negative_and_thumbnails(
    db_session: Session, synth_output_dir: Path, tmp_path: Path
) -> None:
    """Zero-progress 100%-paid contracts get severity-5 satellite flags; completed roads do not."""
    manifest = json.loads((synth_output_dir / "planted_fraud.json").read_text(encoding="utf-8"))
    zero_cids = set(manifest["zero_progress_paid_contracts"])
    ahead_cids = set(manifest["payments_ahead_contracts"])
    clean_cid = "PMGSY-UP-071"  # Completed in 2020 -> physical_progress_pct == 100.0

    target_cids = list(zero_cids | ahead_cids | {clean_cid})
    thumbs_dir = tmp_path / "thumbs"

    flags = detect_satellite_anomalies(
        db_session,
        contract_ids=target_cids,
        mock_mode=True,
        thumbs_root=thumbs_dir,
        persist_results=True,
    )
    by_cid = {f.contract_id: f for f in flags}

    for zcid in zero_cids:
        assert zcid in by_cid
        assert by_cid[zcid].flag_type == "payment_without_visible_change"
        assert by_cid[zcid].severity == 5
        assert (thumbs_dir / zcid / "before.png").exists()
        assert (thumbs_dir / zcid / "after.png").exists()

    for acid in ahead_cids:
        assert acid in by_cid
        assert by_cid[acid].flag_type == "payment_without_visible_change"

    assert clean_cid not in by_cid
    res = db_session.query(SatelliteResult).filter_by(contract_id=clean_cid).one()
    assert res.result == "change_detected"


def test_satellite_missing_geometry_returns_cannot_assess(db_session: Session) -> None:
    """Missing road_geometry returns cannot_assess flag instead of raising."""
    db_session.add(
        Contract(
            contract_id="PMGSY-SAT-NOGEOM",
            scheme="PMGSY",
            state="UP",
            district="Lucknow",
            package_no="PKG-NG",
            road_name="No Geom Road",
            road_length_km=2.0,
            estimated_cost=10_000_000.0,
        )
    )
    db_session.commit()

    flags = detect_satellite_anomalies(
        db_session, contract_ids=["PMGSY-SAT-NOGEOM"], mock_mode=True, persist_results=False
    )
    assert len(flags) == 1
    assert flags[0].flag_type == "cannot_assess"


@pytest.mark.skipif(
    not (os.getenv("EE_SERVICE_ACCOUNT") and os.getenv("EE_KEY_PATH")),
    reason="Google Earth Engine credentials (EE_SERVICE_ACCOUNT, EE_KEY_PATH) not configured.",
)
def test_satellite_live_gee_integration(db_session: Session, tmp_path: Path) -> None:
    """Live Google Earth Engine integration test (skipped unless EE credentials exist)."""
    flags = detect_satellite_anomalies(
        db_session,
        contract_ids=["PMGSY-UP-001"],
        mock_mode=False,
        thumbs_root=tmp_path / "thumbs",
        persist_results=False,
    )
    assert isinstance(flags, list)
