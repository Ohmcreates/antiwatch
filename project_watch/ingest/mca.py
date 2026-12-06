"""MCA21 company master data & director lookup with MOCK_LOOKUPS mode."""

import hashlib
from dataclasses import dataclass, field
from datetime import date
from typing import Optional

from bs4 import BeautifulSoup
from sqlalchemy.orm import Session

from project_watch.config.logging import get_logger
from project_watch.config.settings import get_settings
from project_watch.db.models import Company, CompanyDirector, Director
from project_watch.ingest.http_client import PoliteHTTPClient

logger = get_logger(__name__)


@dataclass
class McaCompanyProfile:
    """Parsed MCA21 company + director profile."""

    name: str
    cin: str
    incorporation_date: Optional[date]
    registered_address: str
    email: Optional[str] = None
    directors: list[tuple[str, str]] = field(default_factory=list)  # (din, name)


def _normalize_address(addr: str) -> str:
    return " ".join(addr.lower().replace(",", " ").replace(".", " ").split())


def parse_mca_html(html: str) -> Optional[McaCompanyProfile]:
    """Parse MCA21 company master HTML page into McaCompanyProfile."""
    soup = BeautifulSoup(html, "html.parser")
    name_el = soup.find(id="company-name") or soup.find(class_="company-name")
    cin_el = soup.find(id="company-cin") or soup.find(class_="company-cin")
    if not name_el or not cin_el:
        return None

    addr_el = soup.find(id="registered-address") or soup.find(class_="registered-address")
    inc_el = soup.find(id="incorporation-date") or soup.find(class_="incorporation-date")
    email_el = soup.find(id="company-email") or soup.find(class_="company-email")

    inc_date: Optional[date] = None
    if inc_el:
        try:
            inc_date = date.fromisoformat(inc_el.get_text(strip=True))
        except ValueError:
            inc_date = None

    directors: list[tuple[str, str]] = []
    dir_table = soup.find("table", id="directors-table") or soup.find("table", class_="directors-table")
    if dir_table:
        tbody = dir_table.find("tbody") or dir_table
        for tr in tbody.find_all("tr"):
            tds = [td.get_text(strip=True) for td in tr.find_all("td")]
            if len(tds) >= 2:
                directors.append((tds[0], tds[1]))

    return McaCompanyProfile(
        name=name_el.get_text(strip=True),
        cin=cin_el.get_text(strip=True),
        incorporation_date=inc_date,
        registered_address=addr_el.get_text(strip=True) if addr_el else "",
        email=email_el.get_text(strip=True) if email_el else None,
        directors=directors,
    )


def mock_mca_lookup(company_name: str) -> McaCompanyProfile:
    """Deterministic synthetic MCA21 lookup for offline/captcha-free execution."""
    digest = hashlib.sha1(company_name.lower().encode("utf-8")).hexdigest()
    cin_num = int(digest[:6], 16) % 900000 + 100000
    din_num = int(digest[6:12], 16) % 90000000 + 10000000
    return McaCompanyProfile(
        name=company_name,
        cin=f"U45201UP2017PTC{cin_num:06d}",
        incorporation_date=date(2017, 5, 14),
        registered_address=f"{cin_num % 99 + 1} Vidhan Sabha Marg, Lucknow, UP 226001",
        email=f"info+{digest[:6]}@example.in",
        directors=[(f"{din_num:08d}", f"Director {digest[:4].upper()}")],
    )


def enrich_company_from_mca(
    session: Session,
    company: Company,
    mock_mode: Optional[bool] = None,
    client: Optional[PoliteHTTPClient] = None,
) -> Optional[McaCompanyProfile]:
    """Look up MCA21 data for `company` and update DB records."""
    settings = get_settings()
    use_mock = settings.mock_lookups if mock_mode is None else mock_mode

    profile: Optional[McaCompanyProfile] = None
    if use_mock:
        profile = mock_mca_lookup(company.name)
    else:
        http = client or PoliteHTTPClient()
        url = f"https://www.mca.gov.in/mcafoportal/companyLLPMasterData.do?name={company.name}"
        html = http.fetch_text(url, suffix=".html")
        if html:
            profile = parse_mca_html(html)

    if profile is None:
        return None

    company.cin = profile.cin
    company.incorporation_date = profile.incorporation_date
    company.registered_address = profile.registered_address
    company.address_normalized = _normalize_address(profile.registered_address)
    if profile.email and not company.email:
        company.email = profile.email

    for din, d_name in profile.directors:
        if session.get(Director, din) is None:
            session.add(Director(din=din, name=d_name))
        existing_link = (
            session.query(CompanyDirector)
            .filter_by(company_id=company.company_id, din=din)
            .first()
        )
        if existing_link is None:
            session.add(
                CompanyDirector(
                    company_id=company.company_id,
                    din=din,
                    from_date=profile.incorporation_date,
                )
            )
    session.commit()
    return profile
