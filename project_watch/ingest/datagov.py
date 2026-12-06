"""Live data.gov.in PMGSY works connector with generous alias mapping."""

from typing import Any, Optional

import httpx

from project_watch.config.settings import get_settings

FIELD_MAP: dict[str, list[str]] = {
    "package_no": ["package_no", "work_id", "workid", "pmgsy_work_id", "road_code"],
    "road_name": ["road_name", "name", "work_name", "name_of_road"],
    "state": ["state", "state_name"],
    "district": ["district", "district_name"],
    "road_length_km": ["road_length_km", "length", "sanctioned_length", "road_length"],
    "estimated_cost": ["estimated_cost", "sanctioned_cost", "sanction_amount", "value_of_work"],
    "awarded_cost": ["awarded_cost", "expenditure", "funds_released", "amount_released"],
    "status": ["status", "work_status", "physical_status"],
    "physical_progress_pct": ["physical_progress_pct", "physical_progress", "progress"],
    "lat": ["lat", "latitude", "y"],
    "lon": ["lon", "long", "longitude", "x"],
}
NUMERIC_FIELDS = {"road_length_km", "estimated_cost", "awarded_cost", "physical_progress_pct", "lat", "lon"}


def _pick(row: dict[str, Any], aliases: list[str]) -> Any:
    low = {str(k).strip().lower(): v for k, v in row.items()}
    for a in aliases:
        if a in low and low[a] not in (None, ""):
            return low[a]
    return None


def normalize_pmgsy_row(row: dict[str, Any]) -> Optional[dict[str, Any]]:
    """Normalize a raw data.gov.in PMGSY JSON record into Project Watch fields."""
    out: dict[str, Any] = {}
    for field, aliases in FIELD_MAP.items():
        val = _pick(row, aliases)
        if field in NUMERIC_FIELDS:
            try:
                val = float(str(val).replace(",", "")) if val not in (None, "") else 0.0
            except ValueError:
                val = 0.0
        out[field] = val
    if not out.get("road_name"):
        return None
    if not out.get("package_no"):
        out["package_no"] = f"DATAGOV-{out['lat']:.4f}-{out['lon']:.4f}"
    out["status"] = str(out.get("status") or "ongoing").lower()
    return out


def fetch_pmgsy_from_datagov(limit: int = 100) -> list[dict[str, Any]]:
    """Fetch PMGSY works from data.gov.in when PMGSY_RESOURCE_ID & DATA_GOV_API_KEY are set."""
    settings = get_settings()
    if not (settings.pmgsy_resource_id and settings.data_gov_api_key):
        raise RuntimeError("Set PMGSY_RESOURCE_ID and DATA_GOV_API_KEY in .env to fetch live data.")
    url = f"{settings.pmgsy_api_base}/{settings.pmgsy_resource_id}"
    params = {"api-key": settings.data_gov_api_key, "format": "json", "limit": limit}
    resp = httpx.get(url, params=params, timeout=60.0)
    resp.raise_for_status()
    records = resp.json().get("records", [])
    return [r for r in (normalize_pmgsy_row(raw) for raw in records) if r is not None]
