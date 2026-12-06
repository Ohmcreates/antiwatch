"""Application settings loaded from environment variables and .env file."""

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Central configuration for Project Watch."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # Application
    app_env: str = Field(default="development")
    log_level: str = Field(default="INFO")
    allow_dev_otp: bool = Field(default=True)
    smtp_host: str = Field(default="")
    smtp_port: int = Field(default=587)
    smtp_user: str = Field(default="")
    smtp_password: str = Field(default="")
    smtp_from: str = Field(default="noreply@projectwatch.gov.in")
    sms_webhook_url: str = Field(default="")
    sms_api_key: str = Field(default="")
    redis_url: str = Field(default="")
    rate_limit_fail_closed_auth: bool = Field(default=True)
    state: str = Field(default="UP")
    state_code: str = Field(default="UP")
    pilot_scheme: str = Field(default="PMGSY")
    pilot_start_year: int = Field(default=2020)
    pilot_end_year: int = Field(default=2024)

    # Database
    database_url: str = Field(
        default="postgresql+psycopg2://watch:watch_dev_password@localhost:5432/project_watch"
    )

    # Scraping etiquette
    scrape_delay_seconds: float = Field(default=2.0, ge=0.0)
    scrape_user_agent: str = Field(
        default="ProjectWatchAuditBot/0.1 (+https://example.org/project-watch)"
    )
    scrape_max_retries: int = Field(default=3, ge=1)
    data_dir: Path = Field(default=Path("data"))

    # Google Earth Engine
    gee_enabled: bool = Field(default=False)
    gee_project_id: str = Field(default="")
    gee_service_account: str = Field(default="")
    gee_private_key: str = Field(default="")
    gee_credentials_path: str = Field(default="")
    gee_collection: str = Field(default="COPERNICUS/S2_SR_HARMONIZED")
    gee_landsat_collection: str = Field(default="LANDSAT/LC09/C02/T1_L2")
    gee_max_cloud_pct: float = Field(default=20.0, ge=0.0, le=100.0)
    gee_max_resolution_m: float = Field(default=30.0, gt=0.0)
    ee_service_account: str = Field(default="")
    ee_key_path: str = Field(default="")
    mock_satellite: bool = Field(default=True)

    # MCA21 / GST
    mock_lookups: bool = Field(default=True)
    mca_api_key: str = Field(default="")
    gst_api_key: str = Field(default="")

    # API & Dashboard
    api_host: str = Field(default="0.0.0.0")
    api_port: int = Field(default=8000)
    dashboard_port: int = Field(default=8501)
    cors_origins: str = Field(
        default="http://localhost:5173,http://127.0.0.1:5173,https://frontend-xi-olive-78.vercel.app,https://projectwatch-app.vercel.app"
    )

    # Field Photos & Open Data Connectors (merged)
    upload_dir: Path = Field(default=Path("data/uploads"))
    match_radius_m: float = Field(default=200.0, ge=10.0)
    stac_url: str = Field(default="https://earth-search.aws.element84.com/v1")
    stac_collection: str = Field(default="sentinel-2-l2a")
    pmgsy_api_base: str = Field(default="https://api.data.gov.in/resource")
    pmgsy_resource_id: str = Field(default="")
    data_gov_api_key: str = Field(default="")

    @property
    def raw_data_dir(self) -> Path:
        return self.data_dir / "raw"

    @property
    def processed_data_dir(self) -> Path:
        return self.data_dir / "processed"

    @property
    def cache_data_dir(self) -> Path:
        return self.data_dir / "cache"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached Settings instance."""
    return Settings()
