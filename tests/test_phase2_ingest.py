"""Phase 2 tests: HTML fixture parsers, PDF+OCR extraction, geocoding, linking, and caching."""

from pathlib import Path
from unittest.mock import patch

import fitz
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from project_watch.db.models import Base, Company, Contract, Payment, Tender
from project_watch.ingest.eprocure import (
    has_captcha,
    ingest_eprocure_records,
    parse_eprocure_html,
    pause_for_captcha,
)
from project_watch.ingest.geocode import build_road_geometry
from project_watch.ingest.gst import enrich_company_from_gst, parse_gst_html
from project_watch.ingest.http_client import PoliteHTTPClient
from project_watch.ingest.link import link_tenders_to_contracts
from project_watch.ingest.mca import enrich_company_from_mca, parse_mca_html
from project_watch.ingest.ommas import ingest_ommas_records, parse_ommas_html
from project_watch.ingest.pdf_extract import extract_pdf_text

FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"


@pytest.fixture()
def empty_session() -> Session:
    engine = create_engine("sqlite:///:memory:", future=True)
    Base.metadata.create_all(bind=engine)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()
        Base.metadata.drop_all(bind=engine)
        engine.dispose()


def test_ommas_parser_valid_and_broken_layout(empty_session: Session, tmp_path: Path) -> None:
    """OMMAS parser ingests valid table rows and saves raw HTML when layout breaks."""
    valid_html = (FIXTURES_DIR / "ommas_report.html").read_text(encoding="utf-8")
    records = parse_ommas_html(valid_html, raw_save_dir=tmp_path)
    assert len(records) == 2
    c_count, p_count = ingest_ommas_records(empty_session, records, state="UP")
    assert c_count == 2
    assert p_count == 2
    assert empty_session.query(Contract).count() == 2
    assert empty_session.query(Payment).count() == 2

    broken_html = (FIXTURES_DIR / "ommas_broken.html").read_text(encoding="utf-8")
    broken_records = parse_ommas_html(
        broken_html, raw_save_dir=tmp_path, source_name="broken_test.html"
    )
    assert broken_records == []
    assert (tmp_path / "broken_test.html").exists()


def test_eprocure_parser_and_captcha_handling(empty_session: Session) -> None:
    """eProcure parser extracts tenders/bids and detects CAPTCHA prompts."""
    html = (FIXTURES_DIR / "eprocure_summary.html").read_text(encoding="utf-8")
    tenders = parse_eprocure_html(html)
    assert len(tenders) == 2
    assert len(tenders[0].bids) == 2

    t_count, b_count, comp_count = ingest_eprocure_records(empty_session, tenders)
    assert t_count == 2
    assert b_count == 3
    assert comp_count == 3

    assert has_captcha("<div>Please enter verification code (CAPTCHA)</div>") is True
    assert has_captcha(html) is False
    resp = pause_for_captcha(prompt_fn=lambda _: "solved-cookie")
    assert resp == "solved-cookie"


def test_mca_and_gst_parsers_and_mock_mode(empty_session: Session) -> None:
    """MCA and GST parsers extract fields from HTML and support MOCK_LOOKUPS=true."""
    mca_html = (FIXTURES_DIR / "mca_company.html").read_text(encoding="utf-8")
    mca_profile = parse_mca_html(mca_html)
    assert mca_profile is not None
    assert mca_profile.cin == "U45201UP2015PTC071001"
    assert mca_profile.directors == [("07123401", "Rajesh Kumar Verma")]

    gst_html = (FIXTURES_DIR / "gst_search.html").read_text(encoding="utf-8")
    gst_profile = parse_gst_html(gst_html)
    assert gst_profile is not None
    assert gst_profile.gstin == "09AABCG1234A1Z5"

    comp = Company(company_id="COMP-TEST-1", name="Test Infra Pvt Ltd")
    empty_session.add(comp)
    empty_session.commit()

    enrich_company_from_mca(empty_session, comp, mock_mode=True)
    enrich_company_from_gst(empty_session, comp, mock_mode=True)
    assert comp.cin is not None and comp.cin.startswith("U45201UP")
    assert comp.gstin is not None and comp.gstin.startswith("09")


def test_pdf_extract_with_ocr_fallback(tmp_path: Path) -> None:
    """PDF extractor uses PyMuPDF for text pages and falls back to pytesseract on <50-char pages."""
    pdf_path = tmp_path / "sample_bid.pdf"
    doc = fitz.open()
    p1 = doc.new_page()
    p1.insert_text((72, 72), "Page one has plenty of text exceeding fifty characters for direct extraction.")
    doc.new_page()  # Page 2 is blank (< 50 chars) -> triggers OCR fallback
    doc.save(str(pdf_path))
    doc.close()

    out_dir = tmp_path / "text"
    with patch("project_watch.ingest.pdf_extract.pytesseract.image_to_string", return_value="Scanned OCR content"):
        out_path, _meta = extract_pdf_text(pdf_path, bid_id="BID-TEST-1", output_dir=out_dir)

    content = out_path.read_text(encoding="utf-8")
    assert "--- PAGE 1 ---" in content
    assert "plenty of text" in content
    assert "--- PAGE 2 ---" in content
    assert "Scanned OCR content" in content


def test_geocode_with_mocked_nominatim_and_fallback(empty_session: Session) -> None:
    """Geocoder produces high confidence with Nominatim hits and low confidence on fallback."""
    contract = Contract(
        contract_id="PMGSY-UP-GEO-1",
        scheme="PMGSY",
        state="UP",
        district="Lucknow",
        package_no="UP-LKO-GEO-1",
        road_name="Test Road",
        road_length_km=3.0,
        estimated_cost=15000000.0,
    )
    empty_session.add(contract)
    empty_session.commit()

    class MockClient:
        def fetch_text(self, url: str, suffix: str = ".json") -> str:
            if "Malihabad" in url:
                return '[{"lat": "26.9200", "lon": "80.7100"}]'
            return '[{"lat": "26.9500", "lon": "80.7500"}]'

    wkt, src, conf = build_road_geometry(
        contract, start_habitation="Malihabad", end_habitation="Rahimabad", client=MockClient()  # type: ignore[arg-type]
    )
    assert conf == "high"
    assert src == "nominatim"
    assert wkt.startswith("LINESTRING(")

    wkt_fb, src_fb, conf_fb = build_road_geometry(contract, offline_fallback=True)
    assert conf_fb == "low"
    assert src_fb == "district_centroid_fallback"


def test_link_tenders_to_contracts_and_unmatched_csv(
    empty_session: Session, tmp_path: Path
) -> None:
    """Linker matches by package_no and fuzzy road_name+district, logging unmatched to CSV."""
    ommas_html = (FIXTURES_DIR / "ommas_report.html").read_text(encoding="utf-8")
    ingest_ommas_records(empty_session, parse_ommas_html(ommas_html), state="UP")

    eproc_html = (FIXTURES_DIR / "eprocure_summary.html").read_text(encoding="utf-8")
    ingest_eprocure_records(empty_session, parse_eprocure_html(eproc_html))

    # Add one extra unmatched tender
    empty_session.add(
        Tender(
            tender_id="EPROC-UNMATCHED",
            portal="eprocure",
            title="Completely Unrelated Bridge Work",
            issuing_dept="PWD",
            n_bidders=0,
        )
    )
    empty_session.commit()

    csv_path = tmp_path / "unmatched.csv"
    summary = link_tenders_to_contracts(empty_session, unmatched_csv_path=csv_path)
    assert summary["linked_by_package"] == 1
    assert summary["linked_by_fuzzy"] == 1
    assert summary["unmatched_tenders"] == 1
    assert summary["unmatched_contracts"] == 0
    assert csv_path.exists()
    assert "EPROC-UNMATCHED" in csv_path.read_text(encoding="utf-8")


def test_http_client_disk_cache(tmp_path: Path) -> None:
    """PoliteHTTPClient caches responses to disk so each URL is fetched at most once."""
    client = PoliteHTTPClient(cache_dir=tmp_path, delay_seconds=0.0, obey_robots=False)
    url = "https://example.org/ommas/test"
    cache_file = client._cache_path(url, suffix=".html")
    cache_file.write_text("<html>cached</html>", encoding="utf-8")
    assert client.fetch_text(url, suffix=".html") == "<html>cached</html>"
