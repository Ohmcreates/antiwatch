"""End-to-end Phase 2 ingestion pipeline entrypoint (`make ingest`)."""

from project_watch.config.logging import configure_logging, get_logger
from project_watch.config.settings import get_settings
from project_watch.db.models import Company
from project_watch.db.session import get_session_factory, init_db
from project_watch.ingest.eprocure import scrape_eprocure
from project_watch.ingest.geocode import geocode_missing_contracts
from project_watch.ingest.gst import enrich_company_from_gst
from project_watch.ingest.link import link_tenders_to_contracts
from project_watch.ingest.mca import enrich_company_from_mca
from project_watch.ingest.ommas import scrape_ommas

logger = get_logger(__name__)


def run_ingestion_pipeline() -> dict[str, int]:
    """Run OMMAS, eProcure, MCA/GST enrichment, geocoding, and linking for configured STATE."""
    settings = get_settings()
    init_db()
    SessionLocal = get_session_factory()

    with SessionLocal() as session:
        c_count, p_count = scrape_ommas(session, state=settings.state)
        t_count, b_count, comp_count = scrape_eprocure(session)

        for company in session.query(Company).all():
            if not company.cin:
                enrich_company_from_mca(session, company)
            if not company.gstin:
                enrich_company_from_gst(session, company)

        geo_count = geocode_missing_contracts(session)
        link_summary = link_tenders_to_contracts(session)

    summary = {
        "ommas_contracts": c_count,
        "ommas_payments": p_count,
        "eprocure_tenders": t_count,
        "eprocure_bids": b_count,
        "companies_created": comp_count,
        "geometries_created": geo_count,
        **link_summary,
    }
    logger.info("Ingestion pipeline finished: %s", summary)
    return summary


if __name__ == "__main__":
    configure_logging()
    run_ingestion_pipeline()
