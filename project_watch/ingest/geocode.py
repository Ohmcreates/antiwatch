"""Geocoding road alignments from OMMAS start/end habitations via Nominatim & OSM."""

import json
import urllib.parse
from typing import Optional

from sqlalchemy.orm import Session

from project_watch.config.logging import get_logger
from project_watch.config.settings import get_settings
from project_watch.db.models import Contract, RoadGeometry
from project_watch.ingest.http_client import PoliteHTTPClient

logger = get_logger(__name__)

NOMINATIM_SEARCH_URL = "https://nominatim.openstreetmap.org/search?format=json&limit=1&q={query}"

DISTRICT_CENTROIDS: dict[str, tuple[float, float]] = {
    "Lucknow": (26.8467, 80.9462),
    "Agra": (27.1767, 78.0081),
    "Jhansi": (25.4484, 78.5685),
    "Varanasi": (25.3176, 82.9739),
    "Kanpur": (26.4499, 80.3319),
    "Gorakhpur": (26.7606, 83.3732),
}


def geocode_habitation(
    place_name: str,
    district: str,
    state: str,
    client: Optional[PoliteHTTPClient] = None,
) -> Optional[tuple[float, float]]:
    """Query Nominatim (rate-limited & cached) for a habitation's (lat, lon)."""
    http = client or PoliteHTTPClient(delay_seconds=max(1.5, get_settings().scrape_delay_seconds))
    query = urllib.parse.quote(f"{place_name}, {district}, {state}, India")
    url = NOMINATIM_SEARCH_URL.format(query=query)
    raw = http.fetch_text(url, suffix=".json")
    if not raw:
        return None
    try:
        payload = json.loads(raw)
        if payload:
            return float(payload[0]["lat"]), float(payload[0]["lon"])
    except (ValueError, KeyError, IndexError) as exc:
        logger.warning("Failed to parse Nominatim response for %s: %s", place_name, exc)
    return None


def build_road_geometry(
    contract: Contract,
    start_habitation: Optional[str] = None,
    end_habitation: Optional[str] = None,
    client: Optional[PoliteHTTPClient] = None,
    offline_fallback: bool = True,
) -> tuple[str, str, str]:
    """Build LINESTRING WKT, source, and confidence ('high', 'medium', 'low') for a contract.

    Args:
        contract: Contract ORM instance.
        start_habitation: Optional start habitation name.
        end_habitation: Optional end habitation name.
        client: Optional PoliteHTTPClient (useful for testing with mocked responses).
        offline_fallback: If True, fall back to district centroid when Nominatim yields nothing.

    Returns:
        Tuple of (wkt_linestring, source, confidence).
    """
    start_pt = (
        geocode_habitation(start_habitation, contract.district, contract.state, client=client)
        if start_habitation
        else None
    )
    end_pt = (
        geocode_habitation(end_habitation, contract.district, contract.state, client=client)
        if end_habitation
        else None
    )

    if start_pt and end_pt:
        wkt = f"LINESTRING({start_pt[1]:.5f} {start_pt[0]:.5f}, {end_pt[1]:.5f} {end_pt[0]:.5f})"
        return wkt, "nominatim", "high"

    if start_pt or end_pt:
        pt = start_pt or end_pt
        assert pt is not None
        wkt = f"LINESTRING({pt[1]:.5f} {pt[0]:.5f}, {pt[1] + 0.01:.5f} {pt[0] + 0.01:.5f})"
        return wkt, "nominatim_partial", "medium"

    if offline_fallback:
        clat, clon = DISTRICT_CENTROIDS.get(contract.district, (26.8467, 80.9462))
        wkt = f"LINESTRING({clon:.5f} {clat:.5f}, {clon + 0.015:.5f} {clat + 0.015:.5f})"
        return wkt, "district_centroid_fallback", "low"

    raise ValueError(f"Could not geocode contract {contract.contract_id}")


def geocode_missing_contracts(
    session: Session,
    client: Optional[PoliteHTTPClient] = None,
) -> int:
    """Populate `road_geometry` for contracts that do not yet have one."""
    contracts = session.query(Contract).all()
    created = 0
    for contract in contracts:
        if session.get(RoadGeometry, contract.contract_id) is not None:
            continue
        wkt, source, confidence = build_road_geometry(contract, client=client)
        session.add(
            RoadGeometry(
                contract_id=contract.contract_id,
                geom=wkt,
                source=source,
                confidence=confidence,
            )
        )
        created += 1
    session.commit()
    return created
