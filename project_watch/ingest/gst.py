"""GST portal lookup & HTML parser with MOCK_LOOKUPS mode."""

import hashlib
from dataclasses import dataclass
from typing import Optional

from bs4 import BeautifulSoup
from sqlalchemy.orm import Session

from project_watch.config.logging import get_logger
from project_watch.config.settings import get_settings
from project_watch.db.models import Company
from project_watch.ingest.http_client import PoliteHTTPClient

logger = get_logger(__name__)


@dataclass
class GstProfile:
    """Parsed GSTIN lookup result."""

    legal_name: str
    gstin: str
    pan_masked: Optional[str] = None
    principal_address: Optional[str] = None


def parse_gst_html(html: str) -> Optional[GstProfile]:
    """Parse GST search HTML result into GstProfile."""
    soup = BeautifulSoup(html, "html.parser")
    gstin_el = soup.find(id="gstin-value") or soup.find(class_="gstin-value")
    name_el = soup.find(id="legal-name") or soup.find(class_="legal-name")
    if not gstin_el or not name_el:
        return None

    gstin = gstin_el.get_text(strip=True)
    addr_el = soup.find(id="principal-address") or soup.find(class_="principal-address")
    pan_masked = f"{gstin[2:7]}XXXX{gstin[11]}" if len(gstin) >= 12 else None
    return GstProfile(
        legal_name=name_el.get_text(strip=True),
        gstin=gstin,
        pan_masked=pan_masked,
        principal_address=addr_el.get_text(strip=True) if addr_el else None,
    )


def mock_gst_lookup(company_name: str) -> GstProfile:
    """Deterministic synthetic GST lookup for offline/captcha-free execution."""
    digest = hashlib.sha1(company_name.lower().encode("utf-8")).hexdigest().upper()
    pan = f"AABC{digest[0]}{digest[1:5].replace('A', '1')}K"
    # Build 10-char PAN-like segment with 4 digits
    digits = "".join(str(ord(c) % 10) for c in digest[:4])
    pan_real = f"AABC{digest[0]}{digits}K"
    gstin = f"09{pan_real}1Z5"
    return GstProfile(
        legal_name=company_name,
        gstin=gstin,
        pan_masked=f"{pan_real[:5]}XXXX{pan_real[-1]}",
        principal_address=None,
    )


def enrich_company_from_gst(
    session: Session,
    company: Company,
    mock_mode: Optional[bool] = None,
    client: Optional[PoliteHTTPClient] = None,
) -> Optional[GstProfile]:
    """Look up GSTIN for `company` and update DB record."""
    settings = get_settings()
    use_mock = settings.mock_lookups if mock_mode is None else mock_mode

    profile: Optional[GstProfile] = None
    if use_mock:
        profile = mock_gst_lookup(company.name)
    else:
        http = client or PoliteHTTPClient()
        url = f"https://services.gst.gov.in/services/searchtp?name={company.name}"
        html = http.fetch_text(url, suffix=".html")
        if html:
            profile = parse_gst_html(html)

    if profile is None:
        return None

    company.gstin = profile.gstin
    if profile.pan_masked:
        company.pan_masked = profile.pan_masked
    if profile.principal_address and not company.registered_address:
        company.registered_address = profile.principal_address
    session.commit()
    return profile
