"""E-Governance lifecycle, RBAC, DMS, inspection, invoice, and investigation ORM models."""

from datetime import date, datetime
from typing import Any, Optional

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from project_watch.db.models import Base, JSONType


class Organization(Base):
    """Government department or contractor legal entity."""

    __tablename__ = "organizations"

    org_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    org_type: Mapped[str] = mapped_column(String(32), nullable=False)  # dept | contractor | audit
    dept_type: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)  # PWD | NHAI | RDD | Municipal
    registration_no: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    pan_masked: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)
    gstin: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    address: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    official_email: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    official_phone: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    contractor_class: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    annual_turnover: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    approval_status: Mapped[str] = mapped_column(String(24), default="pending", nullable=False)  # pending | approved | rejected
    approved_by: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class User(Base):
    """Platform user with server-enforced role and lockout protection."""

    __tablename__ = "users"

    user_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False, index=True)
    full_name: Mapped[str] = mapped_column(String(255), nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(
        String(32), nullable=False
    )  # dept_officer | contractor | auditor | site_engineer | admin
    org_id: Mapped[Optional[str]] = mapped_column(String(64), ForeignKey("organizations.org_id"), nullable=True)
    department_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    employee_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    email_verified: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    mfa_enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    failed_attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    locked_until: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class UserSession(Base):
    """Active user session tokens (supports explicit logout & session revocation)."""

    __tablename__ = "user_sessions"

    session_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = mapped_column(String(64), ForeignKey("users.user_id"), nullable=False, index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    user_agent: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class ManagedDocument(Base):
    """Centralized document management with integrity hash, versioning, and verification status."""

    __tablename__ = "managed_documents"

    doc_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    entity_type: Mapped[str] = mapped_column(String(32), nullable=False, index=True)  # org | project | tender | bid | invoice | inspection
    entity_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    category: Mapped[str] = mapped_column(String(64), nullable=False)
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    mime_type: Mapped[str] = mapped_column(String(128), nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    sha256_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    storage_path: Mapped[str] = mapped_column(String(512), nullable=False)
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    verification_status: Mapped[str] = mapped_column(
        String(32), default="uploaded", nullable=False
    )  # uploaded | under_verification | verified | rejected | expired | resubmission_required
    expires_at: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    uploaded_by: Mapped[str] = mapped_column(String(64), nullable=False)
    is_public: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    download_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class EgovProject(Base):
    """Government road project lifecycle record (prior to & linked with Contract)."""

    __tablename__ = "egov_projects"

    project_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    org_id: Mapped[str] = mapped_column(String(64), ForeignKey("organizations.org_id"), nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    category: Mapped[str] = mapped_column(String(64), default="rural_road", nullable=False)
    department: Mapped[str] = mapped_column(String(255), nullable=False)
    district: Mapped[str] = mapped_column(String(128), nullable=False)
    state: Mapped[str] = mapped_column(String(64), nullable=False)
    road_start: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    road_end: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    road_length_km: Mapped[float] = mapped_column(Float, nullable=False)
    admin_approval_amount: Mapped[float] = mapped_column(Float, nullable=False)
    tech_sanction_amount: Mapped[float] = mapped_column(Float, nullable=False)
    estimated_cost: Mapped[float] = mapped_column(Float, nullable=False)
    approved_budget: Mapped[float] = mapped_column(Float, nullable=False)
    financial_year: Mapped[str] = mapped_column(String(16), default="2026-27", nullable=False)
    surface_type: Mapped[str] = mapped_column(String(64), default="bituminous", nullable=False)
    estimated_duration_months: Mapped[int] = mapped_column(Integer, default=12, nullable=False)
    status: Mapped[str] = mapped_column(
        String(32), default="draft", nullable=False
    )  # draft | pending_approval | approved | tender_published | under_evaluation | awarded | under_construction | completed
    contract_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True, index=True)
    created_by: Mapped[str] = mapped_column(String(64), nullable=False)
    approved_by: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class EgovTenderConfig(Base):
    """Extended tender lifecycle, eligibility rules, deadlines, and amendment history."""

    __tablename__ = "egov_tender_configs"

    tender_id: Mapped[str] = mapped_column(String(64), ForeignKey("tenders.tender_id"), primary_key=True)
    project_id: Mapped[str] = mapped_column(String(64), ForeignKey("egov_projects.project_id"), nullable=False, index=True)
    department_id: Mapped[Optional[str]] = mapped_column(String(64), ForeignKey("organizations.org_id"), nullable=True, index=True)
    tender_number: Mapped[Optional[str]] = mapped_column(String(64), unique=True, nullable=True, index=True)
    estimated_value: Mapped[float] = mapped_column(Float, nullable=False)
    emd_amount: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    tender_fee: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    min_turnover: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    required_class: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    required_docs: Mapped[list[str]] = mapped_column(JSONType, default=list, nullable=False)
    submission_deadline: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    allow_multiple_awards: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    status: Mapped[str] = mapped_column(
        String(32), default="draft", nullable=False
    )  # draft | pending_approval | published | open | closed | technical_evaluation | financial_evaluation | awarded | cancelled
    amendments: Mapped[list[dict[str, Any]]] = mapped_column(JSONType, default=list, nullable=False)


class TenderApplication(Base):
    """Tamper-evident contractor application & bid submission record."""

    __tablename__ = "tender_applications"

    submission_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    tender_id: Mapped[str] = mapped_column(String(64), ForeignKey("tenders.tender_id"), nullable=False, index=True)
    contractor_org_id: Mapped[str] = mapped_column(String(64), ForeignKey("organizations.org_id"), nullable=False, index=True)
    bid_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    technical_doc_ids: Mapped[list[str]] = mapped_column(JSONType, default=list, nullable=False)
    financial_bid_amount: Mapped[float] = mapped_column(Float, nullable=False)
    encrypted_financial_bid: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    emd_paid_ref: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    declarations_accepted: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    submission_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="submitted", nullable=False)
    submitted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    __table_args__ = (UniqueConstraint("tender_id", "contractor_org_id", name="uq_tender_contractor_app"),)


class BidEvaluation(Base):
    """Two-stage (technical & financial) evaluation remarks and decisions."""

    __tablename__ = "bid_evaluations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    tender_id: Mapped[str] = mapped_column(String(64), ForeignKey("tenders.tender_id"), nullable=False, index=True)
    submission_id: Mapped[str] = mapped_column(String(64), ForeignKey("tender_applications.submission_id"), nullable=False)
    stage: Mapped[str] = mapped_column(String(24), nullable=False)  # technical | financial
    qualified: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    score: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    remarks: Mapped[str] = mapped_column(Text, default="", nullable=False)
    evaluator_id: Mapped[str] = mapped_column(String(64), nullable=False)
    evaluated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class ConstructionMilestone(Base):
    """Planned construction milestones linked to `contract_id`."""

    __tablename__ = "construction_milestones"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    contract_id: Mapped[str] = mapped_column(String(64), ForeignKey("contracts.contract_id"), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    target_pct: Mapped[float] = mapped_column(Float, nullable=False)
    due_date: Mapped[date] = mapped_column(Date, nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="pending", nullable=False)


class SiteInspection(Base):
    """Immutable site engineer inspection report linked to `contract_id`."""

    __tablename__ = "site_inspections"

    inspection_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    contract_id: Mapped[str] = mapped_column(String(64), ForeignKey("contracts.contract_id"), nullable=False, index=True)
    engineer_id: Mapped[str] = mapped_column(String(64), nullable=False)
    reported_progress_pct: Mapped[float] = mapped_column(Float, nullable=False)
    verified_progress_pct: Mapped[float] = mapped_column(Float, nullable=False)
    completed_km: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    materials_verified: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    has_geotagged_photos: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    lat: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    lon: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    deviations: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    inspected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class Invoice(Base):
    """Contractor invoice / payment request linked to `contract_id`."""

    __tablename__ = "invoices"

    invoice_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    contract_id: Mapped[str] = mapped_column(String(64), ForeignKey("contracts.contract_id"), nullable=False, index=True)
    contractor_org_id: Mapped[str] = mapped_column(String(64), nullable=False)
    invoice_ref: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    amount: Mapped[float] = mapped_column(Float, nullable=False)
    claimed_progress_pct: Mapped[float] = mapped_column(Float, nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    measurement_cert_attached: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    supporting_doc_complete: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="submitted", nullable=False)  # submitted | approved | rejected
    approved_by: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class Investigation(Base):
    """Formal auditor investigation linked to `contract_id`."""

    __tablename__ = "investigations"

    investigation_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    contract_id: Mapped[str] = mapped_column(String(64), ForeignKey("contracts.contract_id"), nullable=False, index=True)
    auditor_id: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="open", nullable=False)
    observations: Mapped[str] = mapped_column(Text, default="", nullable=False)
    requested_docs: Mapped[list[str]] = mapped_column(JSONType, default=list, nullable=False)
    outcome: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class SystemAuditLog(Base):
    """Append-only security & workflow audit log."""

    __tablename__ = "system_audit_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    actor_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    actor_role: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    action: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    entity_type: Mapped[str] = mapped_column(String(32), nullable=False)
    entity_id: Mapped[str] = mapped_column(String(64), nullable=False)
    details: Mapped[dict[str, Any]] = mapped_column(JSONType, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class InspectionReport(Base):
    """Detailed chronological construction inspection report (Section 4A)."""

    __tablename__ = "inspection_reports"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    project_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True, index=True)
    contract_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("contracts.contract_id"), nullable=False, index=True
    )
    inspection_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    inspection_officer_id: Mapped[str] = mapped_column(String(64), nullable=False)
    reported_progress: Mapped[float] = mapped_column(Float, nullable=False)
    verified_progress: Mapped[float] = mapped_column(Float, nullable=False)
    road_length_completed: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    material_quantity_reported: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    material_quantity_verified: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    inspection_notes: Mapped[str] = mapped_column(Text, nullable=False)
    lat: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    lon: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    evidence_references: Mapped[list[str]] = mapped_column(JSONType, default=list, nullable=False)
    verification_status: Mapped[str] = mapped_column(String(32), default="verified", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class PublicComplaint(Base):
    """Public citizen complaint or irregularity report with reference tracking."""

    __tablename__ = "public_complaints"

    reference_no: Mapped[str] = mapped_column(String(64), primary_key=True)
    project_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True, index=True)
    category: Mapped[str] = mapped_column(String(64), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    district: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    status: Mapped[str] = mapped_column(String(32), default="received", nullable=False)
    public_response: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class SitePhotograph(Base):
    """Daily geotagged site photograph with device vs server timestamps and hash deduplication."""

    __tablename__ = "site_photographs"

    photo_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    project_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    contract_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True, index=True)
    milestone_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    user_id: Mapped[str] = mapped_column(String(64), nullable=False)
    org_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    lat: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    lon: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    gps_accuracy_m: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    corridor_distance_m: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    location_status: Mapped[str] = mapped_column(String(48), default="LOCATION_MATCHED", nullable=False)
    device_captured_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    server_received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    capture_method: Mapped[str] = mapped_column(String(24), default="live_camera", nullable=False)  # live_camera | file_upload
    sha256_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    duplicate_of_photo_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    mime_type: Mapped[str] = mapped_column(String(128), nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    storage_path: Mapped[str] = mapped_column(String(512), nullable=False)
    verification_status: Mapped[str] = mapped_column(String(32), default="verified_capture", nullable=False)
    is_public: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    notes: Mapped[str] = mapped_column(Text, default="", nullable=False)


class LocationVerification(Base):
    """GPS-to-road-corridor verification log."""

    __tablename__ = "location_verifications"

    verification_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    project_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    user_id: Mapped[str] = mapped_column(String(64), nullable=False)
    lat: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    lon: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    accuracy_m: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    distance_m: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    result_status: Mapped[str] = mapped_column(String(48), nullable=False)
    checked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class SatelliteScene(Base):
    """Registered satellite imagery scene (baseline or subsequent) with full provenance."""

    __tablename__ = "satellite_scenes"

    scene_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    project_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    provider: Mapped[str] = mapped_column(String(64), nullable=False)
    acquisition_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    processed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    resolution_m: Mapped[float] = mapped_column(Float, default=10.0, nullable=False)
    cloud_cover_pct: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    crs: Mapped[str] = mapped_column(String(32), default="EPSG:4326", nullable=False)
    quality_status: Mapped[str] = mapped_column(String(32), default="suitable", nullable=False)
    license_info: Mapped[str] = mapped_column(String(128), default="Copernicus Sentinel Open Data", nullable=False)
    is_baseline: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_synthetic_fixture: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    ndvi_mean: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    change_detected: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    change_summary: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    image_ref: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)
    dataset_id: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    bounds_json: Mapped[Optional[list[float]]] = mapped_column(JSONType, nullable=True)
    processing_method: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    retrieval_status: Mapped[str] = mapped_column(String(32), default="retrieved", nullable=False)
    algorithm_version: Mapped[str] = mapped_column(String(32), default="gee-ndvi-v1", nullable=False)
    confidence: Mapped[Optional[str]] = mapped_column(String(24), nullable=True)
    limitations: Mapped[Optional[str]] = mapped_column(Text, nullable=True)


class OtpChallenge(Base):
    """Hashed, single-use, expiring MFA OTP challenge with attempt and resend limits."""

    __tablename__ = "otp_challenges"

    challenge_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = mapped_column(String(64), ForeignKey("users.user_id"), nullable=False, index=True)
    channel: Mapped[str] = mapped_column(String(16), default="email", nullable=False)  # email | sms
    otp_hash: Mapped[str] = mapped_column(String(128), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    used: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    delivery_status: Mapped[str] = mapped_column(String(32), default="sent", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
