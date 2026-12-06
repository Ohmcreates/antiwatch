"""State e-Procurement & eprocure.gov.in scraper and bid-opening summary parser."""

import hashlib
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Optional

from bs4 import BeautifulSoup
from sqlalchemy.orm import Session

from project_watch.config.logging import get_logger
from project_watch.config.settings import get_settings
from project_watch.db.models import Bid, Company, Tender
from project_watch.ingest.http_client import PoliteHTTPClient

logger = get_logger(__name__)


@dataclass
class EprocureBidRow:
    """Parsed bidder row from an e-procurement bid-opening summary."""

    bidder_name: str
    bid_amount: float
    rank: int
    is_winner: bool
    pdf_url: Optional[str] = None


@dataclass
class EprocureTenderRecord:
    """Parsed tender metadata + bids from e-procurement."""

    tender_id: str
    portal: str
    title: str
    issuing_dept: str
    package_no: Optional[str] = None
    published_at: Optional[datetime] = None
    bid_open_at: Optional[datetime] = None
    template_id: Optional[str] = None
    bids: list[EprocureBidRow] = field(default_factory=list)


def has_captcha(html: str) -> bool:
    """Detect common e-procurement CAPTCHA prompts in HTML."""
    lowered = html.lower()
    return any(tok in lowered for tok in ("captcha", "enter verification code", "security code"))


def pause_for_captcha(
    prompt_fn: Callable[[str], str] = input,
) -> str:
    """Pause and ask the console operator to solve a CAPTCHA or supply session cookie."""
    logger.warning("CAPTCHA detected on e-procurement portal; waiting for operator input.")
    return prompt_fn(
        "CAPTCHA detected on e-procurement portal. Solve it in browser and press Enter "
        "(or paste session cookie): "
    )


def parse_eprocure_html(html: str, portal: str = "eprocure.gov.in") -> list[EprocureTenderRecord]:
    """Parse tender metadata and bid-opening summary table from e-procurement HTML."""
    soup = BeautifulSoup(html, "html.parser")
    tenders: list[EprocureTenderRecord] = []

    blocks = soup.find_all("div", class_="tender-summary")
    if not blocks:
        # Fallback: single tender page
        title_el = soup.find("h1") or soup.find("h2")
        tid_el = soup.find(attrs={"data-tender-id": True})
        if tid_el and title_el:
            blocks = [soup]

    for block in blocks:
        tid_attr = block.get("data-tender-id") if hasattr(block, "get") else None
        tid_el = block.find(class_="tender-id") or block.find(attrs={"data-tender-id": True})
        tender_id = tid_attr or (tid_el.get("data-tender-id") or tid_el.get_text(strip=True) if tid_el else None)
        if not tender_id:
            continue

        title_el = block.find(class_="tender-title") or block.find("h2") or block.find("h1")
        dept_el = block.find(class_="issuing-dept")
        pkg_el = block.find(class_="package-no")
        title = title_el.get_text(strip=True) if title_el else tender_id
        issuing_dept = dept_el.get_text(strip=True) if dept_el else "State Rural Roads Dept"
        package_no = pkg_el.get_text(strip=True) if pkg_el else None

        bid_rows: list[EprocureBidRow] = []
        table = block.find("table", class_="bid-opening-table") or block.find("table")
        if table:
            tbody = table.find("tbody") or table
            for idx, tr in enumerate(tbody.find_all("tr"), start=1):
                tds = [td.get_text(strip=True) for td in tr.find_all("td")]
                if len(tds) < 2:
                    continue
                try:
                    bidder_name = tds[0]
                    amount = float(tds[1].replace(",", ""))
                    rank = int(tds[2]) if len(tds) > 2 and tds[2].isdigit() else idx
                    is_winner = (
                        tds[3].lower() in ("l1", "winner", "yes", "true")
                        if len(tds) > 3
                        else rank == 1
                    )
                    link = tr.find("a", href=True)
                    pdf_url = link["href"] if link else None
                    bid_rows.append(
                        EprocureBidRow(
                            bidder_name=bidder_name,
                            bid_amount=amount,
                            rank=rank,
                            is_winner=is_winner,
                            pdf_url=pdf_url,
                        )
                    )
                except ValueError as exc:
                    logger.warning("Skipping malformed bid row %s: %s", tds, exc)

        tenders.append(
            EprocureTenderRecord(
                tender_id=tender_id,
                portal=portal,
                title=title,
                issuing_dept=issuing_dept,
                package_no=package_no,
                published_at=datetime.now(timezone.utc),
                bid_open_at=datetime.now(timezone.utc),
                bids=bid_rows,
            )
        )
    return tenders


def download_bid_pdf(
    pdf_url: str,
    bid_id: str,
    client: Optional[PoliteHTTPClient] = None,
    pdf_dir: Optional[Path] = None,
) -> Optional[str]:
    """Download a tender/bid PDF to data/raw/pdf/{bid_id}.pdf using the polite HTTP client."""
    settings = get_settings()
    target_dir = pdf_dir or (settings.raw_data_dir / "pdf")
    target_dir.mkdir(parents=True, exist_ok=True)
    out_path = target_dir / f"{bid_id}.pdf"
    if out_path.exists():
        return str(out_path)

    http = client or PoliteHTTPClient()
    data = http.fetch_bytes(pdf_url, suffix=".pdf")
    if data is None:
        return None
    out_path.write_bytes(data)
    return str(out_path)


def ingest_eprocure_records(
    session: Session,
    records: list[EprocureTenderRecord],
    client: Optional[PoliteHTTPClient] = None,
    pdf_dir: Optional[Path] = None,
) -> tuple[int, int, int]:
    """Persist parsed tenders, companies, and bids into the database.

    Returns (tenders_upserted, bids_upserted, companies_created).
    """
    tenders_count = 0
    bids_count = 0
    companies_count = 0

    for rec in records:
        tender = session.get(Tender, rec.tender_id)
        if tender is None:
            tender = Tender(
                tender_id=rec.tender_id,
                portal=rec.portal,
                title=rec.title,
                issuing_dept=rec.issuing_dept,
                published_at=rec.published_at,
                bid_open_at=rec.bid_open_at,
                n_bidders=len(rec.bids),
                template_id=rec.template_id,
            )
            session.add(tender)
            tenders_count += 1

        for row in rec.bids:
            comp_id = f"COMP-{hashlib.sha1(row.bidder_name.lower().encode()).hexdigest()[:10].upper()}"
            company = session.get(Company, comp_id)
            if company is None:
                company = Company(company_id=comp_id, name=row.bidder_name)
                session.add(company)
                companies_count += 1

            bid_id = f"BID-{rec.tender_id}-{row.rank}"
            if session.get(Bid, bid_id) is None:
                doc_path = None
                if row.pdf_url:
                    doc_path = download_bid_pdf(row.pdf_url, bid_id, client=client, pdf_dir=pdf_dir)
                session.add(
                    Bid(
                        bid_id=bid_id,
                        tender_id=rec.tender_id,
                        company_id=comp_id,
                        bid_amount=row.bid_amount,
                        rank=row.rank,
                        is_winner=row.is_winner,
                        document_path=doc_path,
                    )
                )
                bids_count += 1

    session.commit()
    return tenders_count, bids_count, companies_count


def scrape_eprocure(
    session: Session,
    search_url: str = "https://eprocure.gov.in/eprocure/app?page=PMGSY",
    client: Optional[PoliteHTTPClient] = None,
    prompt_fn: Callable[[str], str] = input,
) -> tuple[int, int, int]:
    """Fetch e-procurement search page, pause if CAPTCHA appears, parse, and store."""
    http = client or PoliteHTTPClient()
    html = http.fetch_text(search_url, suffix=".html")
    if html is None:
        return 0, 0, 0
    if has_captcha(html):
        pause_for_captcha(prompt_fn=prompt_fn)
        html = http.fetch_text(search_url, suffix=".html", force_refresh=True)
        if html is None or has_captcha(html):
            logger.warning("CAPTCHA unresolved for %s; skipping.", search_url)
            return 0, 0, 0
    records = parse_eprocure_html(html)
    return ingest_eprocure_records(session, records, client=http)
