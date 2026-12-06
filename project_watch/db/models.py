"""SQLAlchemy 2.x ORM models for Project Watch.

All contracts are keyed by `contract_id` (PK). `GeometryWKT` uses PostGIS
`Geometry(LINESTRING, 4326)` on PostgreSQL and `Text` (WKT) on SQLite for offline tests.
`JSONType` uses `JSONB` on PostgreSQL and `JSON` on SQLite.
"""

from datetime import date, datetime
from typing import Any, Optional

from geoalchemy2 import Geometry
from sqlalchemy import (
    JSON,
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship
from sqlalchemy.types import TypeDecorator


class GeometryWKT(TypeDecorator):
    """Cross-dialect geometry type: PostGIS Geometry on PostgreSQL, WKT Text on SQLite."""

    impl = Text
    cache_ok = True

    def __init__(self, geometry_type: str = "LINESTRING", srid: int = 4326) -> None:
        super().__init__()
        self.geometry_type = geometry_type
        self.srid = srid

    def load_dialect_impl(self, dialect: Any) -> Any:
        if dialect.name == "postgresql":
            return dialect.type_descriptor(Geometry(self.geometry_type, srid=self.srid))
        return dialect.type_descriptor(Text())


JSONType = JSON().with_variant(JSONB, "postgresql")


class Base(DeclarativeBase):
    """Declarative base for all ORM models."""


class Company(Base):
    """Public company master record (MCA21 / GST / e-procurement)."""

    __tablename__ = "companies"

    company_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    cin: Mapped[Optional[str]] = mapped_column(String(32), nullable=True, index=True)
    gstin: Mapped[Optional[str]] = mapped_column(String(32), nullable=True, index=True)
    incorporation_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    registered_address: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    address_normalized: Mapped[Optional[str]] = mapped_column(Text, nullable=True, index=True)
    phone: Mapped[Optional[str]] = mapped_column(String(32), nullable=True, index=True)
    email: Mapped[Optional[str]] = mapped_column(String(255), nullable=True, index=True)
    pan_masked: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)
    organization_id: Mapped[Optional[str]] = mapped_column(
        String(64), ForeignKey("organizations.org_id"), nullable=True, index=True
    )
    verification_status: Mapped[str] = mapped_column(String(24), default="pending", nullable=False)

    bids: Mapped[list["Bid"]] = relationship(back_populates="company")
    director_links: Mapped[list["CompanyDirector"]] = relationship(
        back_populates="company", cascade="all, delete-orphan"
    )
    bank_accounts: Mapped[list["BankAccount"]] = relationship(
        back_populates="company", cascade="all, delete-orphan"
    )


class Director(Base):
    """Company director from public MCA21 records."""

    __tablename__ = "directors"

    din: Mapped[str] = mapped_column(String(32), primary_key=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False, index=True)

    company_links: Mapped[list["CompanyDirector"]] = relationship(
        back_populates="director", cascade="all, delete-orphan"
    )


class CompanyDirector(Base):
    """Association between companies and directors."""

    __tablename__ = "company_directors"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    company_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("companies.company_id"), nullable=False, index=True
    )
    din: Mapped[str] = mapped_column(
        String(32), ForeignKey("directors.din"), nullable=False, index=True
    )
    from_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    to_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)

    company: Mapped["Company"] = relationship(back_populates="director_links")
    director: Mapped["Director"] = relationship(back_populates="company_links")


class BankAccount(Base):
    """Company bank account (synthetic_only — bank-account data is not publicly available)."""

    __tablename__ = "bank_accounts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    company_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("companies.company_id"), nullable=False, index=True
    )
    # synthetic_only
    account_hash: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    ifsc: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)

    company: Mapped["Company"] = relationship(back_populates="bank_accounts")


class Tender(Base):
    """Tender metadata from e-procurement portals."""

    __tablename__ = "tenders"

    tender_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    portal: Mapped[str] = mapped_column(String(64), default="eprocure", nullable=False)
    title: Mapped[str] = mapped_column(String(512), nullable=False)
    issuing_dept: Mapped[str] = mapped_column(String(255), nullable=False)
    published_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    bid_open_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    n_bidders: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    template_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    department_id: Mapped[Optional[str]] = mapped_column(
        String(64), ForeignKey("organizations.org_id"), nullable=True, index=True
    )
    tender_number: Mapped[Optional[str]] = mapped_column(String(64), unique=True, nullable=True, index=True)
    submission_deadline: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    status: Mapped[str] = mapped_column(String(32), default="open", nullable=False)
    allow_multiple_awards: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    contract: Mapped[Optional["Contract"]] = relationship(back_populates="tender", uselist=False)
    bids: Mapped[list["Bid"]] = relationship(
        back_populates="tender", cascade="all, delete-orphan"
    )


class Contract(Base):
    """Master PMGSY rural road contract keyed by `contract_id`."""

    __tablename__ = "contracts"

    contract_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    tender_id: Mapped[Optional[str]] = mapped_column(
        String(64), ForeignKey("tenders.tender_id"), nullable=True, index=True
    )
    scheme: Mapped[str] = mapped_column(String(32), default="PMGSY", nullable=False)
    state: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    district: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    package_no: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    road_name: Mapped[str] = mapped_column(String(255), nullable=False)
    road_length_km: Mapped[float] = mapped_column(Float, nullable=False)
    estimated_cost: Mapped[float] = mapped_column(Float, nullable=False)
    awarded_cost: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    contractor_company_id: Mapped[Optional[str]] = mapped_column(
        String(64), ForeignKey("companies.company_id"), nullable=True, index=True
    )
    tender_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    award_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    start_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    scheduled_completion: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    actual_completion: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    physical_progress_pct: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    financial_progress_pct: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="ongoing", nullable=False)

    tender: Mapped[Optional["Tender"]] = relationship(back_populates="contract")
    payments: Mapped[list["Payment"]] = relationship(
        back_populates="contract", cascade="all, delete-orphan"
    )
    road_geometry: Mapped[Optional["RoadGeometry"]] = relationship(
        back_populates="contract", uselist=False, cascade="all, delete-orphan"
    )
    satellite_results: Mapped[list["SatelliteResult"]] = relationship(
        back_populates="contract", cascade="all, delete-orphan"
    )
    flags: Mapped[list["FlagRecord"]] = relationship(
        back_populates="contract", cascade="all, delete-orphan"
    )
    risk_scores: Mapped[list["RiskScore"]] = relationship(
        back_populates="contract", cascade="all, delete-orphan"
    )
    ground_truth: Mapped[Optional["GroundTruth"]] = relationship(
        back_populates="contract", uselist=False, cascade="all, delete-orphan"
    )


class Bid(Base):
    """Individual bid submitted for a tender."""

    __tablename__ = "bids"

    bid_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    tender_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("tenders.tender_id"), nullable=False, index=True
    )
    company_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("companies.company_id"), nullable=False, index=True
    )
    bid_amount: Mapped[float] = mapped_column(Float, nullable=False)
    rank: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    is_winner: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    document_path: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)
    application_id: Mapped[Optional[str]] = mapped_column(String(64), unique=True, nullable=True, index=True)
    submission_hash: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    submission_status: Mapped[str] = mapped_column(String(32), default="submitted", nullable=False)
    submitted_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    encrypted_financial_bid: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    tender: Mapped["Tender"] = relationship(back_populates="bids")
    company: Mapped["Company"] = relationship(back_populates="bids")


class Payment(Base):
    """Disbursement / running-account bill payment linked by `contract_id`."""

    __tablename__ = "payments"

    payment_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    contract_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("contracts.contract_id"), nullable=False, index=True
    )
    paid_at: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    amount: Mapped[float] = mapped_column(Float, nullable=False)
    cumulative_pct: Mapped[float] = mapped_column(Float, nullable=False)
    milestone: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    bill_ref: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)

    contract: Mapped["Contract"] = relationship(back_populates="payments")


class RoadGeometry(Base):
    """Road alignment geometry linked by `contract_id`."""

    __tablename__ = "road_geometry"

    contract_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("contracts.contract_id"), primary_key=True
    )
    geom: Mapped[str] = mapped_column(GeometryWKT("LINESTRING", srid=4326), nullable=False)
    source: Mapped[str] = mapped_column(String(64), default="ommas", nullable=False)
    confidence: Mapped[str] = mapped_column(String(16), default="medium", nullable=False)

    contract: Mapped["Contract"] = relationship(back_populates="road_geometry")


class SatelliteResult(Base):
    """Sentinel-2 / Sentinel-1 before-after satellite verification per `contract_id`."""

    __tablename__ = "satellite_results"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    contract_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("contracts.contract_id"), nullable=False, index=True
    )
    window_before: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    window_after: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    ndvi_change: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    brightness_change: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    control_ndvi_change: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    result: Mapped[str] = mapped_column(String(32), nullable=False)
    cloud_pct: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    image_dates: Mapped[Optional[dict[str, Any]]] = mapped_column(JSONType, nullable=True)

    contract: Mapped["Contract"] = relationship(back_populates="satellite_results")


class FlagRecord(Base):
    """Persisted detection flag linked by `contract_id`."""

    __tablename__ = "flags"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    contract_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("contracts.contract_id"), nullable=False, index=True
    )
    module: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    flag_type: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    severity: Mapped[int] = mapped_column(Integer, nullable=False)
    score_contribution: Mapped[float] = mapped_column(Float, nullable=False)
    evidence: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False)
    explanation: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    contract: Mapped["Contract"] = relationship(back_populates="flags")


class RiskScore(Base):
    """Aggregated 0-100 risk score per contract and scoring version."""

    __tablename__ = "risk_scores"

    contract_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("contracts.contract_id"), primary_key=True
    )
    version: Mapped[str] = mapped_column(String(32), default="rules-v1", primary_key=True)
    score: Mapped[float] = mapped_column(Float, nullable=False)
    computed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    top_flags: Mapped[list[dict[str, Any]]] = mapped_column(JSONType, nullable=False)

    contract: Mapped["Contract"] = relationship(back_populates="risk_scores")


class DataAccessLog(Base):
    """Audit trail recording every dashboard view of a company or director record."""

    __tablename__ = "data_access_log"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user: Mapped[str] = mapped_column(String(128), default="dashboard_auditor", nullable=False)
    entity_type: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    entity_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    viewed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class GroundTruth(Base):
    """Ground-truth audit findings (e.g. CAG reports) linked by `contract_id`."""

    __tablename__ = "ground_truth"

    contract_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("contracts.contract_id"), primary_key=True
    )
    source: Mapped[str] = mapped_column(String(64), nullable=False)
    finding: Mapped[str] = mapped_column(Text, nullable=False)
    url: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)

    contract: Mapped["Contract"] = relationship(back_populates="ground_truth")


class GraphNode(Base):
    """Persisted bidder-network node (abstracted so Neo4j can replace it later)."""

    __tablename__ = "graph_nodes"

    node_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    node_type: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    label: Mapped[str] = mapped_column(String(255), nullable=False)
    properties: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict, nullable=False)


class GraphEdge(Base):
    """Persisted bidder-network edge (abstracted so Neo4j can replace it later)."""

    __tablename__ = "graph_edges"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    source_id: Mapped[str] = mapped_column(
        String(128), ForeignKey("graph_nodes.node_id"), nullable=False, index=True
    )
    target_id: Mapped[str] = mapped_column(
        String(128), ForeignKey("graph_nodes.node_id"), nullable=False, index=True
    )
    edge_type: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    properties: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict, nullable=False)


class ContractReview(Base):
    """Auditor review status and notes per `contract_id`."""

    __tablename__ = "contract_reviews"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    contract_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("contracts.contract_id"), nullable=False, index=True
    )
    status: Mapped[str] = mapped_column(String(32), default="open", nullable=False)
    note: Mapped[str] = mapped_column(Text, default="", nullable=False)
    reviewer: Mapped[str] = mapped_column(String(128), default="auditor", nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class Observation(Base):
    """Geotagged field-photo ground-truth observation linked to `contract_id`."""

    __tablename__ = "observations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    contract_id: Mapped[Optional[str]] = mapped_column(
        String(64), ForeignKey("contracts.contract_id"), nullable=True, index=True
    )
    lat: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    lon: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    accuracy_m: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    distance_m: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    matched: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    image_path: Mapped[str] = mapped_column(String(512), nullable=False)
    source: Mapped[str] = mapped_column(String(32), default="web", nullable=False)
    note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    captured_at: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class RuleConfig(Base):
    """Configurable rule weights, severity, and auto-actions."""

    __tablename__ = "rule_configs"

    rule_key: Mapped[str] = mapped_column(String(64), primary_key=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    severity: Mapped[str] = mapped_column(String(16), default="medium", nullable=False)
    weight: Mapped[float] = mapped_column(Float, default=10.0, nullable=False)
    action: Mapped[str] = mapped_column(String(32), default="send_to_review", nullable=False)
