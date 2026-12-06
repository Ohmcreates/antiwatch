"""Fallback GPS extraction from image EXIF metadata for gallery uploads."""

from typing import Optional

from PIL import Image
from PIL.ExifTags import GPSTAGS, TAGS


def _to_deg(value: tuple[float, float, float]) -> float:
    d, m, s = value
    return float(d) + float(m) / 60.0 + float(s) / 3600.0


def extract_gps(path: str) -> Optional[tuple[float, float]]:
    """Extract (lat, lon) from image EXIF GPSInfo if present."""
    try:
        img = Image.open(path)
        exif = img.getexif()
        if not exif:
            return None
        gps: dict[str, object] = {}
        for tag, val in exif.items():
            if TAGS.get(tag) == "GPSInfo" and isinstance(val, dict):
                for t, v in val.items():
                    gps[str(GPSTAGS.get(t, t))] = v
        if "GPSLatitude" not in gps or "GPSLongitude" not in gps:
            return None
        lat = _to_deg(gps["GPSLatitude"])  # type: ignore[arg-type]
        if gps.get("GPSLatitudeRef") == "S":
            lat = -lat
        lon = _to_deg(gps["GPSLongitude"])  # type: ignore[arg-type]
        if gps.get("GPSLongitudeRef") == "W":
            lon = -lon
        return lat, lon
    except Exception:
        return None
