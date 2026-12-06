"""SQLAlchemy engine and session management."""

from collections.abc import Generator
from functools import lru_cache

from sqlalchemy import Engine, create_engine, inspect, text
from sqlalchemy.orm import Session, sessionmaker

from project_watch.config.settings import get_settings
from project_watch.db.models import Base


@lru_cache(maxsize=1)
def get_engine() -> Engine:
    """Create and cache the SQLAlchemy engine from current settings."""
    settings = get_settings()
    return create_engine(
        settings.database_url,
        pool_pre_ping=True,
        future=True,
    )


@lru_cache(maxsize=1)
def get_session_factory() -> sessionmaker[Session]:
    """Return cached sessionmaker bound to the configured engine."""
    return sessionmaker(
        bind=get_engine(),
        autoflush=False,
        autocommit=False,
        expire_on_commit=False,
    )


def _apply_backward_compatible_migrations(engine: Engine) -> None:
    """Safely add new columns to existing tables without dropping or overwriting data."""
    inspector = inspect(engine)
    table_cols: dict[str, list[tuple[str, str]]] = {
        "companies": [
            ("organization_id", "VARCHAR(64)"),
            ("verification_status", "VARCHAR(24) DEFAULT 'pending'"),
        ],
        "tenders": [
            ("department_id", "VARCHAR(64)"),
            ("tender_number", "VARCHAR(64)"),
            ("submission_deadline", "TIMESTAMP"),
            ("status", "VARCHAR(32) DEFAULT 'open'"),
            ("allow_multiple_awards", "BOOLEAN DEFAULT 0"),
        ],
        "bids": [
            ("application_id", "VARCHAR(64)"),
            ("submission_hash", "VARCHAR(64)"),
            ("submission_status", "VARCHAR(32) DEFAULT 'submitted'"),
            ("submitted_at", "TIMESTAMP"),
            ("encrypted_financial_bid", "TEXT"),
        ],
        "egov_tender_configs": [
            ("department_id", "VARCHAR(64)"),
            ("tender_number", "VARCHAR(64)"),
            ("allow_multiple_awards", "BOOLEAN DEFAULT 0"),
        ],
        "tender_applications": [
            ("encrypted_financial_bid", "TEXT"),
        ],
        "satellite_scenes": [
            ("dataset_id", "VARCHAR(128)"),
            ("bounds_json", "JSON"),
            ("processing_method", "VARCHAR(64)"),
            ("retrieval_status", "VARCHAR(32) DEFAULT 'retrieved'"),
            ("algorithm_version", "VARCHAR(32) DEFAULT 'gee-ndvi-v1'"),
            ("confidence", "VARCHAR(24)"),
            ("limitations", "TEXT"),
        ],
    }
    existing_tables = set(inspector.get_table_names())
    with engine.begin() as conn:
        for table, cols in table_cols.items():
            if table not in existing_tables:
                continue
            existing = {c["name"] for c in inspector.get_columns(table)}
            for col_name, col_type in cols:
                if col_name not in existing:
                    conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {col_name} {col_type}"))


def init_db() -> None:
    """Create all tables on the configured engine and apply safe column migrations."""
    engine = get_engine()
    Base.metadata.create_all(bind=engine)
    _apply_backward_compatible_migrations(engine)


def get_db() -> Generator[Session, None, None]:
    """FastAPI/application dependency yielding a database session."""
    factory = get_session_factory()
    db = factory()
    try:
        yield db
    finally:
        db.close()
