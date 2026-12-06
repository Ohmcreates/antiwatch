"""OMMAS (omms.nic.in) physical and financial progress scraper and parser."""

import hashlib
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Optional

from bs4 import BeautifulSoup
from sqlalchemy.orm import Session

from project_watch.config.logging import get_logger
from project_watch.config.settings import get_settings
from project_watch.db.models import Contract, Payment
from project_watch.ingest.http_client import PoliteHTTPClient

logger = get_logger(__name__)

OMMAS_REPORT_URL_TEMPLATE = (
    "https://omms.nic.in/Home/PMGSY/PhysicalFinancialProgress?state={state}"
)


@dataclass
class OmmasRoadRecord:
    """Parsed OMMAS road contract + cumulative payment snapshot."""

    package_no: str
    district: str
    road_name: str
    road_length_km: float
    estimated_cost: float
    awarded_cost: Optional[float]
    physical_progress_pct: float
    financial_progress_pct: float
    status: str
    start_habitation: Optional[str] = None
    end_habitation: Optional[str] = None
    report_date: Optional[date] = None


def parse_ommas_html(
    html: str,
    raw_save_dir: Optional[Path] = None,
    source_name: str = "ommas_page.html",
) -> list[OmmasRoadRecord]:
    """Parse OMMAS physical & financial progress HTML table into OmmasRoadRecord list.

    If the portal layout cannot be parsed, saves the raw HTML to `raw_save_dir`,
    logs a warning, and returns an empty list without raising.
    """
    soup = BeautifulSoup(html, "html.parser")
    table = soup.find("table", id="ommas-progress-table") or soup.find("table", class_="ommas-report")
    if table is None:
        # Fallback: look for any table with expected header keywords
        for candidate in soup.find_all("table"):
            headers_text = " ".join(th.get_text(strip=True).lower() for th in candidate.find_all("th"))
            if "package" in headers_text and "physical" in headers_text:
                table = candidate
                break

    if table is None:
        save_dir = raw_save_dir or (get_settings().raw_data_dir / "ommas")
        save_dir.mkdir(parents=True, exist_ok=True)
        out_path = save_dir / source_name
        out_path.write_text(html, encoding="utf-8")
        logger.warning("OMMAS layout could not be parsed; saved raw HTML to %s", out_path)
        return []

    records: list[OmmasRoadRecord] = []
    tbody = table.find("tbody") or table
    for row in tbody.find_all("tr"):
        cells = [td.get_text(strip=True) for td in row.find_all("td")]
        if len(cells) < 8:
            continue
        try:
            records.append(
                OmmasRoadRecord(
                    package_no=cells[0],
                    district=cells[1],
                    road_name=cells[2],
                    road_length_km=float(cells[3]),
                    estimated_cost=float(cells[4]),
                    awarded_cost=float(cells[5]) if cells[5] else None,
                    physical_progress_pct=float(cells[6].rstrip("%")),
                    financial_progress_pct=float(cells[7].rstrip("%")),
                    status=cells[8] if len(cells) > 8 else "ongoing",
                    start_habitation=cells[9] if len(cells) > 9 else None,
                    end_habitation=cells[10] if len(cells) > 10 else None,
                    report_date=date.today(),
                )
            )
        except (ValueError, IndexError) as exc:
            logger.warning("Skipping malformed OMMAS row %s: %s", cells, exc)
    return records


def ingest_ommas_records(
    session: Session,
    records: list[OmmasRoadRecord],
    state: Optional[str] = None,
) -> tuple[int, int]:
    """Upsert parsed OMMAS road records into `contracts` and `payments`.

    Cumulative financial progress becomes a payment row when > 0.
    Returns (contracts_upserted, payments_created).
    """
    resolved_state = state or get_settings().state
    contracts_count = 0
    payments_count = 0

    for rec in records:
        contract_id = f"PMGSY-{resolved_state}-{rec.package_no}"
        existing = session.get(Contract, contract_id)
        if existing is None:
            contract = Contract(
                contract_id=contract_id,
                scheme="PMGSY",
                state=resolved_state,
                district=rec.district,
                package_no=rec.package_no,
                road_name=rec.road_name,
                road_length_km=rec.road_length_km,
                estimated_cost=rec.estimated_cost,
                awarded_cost=rec.awarded_cost,
                physical_progress_pct=rec.physical_progress_pct,
                financial_progress_pct=rec.financial_progress_pct,
                status=rec.status,
            )
            session.add(contract)
            contracts_count += 1
        else:
            existing.physical_progress_pct = rec.physical_progress_pct
            existing.financial_progress_pct = rec.financial_progress_pct
            existing.status = rec.status
            contracts_count += 1

        if rec.financial_progress_pct > 0:
            base_cost = rec.awarded_cost or rec.estimated_cost
            cum_amount = round(base_cost * (rec.financial_progress_pct / 100.0), 2)
            pay_date = rec.report_date or date.today()
            pid_hash = hashlib.sha1(
                f"{contract_id}:{rec.financial_progress_pct}:{pay_date}".encode()
            ).hexdigest()[:10]
            payment_id = f"PAY-OMMAS-{pid_hash}"
            if session.get(Payment, payment_id) is None:
                session.add(
                    Payment(
                        payment_id=payment_id,
                        contract_id=contract_id,
                        paid_at=pay_date,
                        amount=cum_amount,
                        cumulative_pct=rec.financial_progress_pct,
                        milestone="OMMAS cumulative snapshot",
                        bill_ref=f"OMMAS-{pay_date.isoformat()}",
                    )
                )
                payments_count += 1

    session.commit()
    return contracts_count, payments_count


def scrape_ommas(
    session: Session,
    state: Optional[str] = None,
    client: Optional[PoliteHTTPClient] = None,
) -> tuple[int, int]:
    """Fetch OMMAS report for `state`, parse, and store into DB."""
    settings = get_settings()
    resolved_state = state or settings.state
    http = client or PoliteHTTPClient()
    url = OMMAS_REPORT_URL_TEMPLATE.format(state=resolved_state)
    html = http.fetch_text(url, suffix=".html")
    if html is None:
        logger.warning("Failed to fetch OMMAS report for state=%s", resolved_state)
        return 0, 0
    raw_name = f"ommas_{resolved_state}_{datetime.utcnow().strftime('%Y%m%d')}.html"
    records = parse_ommas_html(html, source_name=raw_name)
    return ingest_ommas_records(session, records, state=resolved_state)
