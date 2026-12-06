"""Geodesy helpers: haversine distance and nearest-contract matching."""

import math
from typing import Optional

from shapely import wkt as shapely_wkt

from project_watch.db.models import RoadGeometry


def haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance in metres between two WGS84 points."""
    r = 6_371_000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlmb = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dlmb / 2) ** 2
    return 2.0 * r * math.asin(math.sqrt(a))


def geometry_centroid(wkt_str: str) -> Optional[tuple[float, float]]:
    """Return (lat, lon) centroid of a WKT geometry."""
    try:
        geom = shapely_wkt.loads(wkt_str)
        c = geom.centroid
        return float(c.y), float(c.x)
    except Exception:
        return None


def nearest_contract_by_coords(
    geometries: list[RoadGeometry], lat: float, lon: float
) -> tuple[Optional[str], float]:
    """Return (contract_id, distance_m) of the closest road geometry, or (None, inf)."""
    best_cid: Optional[str] = None
    best_d = float("inf")
    for g in geometries:
        pt = geometry_centroid(g.geom)
        if pt is None:
            continue
        d = haversine_m(lat, lon, pt[0], pt[1])
        if d < best_d:
            best_cid, best_d = g.contract_id, d
    return best_cid, best_d
