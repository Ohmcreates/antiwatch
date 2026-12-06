"""Pytest fixtures for Project Watch using in-memory SQLite + synthetic data."""

from collections.abc import Generator
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from project_watch.db.models import Base
from project_watch.synthetic.generate import seed_database


@pytest.fixture(scope="function")
def synth_output_dir(tmp_path: Path) -> Path:
    """Temporary output directory for synthetic artifacts during tests."""
    return tmp_path / "processed"


@pytest.fixture(scope="function")
def db_session(synth_output_dir: Path) -> Generator[Session, None, None]:
    """Provide a clean in-memory SQLite session seeded with 300 synthetic PMGSY contracts."""
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
        future=True,
    )
    Base.metadata.create_all(bind=engine)
    TestingSessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    session = TestingSessionLocal()
    try:
        seed_database(session, output_dir=synth_output_dir, seed=42)
        yield session
    finally:
        session.close()
        Base.metadata.drop_all(bind=engine)
        engine.dispose()
