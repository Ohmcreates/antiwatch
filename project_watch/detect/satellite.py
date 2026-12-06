"""Satellite verification via Google Earth Engine (Phase 6).

Compares Sentinel-2 NDVI, brightness, and bare-soil index inside a 25 m road
buffer against a 150-250 m control ring between before/after windows, with
Sentinel-1 VV SAR fallback when fewer than 3 cloud-free images exist.
Supports deterministic `MOCK_SATELLITE=true` mode for offline tests and demos.
"""

import math
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Optional

from PIL import Image, ImageDraw
from shapely import wkt as shapely_wkt
from shapely.geometry import Polygon
from sqlalchemy.orm import Session

from project_watch.config.logging import configure_logging, get_logger
from project_watch.config.settings import get_settings
from project_watch.config.thresholds import get_thresholds
from project_watch.db.models import (
    Contract,
    FlagRecord,
    Payment,
    RoadGeometry,
    SatelliteResult,
)
from project_watch.db.session import get_session_factory
from project_watch.detect.base import Flag, cannot_assess_flag

logger = get_logger(__name__)


def build_road_and_control_buffers(
    wkt_geom: str,
    road_buffer_m: float,
    control_inner_m: float,
    control_outer_m: float,
) -> tuple[Polygon, Polygon]:
    """Create 25 m road buffer and 150-250 m control ring polygons in EPSG:4326."""
    geom = shapely_wkt.loads(wkt_geom)
    centroid_lat = geom.centroid.y
    meters_per_deg_lat = 111_320.0
    meters_per_deg_lon = max(1.0, 111_320.0 * math.cos(math.radians(centroid_lat)))
    avg_m_per_deg = (meters_per_deg_lat + meters_per_deg_lon) / 2.0

    road_buf = geom.buffer(road_buffer_m / avg_m_per_deg)
    inner_buf = geom.buffer(control_inner_m / avg_m_per_deg)
    outer_buf = geom.buffer(control_outer_m / avg_m_per_deg)
    control_ring = outer_buf.difference(inner_buf)
    return road_buf, control_ring


def _compute_windows(
    contract: Contract,
    payments: list[Payment],
    before_days: int,
    after_days: int,
) -> tuple[Optional[tuple[date, date]], list[tuple[tuple[date, date], float]]]:
    """Compute (before_window, [(after_window, cumulative_pct), ...])."""
    ref_start = contract.start_date or contract.award_date or contract.tender_date
    if not ref_start:
        return None, []
    before_win = (ref_start - timedelta(days=before_days), ref_start)

    after_wins: list[tuple[tuple[date, date], float]] = []
    half = after_days // 2
    for p in payments:
        if p.cumulative_pct >= 50.0:
            after_wins.append(
                ((p.paid_at - timedelta(days=half), p.paid_at + timedelta(days=half)), p.cumulative_pct)
            )
    if contract.actual_completion:
        after_wins.append(
            (
                (contract.actual_completion, contract.actual_completion + timedelta(days=after_days)),
                contract.financial_progress_pct,
            )
        )
    if not after_wins and contract.financial_progress_pct >= 50.0:
        anchor = ref_start + timedelta(days=180)
        after_wins.append(((anchor, anchor + timedelta(days=after_days)), contract.financial_progress_pct))

    return before_win, after_wins


def classify_satellite_change(
    net_ndvi_delta: float,
    net_brightness_delta: float,
    ndvi_drop_threshold: float,
    brightness_rise_threshold: float,
) -> str:
    """Classify change as 'change_detected', 'partial', or 'no_change'."""
    ndvi_dropped = (-net_ndvi_delta) >= ndvi_drop_threshold
    bright_rose = net_brightness_delta >= brightness_rise_threshold
    if ndvi_dropped and bright_rose:
        return "change_detected"
    if ndvi_dropped or bright_rose:
        return "partial"
    return "no_change"


def _write_mock_thumbnails(
    contract_id: str,
    result_label: str,
    thumbs_root: Optional[Path] = None,
) -> tuple[Path, Path]:
    """Generate deterministic before/after PNG thumbnails for the dashboard."""
    root = thumbs_root or (get_settings().processed_data_dir / "thumbs")
    cdir = root / contract_id
    cdir.mkdir(parents=True, exist_ok=True)
    before_path = cdir / "before.png"
    after_path = cdir / "after.png"

    for path, title, bg in [
        (before_path, f"{contract_id} BEFORE", (58, 95, 58)),
        (
            after_path,
            f"{contract_id} AFTER ({result_label})",
            (150, 145, 130) if result_label == "change_detected" else (62, 98, 60),
        ),
    ]:
        img = Image.new("RGB", (320, 180), color=bg)
        draw = ImageDraw.Draw(img)
        draw.line([(30, 150), (290, 30)], fill=(210, 200, 180) if result_label == "change_detected" and "AFTER" in title else (90, 115, 85), width=8)
        draw.text((12, 12), title, fill=(255, 255, 255))
        img.save(str(path))

    return before_path, after_path


def _init_earth_engine() -> Any:
    """Authenticate and initialize Google Earth Engine using service account credentials."""
    import ee

    settings = get_settings()
    sa = settings.gee_service_account or settings.ee_service_account
    key_path = settings.gee_credentials_path or settings.ee_key_path
    proj = settings.gee_project_id or None

    if sa and settings.gee_private_key:
        creds = ee.ServiceAccountCredentials(sa, key_data=settings.gee_private_key)
        ee.Initialize(creds, project=proj)
    elif sa and key_path:
        creds = ee.ServiceAccountCredentials(sa, key_path)
        ee.Initialize(creds, project=proj)
    elif key_path:
        ee.Initialize(project=proj)
    else:
        raise ValueError("Missing Google Earth Engine credentials (GEE_SERVICE_ACCOUNT and GEE_PRIVATE_KEY or GEE_CREDENTIALS_PATH)")
    return ee


def check_gee_health() -> dict[str, Any]:
    """Validate GEE package availability and service-account authentication without exposing secrets."""
    settings = get_settings()
    sa = settings.gee_service_account or settings.ee_service_account
    has_key = bool(settings.gee_private_key or settings.gee_credentials_path or settings.ee_key_path)
    try:
        import ee  # noqa: F401
    except ImportError:
        return {
            "status": "package_missing",
            "authenticated": False,
            "collection": settings.gee_collection,
            "max_cloud_pct": settings.gee_max_cloud_pct,
            "max_resolution_m": settings.gee_max_resolution_m,
            "detail": "earthengine-api package is not installed in Python environment",
        }
    if not sa or not has_key:
        return {
            "status": "credentials_missing",
            "authenticated": False,
            "collection": settings.gee_collection,
            "max_cloud_pct": settings.gee_max_cloud_pct,
            "max_resolution_m": settings.gee_max_resolution_m,
            "detail": "GEE_SERVICE_ACCOUNT or GEE_PRIVATE_KEY / GEE_CREDENTIALS_PATH not configured",
        }
    try:
        _init_earth_engine()
        return {
            "status": "connected",
            "authenticated": True,
            "project_id": settings.gee_project_id or None,
            "collection": settings.gee_collection,
            "max_cloud_pct": settings.gee_max_cloud_pct,
            "max_resolution_m": settings.gee_max_resolution_m,
            "detail": "Google Earth Engine authenticated",
        }
    except Exception as exc:
        return {
            "status": "auth_failed",
            "authenticated": False,
            "collection": settings.gee_collection,
            "max_cloud_pct": settings.gee_max_cloud_pct,
            "max_resolution_m": settings.gee_max_resolution_m,
            "detail": f"GEE authentication failed: {exc}",
        }


def _gee_retry(fn: Any, max_retries: int = 3, base_delay: float = 0.25) -> Any:
    """Execute a GEE RPC call with bounded exponential backoff on transient failures."""
    import time

    last_exc: Optional[Exception] = None
    for attempt in range(max_retries):
        try:
            return fn()
        except Exception as exc:
            last_exc = exc
            if attempt + 1 < max_retries:
                time.sleep(base_delay * (2**attempt))
    raise last_exc  # type: ignore[misc]


def fetch_latest_gee_scene(
    session: Session,
    project_id: str,
    is_baseline: bool = False,
) -> dict[str, Any]:
    """Query Google Earth Engine for newest suitable Sentinel-2 scene, preserve history, and compare."""
    from datetime import datetime, timezone
    from project_watch.db.models_egov import EgovProject, SatelliteScene

    settings = get_settings()
    proj = session.get(EgovProject, project_id)
    contract_id = proj.contract_id if proj and proj.contract_id else f"CNT-{project_id}"
    geom_row = session.get(RoadGeometry, contract_id) or session.get(RoadGeometry, project_id)
    if geom_row is None:
        return {"status": "PROJECT_GEOMETRY_UNAVAILABLE", "detail": "Approved project geometry not found"}

    health = check_gee_health()
    if not health["authenticated"]:
        return {"status": health["status"].upper(), "detail": health["detail"], "provider_health": health}

    ee = _init_earth_engine()
    road_buf, ctrl_ring = build_road_and_control_buffers(geom_row.geom, 25.0, 150.0, 250.0)
    aoi = ee.Geometry.Polygon(list(ctrl_ring.exterior.coords))

    active_collection = settings.gee_collection
    col = (
        ee.ImageCollection(active_collection)
        .filterBounds(aoi)
        .filter(ee.Filter.lt("CLOUDY_PIXEL_PERCENTAGE", settings.gee_max_cloud_pct))
        .sort("system:time_start", False)
    )
    if _gee_retry(lambda: col.size().getInfo()) == 0 and settings.gee_landsat_collection:
        active_collection = settings.gee_landsat_collection
        col = (
            ee.ImageCollection(active_collection)
            .filterBounds(aoi)
            .filter(ee.Filter.lt("CLOUD_COVER", settings.gee_max_cloud_pct))
            .sort("system:time_start", False)
        )
    if _gee_retry(lambda: col.size().getInfo()) == 0:
        return {"status": "NO SUITABLE SATELLITE IMAGERY AVAILABLE", "detail": "No cloud-filtered Sentinel-2 or Landsat imagery found for project AOI"}

    img = ee.Image(col.first())
    props = _gee_retry(lambda: img.getInfo()).get("properties", {})
    scene_id = str(props.get("system:index") or props.get("PRODUCT_ID") or f"S2-{project_id}")
    ts_ms = props.get("system:time_start")
    if not ts_ms:
        return {"status": "INVALID_SCENE_METADATA", "detail": "Scene missing acquisition timestamp"}
    acq_date = datetime.fromtimestamp(float(ts_ms) / 1000.0, tz=timezone.utc).date()
    cloud_pct = float(props.get("CLOUDY_PIXEL_PERCENTAGE", props.get("CLOUD_COVER", 0.0)))
    res_m = float(props.get("RESOLUTION_M", 30.0 if "LANDSAT" in active_collection else 10.0))

    if session.get(SatelliteScene, scene_id):
        return {"status": "DUPLICATE_SCENE", "scene_id": scene_id, "acquisition_date": acq_date.isoformat()}

    latest_existing = (
        session.query(SatelliteScene)
        .filter_by(project_id=project_id)
        .order_by(SatelliteScene.acquisition_date.desc())
        .first()
    )
    if not is_baseline and latest_existing and acq_date < latest_existing.acquisition_date:
        return {"status": "STALE_SCENE_REJECTED", "scene_id": scene_id, "acquisition_date": acq_date.isoformat()}

    quality = "INSUFFICIENT_SATELLITE_RESOLUTION" if res_m > settings.gee_max_resolution_m else "suitable"
    nir_band, red_band = ("SR_B5", "SR_B4") if "LANDSAT" in active_collection else ("B8", "B4")
    ndvi_img = img.normalizedDifference([nir_band, red_band]).rename("NDVI")
    road_geom = ee.Geometry.Polygon(list(road_buf.exterior.coords))
    ndvi_mean = float(_gee_retry(lambda: ndvi_img.reduceRegion(ee.Reducer.mean(), road_geom, int(res_m)).getInfo()).get("NDVI") or 0.0)
    bounds_list = [round(v, 6) for v in ctrl_ring.bounds]

    baseline = (
        session.query(SatelliteScene)
        .filter_by(project_id=project_id, is_baseline=True)
        .first()
    )
    change_detected = False
    change_summary = "Baseline scene registered"
    if baseline and baseline.ndvi_mean is not None and quality == "suitable":
        delta = ndvi_mean - baseline.ndvi_mean
        if delta <= -0.10:
            change_detected = True
            change_summary = f"Vegetation clearing / surface change detected (NDVI delta {delta:+.3f})"
        else:
            change_summary = f"Limited visible surface change (NDVI delta {delta:+.3f})"

    row = SatelliteScene(
        scene_id=scene_id,
        project_id=project_id,
        provider="Google Earth Engine",
        acquisition_date=acq_date,
        resolution_m=res_m,
        cloud_cover_pct=cloud_pct,
        crs="EPSG:4326",
        quality_status=quality,
        license_info=f"GEE {active_collection}",
        is_baseline=is_baseline or (baseline is None),
        is_synthetic_fixture=False,
        ndvi_mean=ndvi_mean,
        change_detected=change_detected,
        change_summary=change_summary,
        dataset_id=active_collection,
        bounds_json=bounds_list,
        processing_method="road_corridor_ndvi_differencing",
        retrieval_status="retrieved",
        algorithm_version="gee-ndvi-v1",
        confidence="medium" if quality == "suitable" else "low",
        limitations="Optical imagery subject to cloud cover, canopy occlusion, revisit intervals, and spatial resolution; change is an investigation lead, not proof.",
    )
    session.add(row)
    session.commit()
    return {
        "status": "ACQUIRED",
        "scene_id": scene_id,
        "provider": "Google Earth Engine",
        "collection": active_collection,
        "acquisition_date": acq_date.isoformat(),
        "bounds": bounds_list,
        "cloud_cover_pct": cloud_pct,
        "resolution_m": res_m,
        "quality_status": quality,
        "ndvi_mean": ndvi_mean,
        "change_detected": change_detected,
        "change_summary": change_summary,
        "algorithm_version": "gee-ndvi-v1",
    }


def _assess_gee_window(
    ee: Any,
    road_buf: Polygon,
    control_ring: Polygon,
    before_win: tuple[date, date],
    after_win: tuple[date, date],
    max_cloud_pct: float,
    min_clear_images: int,
) -> dict[str, Any]:
    """Query COPERNICUS/S2_SR_HARMONIZED with Sentinel-1 VV fallback."""
    road_geom = ee.Geometry.Polygon(list(road_buf.exterior.coords))
    ctrl_geom = ee.Geometry.Polygon(list(control_ring.exterior.coords))

    def _s2_col(w: tuple[date, date]) -> Any:
        return (
            ee.ImageCollection("COPERNICUS/S2_SR_HARMONIZED")
            .filterBounds(ctrl_geom)
            .filterDate(w[0].isoformat(), w[1].isoformat())
            .filter(ee.Filter.lt("CLOUDY_PIXEL_PERCENTAGE", max_cloud_pct))
        )

    b_col = _s2_col(before_win)
    a_col = _s2_col(after_win)
    b_count = b_col.size().getInfo()
    a_count = a_col.size().getInfo()

    if b_count >= min_clear_images and a_count >= min_clear_images:
        def _indices(img: Any) -> Any:
            ndvi = img.normalizedDifference(["B8", "B4"]).rename("NDVI")
            bright = img.select(["B2", "B3", "B4"]).reduce(ee.Reducer.mean()).divide(10000.0).rename("BRIGHT")
            bsi = img.expression(
                "((B11 + B4) - (B8 + B2)) / ((B11 + B4) + (B8 + B2))",
                {"B11": img.select("B11"), "B4": img.select("B4"), "B8": img.select("B8"), "B2": img.select("B2")},
            ).rename("BSI")
            return img.addBands([ndvi, bright, bsi])

        b_med = b_col.map(_indices).median()
        a_med = a_col.map(_indices).median()
        diff = a_med.select(["NDVI", "BRIGHT", "BSI"]).subtract(b_med.select(["NDVI", "BRIGHT", "BSI"]))
        road_stats = diff.reduceRegion(ee.Reducer.mean(), road_geom, 10).getInfo()
        ctrl_stats = diff.reduceRegion(ee.Reducer.mean(), ctrl_geom, 10).getInfo()
        return {
            "sensor": "Sentinel-2",
            "ndvi_change": (road_stats.get("NDVI") or 0.0) - (ctrl_stats.get("NDVI") or 0.0),
            "brightness_change": (road_stats.get("BRIGHT") or 0.0) - (ctrl_stats.get("BRIGHT") or 0.0),
            "control_ndvi_change": ctrl_stats.get("NDVI") or 0.0,
            "cloud_pct": max_cloud_pct,
            "image_dates": {"before_count": b_count, "after_count": a_count},
        }

    # Sentinel-1 VV fallback
    def _s1_col(w: tuple[date, date]) -> Any:
        return (
            ee.ImageCollection("COPERNICUS/S1_GRD")
            .filterBounds(ctrl_geom)
            .filterDate(w[0].isoformat(), w[1].isoformat())
            .filter(ee.Filter.listContains("transmitterReceiverPolarisation", "VV"))
            .select("VV")
        )

    s1_b, s1_a = _s1_col(before_win), _s1_col(after_win)
    if s1_b.size().getInfo() == 0 or s1_a.size().getInfo() == 0:
        return {"sensor": "Sentinel-1", "insufficient": True, "reason": "Insufficient S2 cloud-free and S1 SAR images"}

    s1_diff = s1_a.median().subtract(s1_b.median())
    r_vv = s1_diff.reduceRegion(ee.Reducer.mean(), road_geom, 10).getInfo().get("VV") or 0.0
    c_vv = s1_diff.reduceRegion(ee.Reducer.mean(), ctrl_geom, 10).getInfo().get("VV") or 0.0
    return {
        "sensor": "Sentinel-1",
        "vv_change_db": r_vv - c_vv,
        "ndvi_change": None,
        "brightness_change": None,
        "control_ndvi_change": None,
        "cloud_pct": 100.0,
        "image_dates": {"s1_fallback": True},
    }


def detect_satellite_anomalies(
    session: Session,
    contract_ids: Optional[list[str]] = None,
    mock_mode: Optional[bool] = None,
    thumbs_root: Optional[Path] = None,
    persist_results: bool = True,
) -> list[Flag]:
    """Run satellite verification for contracts and return Flag objects.

    Inputs:
        session: SQLAlchemy session.
        contract_ids: Optional subset of `contract_id`s.
        mock_mode: Override `MOCK_SATELLITE` setting.
        thumbs_root: Optional directory for before/after PNG thumbnails.
        persist_results: Whether to write `SatelliteResult` rows to DB.

    Outputs:
        List of `Flag` objects (`module="satellite"`).

    Thresholds (from `config/thresholds.yaml`):
        - `satellite.road_buffer_meters` (25.0)
        - `satellite.control_buffer_inner_meters` (150.0) & `outer` (250.0)
        - `satellite.ndvi_drop` (0.15) & `brightness_rise` (0.05)
        - `satellite.min_payment_pct_for_flag` (50.0) & `high_severity_payment_pct` (90.0)
    """
    settings = get_settings()
    cfg = get_thresholds().satellite
    if mock_mode is not None:
        use_mock = mock_mode
    elif settings.app_env.lower() == "production" or settings.gee_enabled:
        use_mock = False
    else:
        use_mock = settings.mock_satellite

    query = session.query(Contract)
    if contract_ids is not None:
        query = query.filter(Contract.contract_id.in_(contract_ids))
    contracts = query.all()

    ee = None
    if not use_mock:
        try:
            ee = _init_earth_engine()
        except Exception as exc:
            logger.warning("Earth Engine init failed (%s); falling back to cannot_assess.", exc)

    flags: list[Flag] = []
    for c in contracts:
        geom_row = session.get(RoadGeometry, c.contract_id)
        if geom_row is None:
            flags.append(cannot_assess_flag(c.contract_id, "satellite", "Missing road_geometry"))
            continue

        c_payments = session.query(Payment).filter_by(contract_id=c.contract_id).all()
        before_win, after_wins = _compute_windows(
            c, c_payments, cfg.before_window_days, cfg.after_window_days
        )
        if before_win is None or not after_wins:
            flags.append(
                cannot_assess_flag(
                    c.contract_id,
                    "satellite",
                    "Missing start_date or qualifying >=50% payment/completion window",
                )
            )
            continue

        road_buf, control_ring = build_road_and_control_buffers(
            geom_row.geom,
            cfg.road_buffer_meters,
            cfg.control_buffer_inner_meters,
            cfg.control_buffer_outer_meters,
        )

        # Evaluate latest qualifying after window
        after_win, cum_pct = after_wins[-1]

        if use_mock:
            if c.physical_progress_pct == 0.0 and c.financial_progress_pct >= 90.0:
                ndvi_chg, bright_chg, ctrl_chg = 0.01, 0.004, 0.01
            elif c.physical_progress_pct < 35.0 and c.financial_progress_pct >= 50.0:
                ndvi_chg, bright_chg, ctrl_chg = -0.02, 0.01, 0.0
            elif c.physical_progress_pct >= 80.0:
                ndvi_chg, bright_chg, ctrl_chg = -0.22, 0.09, -0.01
            else:
                ndvi_chg, bright_chg, ctrl_chg = -0.17, 0.02, 0.0

            result = classify_satellite_change(ndvi_chg, bright_chg, cfg.ndvi_drop, cfg.brightness_rise)
            cloud_pct = 8.5
            img_dates = {
                "before": [before_win[0].isoformat(), before_win[1].isoformat()],
                "after": [after_win[0].isoformat(), after_win[1].isoformat()],
                "mode": "mock",
            }
            _write_mock_thumbnails(c.contract_id, result, thumbs_root=thumbs_root)
        else:
            if ee is None:
                flags.append(cannot_assess_flag(c.contract_id, "satellite", "Earth Engine unavailable"))
                continue
            gee_res = _assess_gee_window(
                ee, road_buf, control_ring, before_win, after_win, cfg.max_cloud_pct, cfg.min_clear_images
            )
            if gee_res.get("insufficient"):
                flags.append(cannot_assess_flag(c.contract_id, "satellite", gee_res["reason"]))
                continue
            if gee_res["sensor"] == "Sentinel-1":
                vv_abs = abs(gee_res["vv_change_db"])
                result = "change_detected" if vv_abs >= cfg.sar_backscatter_change_db else "no_change"
                ndvi_chg, bright_chg, ctrl_chg = None, None, None
            else:
                ndvi_chg = gee_res["ndvi_change"]
                bright_chg = gee_res["brightness_change"]
                ctrl_chg = gee_res["control_ndvi_change"]
                result = classify_satellite_change(ndvi_chg, bright_chg, cfg.ndvi_drop, cfg.brightness_rise)
            cloud_pct = gee_res["cloud_pct"]
            img_dates = gee_res["image_dates"]

        if persist_results:
            session.add(
                SatelliteResult(
                    contract_id=c.contract_id,
                    window_before=f"{before_win[0].isoformat()}..{before_win[1].isoformat()}",
                    window_after=f"{after_win[0].isoformat()}..{after_win[1].isoformat()}",
                    ndvi_change=ndvi_chg,
                    brightness_change=bright_chg,
                    control_ndvi_change=ctrl_chg,
                    result=result,
                    cloud_pct=cloud_pct,
                    image_dates=img_dates,
                )
            )

        if cum_pct >= cfg.min_payment_pct_for_flag and result == "no_change":
            sev = 5 if cum_pct >= cfg.high_severity_payment_pct else 4
            score = 20.0 if sev == 5 else 15.0
            flags.append(
                Flag(
                    contract_id=c.contract_id,
                    module="satellite",
                    flag_type="payment_without_visible_change",
                    severity=sev,
                    score_contribution=score,
                    evidence={
                        "cumulative_pct": cum_pct,
                        "result": result,
                        "ndvi_change": ndvi_chg,
                        "brightness_change": bright_chg,
                        "control_ndvi_change": ctrl_chg,
                        "window_before": f"{before_win[0].isoformat()}..{before_win[1].isoformat()}",
                        "window_after": f"{after_win[0].isoformat()}..{after_win[1].isoformat()}",
                        "thresholds": {
                            "ndvi_drop": cfg.ndvi_drop,
                            "brightness_rise": cfg.brightness_rise,
                            "min_payment_pct": cfg.min_payment_pct_for_flag,
                        },
                    },
                    explanation=(
                        f"{cum_pct:.1f}% paid but satellite shows no surface change between "
                        f"{before_win[1].isoformat()} and {after_win[1].isoformat()}."
                    ),
                )
            )

    if persist_results:
        session.commit()
    return flags


def run_and_persist(session: Session) -> list[Flag]:
    """Run satellite verification and persist results + flags."""
    session.query(SatelliteResult).delete()
    session.query(FlagRecord).filter(FlagRecord.module == "satellite").delete()
    flags = detect_satellite_anomalies(session, persist_results=True)
    for f in flags:
        session.add(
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
    session.commit()
    logger.info("Persisted %d satellite flags.", len(flags))
    return flags


if __name__ == "__main__":
    configure_logging()
    SessionLocal = get_session_factory()
    with SessionLocal() as db_session:
        run_and_persist(db_session)
