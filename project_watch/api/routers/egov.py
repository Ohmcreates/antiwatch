"""E-Governance lifecycle, auth, DMS, evaluation, inspection, invoicing, and public portal routers."""

import hashlib
import uuid
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from project_watch.api.auth import (
    LOCKOUT_MINUTES,
    MAX_FAILED_ATTEMPTS,
    VALID_ROLES,
    create_user_session,
    decrypt_bid_amount,
    encrypt_bid_amount,
    get_current_user,
    hash_password,
    issue_capture_token,
    log_audit_event,
    require_roles,
    verify_capture_token,
    verify_password,
)
from project_watch.api.mfa import create_and_deliver_otp, verify_user_otp
from project_watch.config.settings import get_settings
from project_watch.db.models import (
    Bid,
    Company,
    Contract,
    FlagRecord,
    Payment,
    RiskScore,
    RoadGeometry,
    Tender,
)
from project_watch.core.geo import haversine_m
from project_watch.db.models_egov import (
    BidEvaluation,
    ConstructionMilestone,
    EgovProject,
    EgovTenderConfig,
    InspectionReport,
    Investigation,
    Invoice,
    LocationVerification,
    ManagedDocument,
    Organization,
    PublicComplaint,
    SatelliteScene,
    SiteInspection,
    SitePhotograph,
    SystemAuditLog,
    TenderApplication,
    User,
    UserSession,
)
from project_watch.db.session import get_db
from project_watch.score.explain import DISCLAIMER

auth_router = APIRouter(prefix="/auth", tags=["auth"])
egov_router = APIRouter(prefix="/egov", tags=["egov"])
admin_router = APIRouter(prefix="/admin", tags=["admin"])
public_router = APIRouter(prefix="/public", tags=["public"])


class OtpRequestIn(BaseModel):
    email: str
    channel: str = "email"  # email | sms
    phone: Optional[str] = None


class AdminRoleAssignIn(BaseModel):
    role: str


@auth_router.post("/otp/request")
def request_otp(payload: OtpRequestIn, db: Session = Depends(get_db)) -> dict[str, str]:
    """Request an MFA OTP without leaking whether the email account exists."""
    user = db.query(User).filter_by(email=payload.email.lower()).first()
    if user is None or not user.is_active:
        return {"status": "accepted", "message": "If an active account exists, a verification code has been dispatched."}
    ok, detail, _ = create_and_deliver_otp(db, user, channel=payload.channel, phone=payload.phone)
    if not ok and "limit" in detail.lower():
        raise HTTPException(status_code=429, detail=detail)
    if not ok:
        raise HTTPException(status_code=502, detail=f"OTP delivery failed: {detail}")
    return {"status": "sent", "message": "Verification code dispatched."}


class RegisterIn(BaseModel):
    email: str
    full_name: str
    password: str = Field(..., min_length=8)
    role: str
    org_name: str
    org_type: str = "contractor"  # dept | contractor | audit
    dept_type: Optional[str] = None
    registration_no: Optional[str] = None
    pan_masked: Optional[str] = None
    gstin: Optional[str] = None
    address: Optional[str] = None
    official_phone: Optional[str] = None
    contractor_class: Optional[str] = None
    annual_turnover: Optional[float] = None
    department_id: Optional[str] = None
    employee_id: Optional[str] = None


class LoginIn(BaseModel):
    email: str
    password: str
    otp_code: str = "123456"
    portal_role: Optional[str] = None


class CompanyUserIn(BaseModel):
    email: str
    full_name: str
    password: str = Field(..., min_length=8)
    employee_id: Optional[str] = None


class ProjectIn(BaseModel):
    project_id: str
    name: str
    category: str = "rural_road"
    department: str
    district: str
    state: str
    road_start: Optional[str] = None
    road_end: Optional[str] = None
    road_length_km: float = Field(..., gt=0)
    admin_approval_amount: float = Field(..., gt=0)
    tech_sanction_amount: float = Field(..., gt=0)
    estimated_cost: float = Field(..., gt=0)
    approved_budget: float = Field(..., gt=0)
    financial_year: str = "2026-27"
    surface_type: str = "bituminous"
    estimated_duration_months: int = Field(default=12, gt=0)


class TenderIn(BaseModel):
    tender_id: str
    project_id: str
    title: str
    tender_number: Optional[str] = None
    estimated_value: float = Field(..., gt=0)
    emd_amount: float = Field(default=0.0, ge=0)
    tender_fee: float = Field(default=0.0, ge=0)
    min_turnover: float = Field(default=0.0, ge=0)
    required_class: Optional[str] = None
    required_docs: list[str] = Field(default_factory=list)
    submission_deadline: datetime
    allow_multiple_awards: bool = False


class ApplyBidIn(BaseModel):
    financial_bid_amount: float = Field(..., gt=0)
    emd_paid_ref: Optional[str] = None
    declarations_accepted: bool = True
    technical_doc_ids: list[str] = Field(default_factory=list)
    bid_text: str = ""


class EvalIn(BaseModel):
    submission_id: str
    qualified: bool
    score: Optional[float] = None
    remarks: str = ""


class AwardIn(BaseModel):
    submission_id: str
    awarded_amount: float = Field(..., gt=0)


class InspectionIn(BaseModel):
    reported_progress_pct: float = Field(..., ge=0, le=100)
    verified_progress_pct: float = Field(..., ge=0, le=100)
    completed_km: float = Field(default=0.0, ge=0)
    materials_verified: bool = True
    has_geotagged_photos: bool = True
    lat: Optional[float] = None
    lon: Optional[float] = None
    description: str
    deviations: Optional[str] = None


class InvoiceIn(BaseModel):
    invoice_ref: str
    amount: float = Field(..., gt=0)
    claimed_progress_pct: float = Field(..., ge=0, le=100)
    description: str
    measurement_cert_attached: bool = True
    supporting_doc_complete: bool = True


class InvestigateIn(BaseModel):
    observations: str
    requested_docs: list[str] = Field(default_factory=list)
    outcome: Optional[str] = None
    status: str = "open"


@auth_router.post("/register")
def register(payload: RegisterIn, db: Session = Depends(get_db)) -> dict[str, Any]:
    if payload.role not in VALID_ROLES or payload.role == "admin":
        raise HTTPException(status_code=400, detail="Invalid registration role")
    if db.query(User).filter_by(email=payload.email.lower()).first():
        raise HTTPException(status_code=409, detail="Email already registered")

    if payload.org_type == "contractor" or payload.role == "contractor":
        if payload.registration_no and db.query(Organization).filter_by(org_type="contractor", registration_no=payload.registration_no).first():
            raise HTTPException(status_code=409, detail="Company with this registration number is already registered")
        if payload.gstin and db.query(Organization).filter_by(org_type="contractor", gstin=payload.gstin).first():
            raise HTTPException(status_code=409, detail="Company with this GSTIN is already registered")
        if payload.pan_masked and "XXXX" not in payload.pan_masked.upper() and db.query(Organization).filter_by(org_type="contractor", pan_masked=payload.pan_masked).first():
            raise HTTPException(status_code=409, detail="Company with this PAN is already registered")

    org_id = f"ORG-{uuid.uuid4().hex[:10].upper()}"
    org = Organization(
        org_id=org_id,
        name=payload.org_name,
        org_type=payload.org_type,
        dept_type=payload.dept_type,
        registration_no=payload.registration_no,
        pan_masked=payload.pan_masked,
        gstin=payload.gstin,
        address=payload.address,
        official_email=payload.email.lower(),
        official_phone=payload.official_phone,
        contractor_class=payload.contractor_class,
        annual_turnover=payload.annual_turnover,
        approval_status="pending",
    )
    db.add(org)
    db.flush()

    if payload.org_type == "contractor":
        db.add(
            Company(
                company_id=org_id,
                organization_id=org_id,
                name=payload.org_name,
                cin=payload.registration_no,
                gstin=payload.gstin,
                pan_masked=payload.pan_masked,
                registered_address=payload.address,
                phone=payload.official_phone,
                email=payload.email.lower(),
                verification_status="pending",
            )
        )

    uid = f"USR-{uuid.uuid4().hex[:10].upper()}"
    user = User(
        user_id=uid,
        email=payload.email.lower(),
        full_name=payload.full_name,
        password_hash=hash_password(payload.password),
        role=payload.role,
        org_id=org_id,
        department_id=payload.department_id,
        employee_id=payload.employee_id,
        email_verified=True,
        mfa_enabled=True,
    )
    db.add(user)
    log_audit_event(db, uid, payload.role, "user.registered", "user", uid, {"org_id": org_id})
    db.commit()
    return {"user_id": uid, "org_id": org_id, "role": payload.role, "approval_status": "pending"}


@auth_router.post("/login")
def login(payload: LoginIn, request: Request, response: Response, db: Session = Depends(get_db)) -> dict[str, Any]:
    user = db.query(User).filter_by(email=payload.email.lower()).first()
    if user is None:
        raise HTTPException(status_code=401, detail="Invalid credentials")

    now = datetime.now(timezone.utc)
    if user.locked_until:
        lu = user.locked_until if user.locked_until.tzinfo else user.locked_until.replace(tzinfo=timezone.utc)
        if lu > now:
            raise HTTPException(status_code=423, detail="Account temporarily locked due to failed attempts")

    if not verify_password(payload.password, user.password_hash):
        user.failed_attempts += 1
        if user.failed_attempts >= MAX_FAILED_ATTEMPTS:
            user.locked_until = now + timedelta(minutes=LOCKOUT_MINUTES)
        db.commit()
        raise HTTPException(status_code=401, detail="Invalid credentials")

    if user.mfa_enabled:
        otp_ok, otp_msg = verify_user_otp(db, user, payload.otp_code)
        if not otp_ok:
            log_audit_event(db, user.user_id, user.role, "user.mfa_failed", "user", user.user_id, {"reason": otp_msg})
            db.commit()
            raise HTTPException(status_code=401, detail=otp_msg)
    if payload.portal_role and payload.portal_role != user.role:
        raise HTTPException(
            status_code=403,
            detail=f"Account role '{user.role}' cannot sign in through the '{payload.portal_role}' portal",
        )

    user.failed_attempts = 0
    user.locked_until = None
    token, sess = create_user_session(db, user, request.headers.get("user-agent", ""))
    log_audit_event(db, user.user_id, user.role, "user.login", "session", sess.session_id)
    db.commit()

    response.set_cookie("pw_session", token, httponly=True, samesite="lax")
    return {
        "access_token": token,
        "token_type": "bearer",
        "user": {
            "user_id": user.user_id,
            "email": user.email,
            "full_name": user.full_name,
            "role": user.role,
            "org_id": user.org_id,
        },
    }


@auth_router.post("/logout")
def logout(request: Request, response: Response, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> dict[str, str]:
    auth_hdr = request.headers.get("authorization", "")
    raw = auth_hdr[7:].strip() if auth_hdr.lower().startswith("bearer ") else request.cookies.get("pw_session", "")
    from project_watch.api.auth import decode_token

    claims = decode_token(raw)
    sess = db.get(UserSession, claims.get("sid"))
    if sess:
        sess.revoked = True
    log_audit_event(db, user.user_id, user.role, "user.logout", "session", claims.get("sid", ""))
    db.commit()
    response.delete_cookie("pw_session")
    return {"status": "logged_out"}


@auth_router.get("/me")
def me(db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> dict[str, Any]:
    org = db.get(Organization, user.org_id) if user.org_id else None
    return {
        "user_id": user.user_id,
        "email": user.email,
        "full_name": user.full_name,
        "role": user.role,
        "org_id": user.org_id,
        "org_name": org.name if org else None,
        "org_type": org.org_type if org else None,
        "approval_status": org.approval_status if org else None,
    }


@egov_router.post("/company/users")
def add_company_user(
    payload: CompanyUserIn,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("contractor", "admin")),
) -> dict[str, Any]:
    if not user.org_id:
        raise HTTPException(status_code=400, detail="No organization linked to user")
    if db.query(User).filter_by(email=payload.email.lower()).first():
        raise HTTPException(status_code=409, detail="Email already registered")
    uid = f"USR-{uuid.uuid4().hex[:10].upper()}"
    new_user = User(
        user_id=uid,
        email=payload.email.lower(),
        full_name=payload.full_name,
        password_hash=hash_password(payload.password),
        role="contractor",
        org_id=user.org_id,
        employee_id=payload.employee_id,
        email_verified=True,
        mfa_enabled=True,
    )
    db.add(new_user)
    log_audit_event(db, user.user_id, user.role, "company.user_added", "user", uid, {"org_id": user.org_id})
    db.commit()
    return {"user_id": uid, "org_id": user.org_id, "role": "contractor"}


class PasswordResetIn(BaseModel):
    current_password: str
    new_password: str = Field(..., min_length=8)


@auth_router.post("/reset-password")
def reset_password(
    payload: PasswordResetIn,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict[str, str]:
    if not verify_password(payload.current_password, user.password_hash):
        raise HTTPException(status_code=401, detail="Current password is incorrect")
    user.password_hash = hash_password(payload.new_password)
    log_audit_event(db, user.user_id, user.role, "user.password_reset", "user", user.user_id)
    db.commit()
    return {"status": "password_updated"}


@admin_router.post("/orgs/{org_id}/approve")
def approve_org(
    org_id: str,
    status: str = "approved",
    db: Session = Depends(get_db),
    admin: User = Depends(require_roles("admin")),
) -> dict[str, str]:
    org = db.get(Organization, org_id)
    if org is None:
        raise HTTPException(status_code=404, detail="Organization not found")
    if status not in ("approved", "rejected"):
        raise HTTPException(status_code=400, detail="Invalid status")
    org.approval_status = status
    org.approved_by = admin.user_id
    comp = db.get(Company, org_id)
    if comp:
        comp.verification_status = status
    log_audit_event(db, admin.user_id, admin.role, f"org.{status}", "organization", org_id)
    db.commit()
    return {"org_id": org_id, "approval_status": org.approval_status}


@admin_router.get("/orgs")
def list_orgs(
    status: Optional[str] = None,
    db: Session = Depends(get_db),
    admin: User = Depends(require_roles("admin")),
) -> list[dict[str, Any]]:
    q = db.query(Organization)
    if status:
        q = q.filter(Organization.approval_status == status)
    return [
        {
            "org_id": o.org_id,
            "name": o.name,
            "org_type": o.org_type,
            "registration_no": o.registration_no,
            "gstin": o.gstin,
            "approval_status": o.approval_status,
        }
        for o in q.order_by(Organization.created_at.desc()).all()
    ]


@admin_router.get("/users")
def list_admin_users(
    q: Optional[str] = None,
    role: Optional[str] = None,
    active: Optional[bool] = None,
    db: Session = Depends(get_db),
    admin: User = Depends(require_roles("admin")),
) -> list[dict[str, Any]]:
    query = db.query(User)
    if role:
        query = query.filter(User.role == role)
    if active is not None:
        query = query.filter(User.is_active == active)
    rows = query.order_by(User.created_at.desc()).all()
    if q:
        ql = q.lower()
        rows = [u for u in rows if ql in u.email.lower() or ql in u.full_name.lower() or (u.org_id and ql in u.org_id.lower())]
    return [
        {
            "user_id": u.user_id,
            "email": u.email,
            "full_name": u.full_name,
            "role": u.role,
            "org_id": u.org_id,
            "is_active": u.is_active,
            "mfa_enabled": u.mfa_enabled,
            "created_at": u.created_at.isoformat() if u.created_at else None,
        }
        for u in rows
    ]


@admin_router.post("/users/{user_id}/role")
def assign_user_role(
    user_id: str,
    payload: AdminRoleAssignIn,
    db: Session = Depends(get_db),
    admin: User = Depends(require_roles("admin")),
) -> dict[str, str]:
    if payload.role not in VALID_ROLES:
        raise HTTPException(status_code=400, detail="Invalid role")
    target = db.get(User, user_id)
    if target is None:
        raise HTTPException(status_code=404, detail="User not found")
    old_role = target.role
    target.role = payload.role
    log_audit_event(db, admin.user_id, admin.role, "user.role_changed", "user", user_id, {"old_role": old_role, "new_role": payload.role})
    db.commit()
    return {"user_id": user_id, "role": target.role}


@admin_router.post("/users/{user_id}/suspend")
def suspend_user(
    user_id: str,
    db: Session = Depends(get_db),
    admin: User = Depends(require_roles("admin")),
) -> dict[str, Any]:
    if user_id == admin.user_id:
        raise HTTPException(status_code=400, detail="Cannot suspend your own administrator account")
    target = db.get(User, user_id)
    if target is None:
        raise HTTPException(status_code=404, detail="User not found")
    target.is_active = False
    for sess in db.query(UserSession).filter_by(user_id=user_id, revoked=False).all():
        sess.revoked = True
    log_audit_event(db, admin.user_id, admin.role, "user.suspended", "user", user_id)
    db.commit()
    return {"user_id": user_id, "is_active": False}


@admin_router.post("/users/{user_id}/reactivate")
def reactivate_user(
    user_id: str,
    db: Session = Depends(get_db),
    admin: User = Depends(require_roles("admin")),
) -> dict[str, Any]:
    target = db.get(User, user_id)
    if target is None:
        raise HTTPException(status_code=404, detail="User not found")
    target.is_active = True
    target.failed_attempts = 0
    target.locked_until = None
    log_audit_event(db, admin.user_id, admin.role, "user.reactivated", "user", user_id)
    db.commit()
    return {"user_id": user_id, "is_active": True}


@admin_router.post("/users/{user_id}/revoke-sessions")
def revoke_user_sessions(
    user_id: str,
    db: Session = Depends(get_db),
    admin: User = Depends(require_roles("admin")),
) -> dict[str, Any]:
    target = db.get(User, user_id)
    if target is None:
        raise HTTPException(status_code=404, detail="User not found")
    count = 0
    for sess in db.query(UserSession).filter_by(user_id=user_id, revoked=False).all():
        sess.revoked = True
        count += 1
    log_audit_event(db, admin.user_id, admin.role, "user.sessions_revoked", "user", user_id, {"revoked_count": count})
    db.commit()
    return {"user_id": user_id, "revoked_count": count}


@admin_router.post("/crypto/rotate-bid-keys")
def rotate_bid_encryption_keys(
    target_version: Optional[str] = None,
    db: Session = Depends(get_db),
    admin: User = Depends(require_roles("admin")),
) -> dict[str, Any]:
    """Re-encrypt all sealed financial bids under the target/active AES-256-GCM key version."""
    rotated_apps = 0
    for app_row in db.query(TenderApplication).filter(TenderApplication.encrypted_financial_bid.isnot(None)).all():
        amt = decrypt_bid_amount(app_row.encrypted_financial_bid, app_row.tender_id, app_row.contractor_org_id)
        app_row.encrypted_financial_bid = encrypt_bid_amount(amt, app_row.tender_id, app_row.contractor_org_id, key_version=target_version)
        rotated_apps += 1
    rotated_bids = 0
    for b in db.query(Bid).filter(Bid.encrypted_financial_bid.isnot(None)).all():
        amt = decrypt_bid_amount(b.encrypted_financial_bid, b.tender_id, b.company_id)
        b.encrypted_financial_bid = encrypt_bid_amount(amt, b.tender_id, b.company_id, key_version=target_version)
        rotated_bids += 1
    log_audit_event(db, admin.user_id, admin.role, "crypto.bid_keys_rotated", "system", "bid_keyring", {"rotated_apps": rotated_apps, "rotated_bids": rotated_bids})
    db.commit()
    return {"status": "rotated", "rotated_applications": rotated_apps, "rotated_bids": rotated_bids}


@admin_router.get("/audit-logs")
def list_system_audit_logs(
    db: Session = Depends(get_db),
    admin: User = Depends(require_roles("admin", "auditor")),
) -> list[dict[str, Any]]:
    rows = db.query(SystemAuditLog).order_by(SystemAuditLog.id.desc()).limit(200).all()
    return [
        {
            "id": r.id,
            "actor_id": r.actor_id,
            "actor_role": r.actor_role,
            "action": r.action,
            "entity_type": r.entity_type,
            "entity_id": r.entity_id,
            "details": r.details,
            "created_at": r.created_at.isoformat() if r.created_at else None,
        }
        for r in rows
    ]


ALLOWED_DOC_EXTS = {".pdf", ".jpg", ".jpeg", ".png"}


def _valid_magic_bytes(ext: str, content: bytes) -> bool:
    if ext == ".pdf":
        return content.startswith(b"%PDF-")
    if ext in (".jpg", ".jpeg"):
        return content.startswith(b"\xff\xd8\xff")
    if ext == ".png":
        return content.startswith(b"\x89PNG\r\n\x1a\n")
    return False


@egov_router.post("/documents/upload")
def upload_managed_document(
    entity_type: str = Form(...),
    entity_id: str = Form(...),
    category: str = Form(...),
    is_public: bool = Form(default=False),
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    ext = Path(file.filename or "").suffix.lower()
    if ext not in ALLOWED_DOC_EXTS:
        raise HTTPException(status_code=400, detail="Only PDF, JPG, JPEG, and PNG files are allowed")
    content = file.file.read()
    if len(content) > 25 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="File exceeds 25 MB limit")
    if not _valid_magic_bytes(ext, content):
        raise HTTPException(status_code=400, detail="File content does not match declared file signature")

    sha = hashlib.sha256(content).hexdigest()
    doc_dir = get_settings().processed_data_dir / "dms"
    doc_dir.mkdir(parents=True, exist_ok=True)
    doc_id = f"DOC-{uuid.uuid4().hex[:10].upper()}"
    out_path = doc_dir / f"{doc_id}{ext}"
    out_path.write_bytes(content)

    doc = ManagedDocument(
        doc_id=doc_id,
        entity_type=entity_type,
        entity_id=entity_id,
        category=category,
        filename=Path(file.filename or f"{doc_id}{ext}").name,
        mime_type=file.content_type or "application/octet-stream",
        size_bytes=len(content),
        sha256_hash=sha,
        storage_path=str(out_path),
        verification_status="uploaded",
        uploaded_by=user.user_id,
        is_public=is_public,
    )
    db.add(doc)
    log_audit_event(db, user.user_id, user.role, "document.uploaded", "document", doc_id, {"sha256": sha})
    db.commit()
    return {"doc_id": doc_id, "sha256": sha, "verification_status": "uploaded"}


@egov_router.post("/documents/{doc_id}/verify")
def verify_managed_document(
    doc_id: str,
    status: str = "verified",
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("dept_officer", "admin")),
) -> dict[str, str]:
    doc = db.get(ManagedDocument, doc_id)
    if doc is None:
        raise HTTPException(status_code=404, detail="Document not found")
    if status not in ("under_verification", "verified", "rejected", "expired", "resubmission_required"):
        raise HTTPException(status_code=400, detail="Invalid verification status")
    doc.verification_status = status
    log_audit_event(db, user.user_id, user.role, f"document.{status}", "document", doc_id)
    db.commit()
    return {"doc_id": doc_id, "verification_status": status}


@egov_router.get("/documents/{doc_id}/download")
def download_managed_document(
    doc_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> Response:
    doc = db.get(ManagedDocument, doc_id)
    if doc is None:
        raise HTTPException(status_code=404, detail="Document not found")
    if not doc.is_public and user.role == "contractor" and doc.uploaded_by != user.user_id:
        raise HTTPException(status_code=403, detail="Unauthorized document download")
    doc.download_count += 1
    log_audit_event(db, user.user_id, user.role, "document.downloaded", "document", doc_id)
    db.commit()
    return Response(content=Path(doc.storage_path).read_bytes(), media_type=doc.mime_type)


@egov_router.post("/projects")
def create_project(
    payload: ProjectIn,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("dept_officer")),
) -> dict[str, Any]:
    org = db.get(Organization, user.org_id)
    if org is None or org.approval_status != "approved":
        raise HTTPException(status_code=403, detail="Department must be approved before creating projects")
    if db.get(EgovProject, payload.project_id):
        raise HTTPException(status_code=409, detail="Project ID already exists")

    proj = EgovProject(
        **payload.model_dump(),
        org_id=org.org_id,
        status="pending_approval",
        created_by=user.user_id,
    )
    db.add(proj)
    log_audit_event(db, user.user_id, user.role, "project.created", "project", proj.project_id)
    db.commit()
    return {"project_id": proj.project_id, "status": proj.status}


@egov_router.post("/projects/{project_id}/approve")
def approve_project(
    project_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("dept_officer", "admin")),
) -> dict[str, str]:
    proj = db.get(EgovProject, project_id)
    if proj is None:
        raise HTTPException(status_code=404, detail="Project not found")
    proj.status = "approved"
    proj.approved_by = user.user_id
    log_audit_event(db, user.user_id, user.role, "project.approved", "project", project_id)
    db.commit()
    return {"project_id": project_id, "status": proj.status}


@egov_router.post("/tenders")
def create_tender(
    payload: TenderIn,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("dept_officer")),
) -> dict[str, Any]:
    org = db.get(Organization, user.org_id)
    if org is None or org.approval_status != "approved":
        raise HTTPException(status_code=403, detail="Department must be approved before publishing tenders")
    proj = db.get(EgovProject, payload.project_id)
    if proj is None or proj.org_id != user.org_id or proj.status not in ("approved", "tender_preparation", "tender_published"):
        raise HTTPException(status_code=400, detail="Approved project belonging to your department is required")

    t_num = payload.tender_number or payload.tender_id
    if db.get(Tender, payload.tender_id) or db.query(Tender).filter_by(tender_number=t_num).first():
        raise HTTPException(status_code=409, detail="Tender ID or tender number already exists")

    db.add(
        Tender(
            tender_id=payload.tender_id,
            portal="egov_platform",
            title=payload.title,
            issuing_dept=proj.department,
            department_id=user.org_id,
            tender_number=t_num,
            submission_deadline=payload.submission_deadline,
            status="draft",
            allow_multiple_awards=payload.allow_multiple_awards,
            published_at=datetime.now(timezone.utc),
            n_bidders=0,
        )
    )
    cfg = EgovTenderConfig(
        tender_id=payload.tender_id,
        project_id=payload.project_id,
        department_id=user.org_id,
        tender_number=t_num,
        estimated_value=payload.estimated_value,
        emd_amount=payload.emd_amount,
        tender_fee=payload.tender_fee,
        min_turnover=payload.min_turnover,
        required_class=payload.required_class,
        required_docs=payload.required_docs,
        submission_deadline=payload.submission_deadline,
        allow_multiple_awards=payload.allow_multiple_awards,
        status="draft",
    )
    db.add(cfg)
    log_audit_event(db, user.user_id, user.role, "tender.created", "tender", payload.tender_id)
    db.commit()
    return {"tender_id": payload.tender_id, "tender_number": t_num, "status": "draft"}


@egov_router.get("/tenders")
def list_tenders(
    status: Optional[str] = None,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> list[dict[str, Any]]:
    q = db.query(EgovTenderConfig)
    if status:
        q = q.filter(EgovTenderConfig.status == status)
    elif user.role == "contractor":
        q = q.filter(EgovTenderConfig.status.in_(["open", "published", "technical_evaluation", "financial_evaluation", "awarded"]))
    elif user.role == "dept_officer" and user.org_id:
        q = q.filter(EgovTenderConfig.department_id == user.org_id)

    configs = q.all()
    out = []
    for cfg in configs:
        t = db.get(Tender, cfg.tender_id)
        p = db.get(EgovProject, cfg.project_id)
        out.append(
            {
                "tender_id": cfg.tender_id,
                "tender_number": cfg.tender_number or cfg.tender_id,
                "project_id": cfg.project_id,
                "department_id": cfg.department_id or (p.org_id if p else None),
                "issuing_dept": t.issuing_dept if t else (p.department if p else ""),
                "title": t.title if t else cfg.tender_id,
                "estimated_value": cfg.estimated_value,
                "emd_amount": cfg.emd_amount,
                "min_turnover": cfg.min_turnover,
                "required_class": cfg.required_class,
                "required_docs": cfg.required_docs,
                "submission_deadline": cfg.submission_deadline.isoformat() if cfg.submission_deadline else None,
                "status": cfg.status,
                "allow_multiple_awards": cfg.allow_multiple_awards,
                "n_bidders": t.n_bidders if t else 0,
            }
        )
    return out


@egov_router.get("/tenders/{tender_id}")
def get_tender_detail(
    tender_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    cfg = db.get(EgovTenderConfig, tender_id)
    t = db.get(Tender, tender_id)
    if cfg is None or t is None:
        raise HTTPException(status_code=404, detail="Tender not found")
    proj = db.get(EgovProject, cfg.project_id)
    return {
        "tender_id": cfg.tender_id,
        "tender_number": cfg.tender_number or cfg.tender_id,
        "project_id": cfg.project_id,
        "department_id": cfg.department_id or (proj.org_id if proj else None),
        "issuing_dept": t.issuing_dept,
        "title": t.title,
        "estimated_value": cfg.estimated_value,
        "emd_amount": cfg.emd_amount,
        "tender_fee": cfg.tender_fee,
        "min_turnover": cfg.min_turnover,
        "required_class": cfg.required_class,
        "required_docs": cfg.required_docs,
        "submission_deadline": cfg.submission_deadline.isoformat() if cfg.submission_deadline else None,
        "status": cfg.status,
        "allow_multiple_awards": cfg.allow_multiple_awards,
        "n_bidders": t.n_bidders,
    }


@egov_router.get("/tenders/{tender_id}/eligibility")
def check_tender_eligibility(
    tender_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("contractor")),
) -> dict[str, Any]:
    cfg = db.get(EgovTenderConfig, tender_id)
    if cfg is None:
        raise HTTPException(status_code=404, detail="Tender not found")
    org = db.get(Organization, user.org_id) if user.org_id else None
    if org is None:
        raise HTTPException(status_code=400, detail="Contractor organization not found")
    reasons = []
    if org.approval_status != "approved":
        reasons.append(f"Organization verification status is '{org.approval_status}'")
    if cfg.min_turnover > 0 and (org.annual_turnover or 0.0) < cfg.min_turnover:
        reasons.append(f"Annual turnover {org.annual_turnover or 0.0} is below required {cfg.min_turnover}")
    if cfg.required_class and org.contractor_class and org.contractor_class != cfg.required_class:
        reasons.append(f"Contractor class '{org.contractor_class}' does not match required '{cfg.required_class}'")
    already_applied = (
        db.query(TenderApplication)
        .filter_by(tender_id=tender_id, contractor_org_id=user.org_id)
        .first()
        is not None
    )
    return {
        "tender_id": tender_id,
        "company_id": org.org_id,
        "eligible": len(reasons) == 0,
        "verification_status": org.approval_status,
        "already_applied": already_applied,
        "reasons": reasons,
    }


@egov_router.post("/tenders/{tender_id}/publish")
def publish_tender(
    tender_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("dept_officer")),
) -> dict[str, str]:
    cfg = db.get(EgovTenderConfig, tender_id)
    if cfg is None:
        raise HTTPException(status_code=404, detail="Tender not found")
    cfg.status = "open"
    t = db.get(Tender, tender_id)
    if t:
        t.status = "open"
    proj = db.get(EgovProject, cfg.project_id)
    if proj:
        proj.status = "tender_published"
    log_audit_event(db, user.user_id, user.role, "tender.published", "tender", tender_id)
    db.commit()
    return {"tender_id": tender_id, "status": "open"}


@egov_router.post("/tenders/{tender_id}/close")
def close_tender(
    tender_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("dept_officer")),
) -> dict[str, str]:
    cfg = db.get(EgovTenderConfig, tender_id)
    if cfg is None:
        raise HTTPException(status_code=404, detail="Tender not found")
    cfg.status = "technical_evaluation"
    t = db.get(Tender, tender_id)
    if t:
        t.status = "technical_evaluation"
    log_audit_event(db, user.user_id, user.role, "tender.closed", "tender", tender_id)
    db.commit()
    return {"tender_id": tender_id, "status": cfg.status}


@egov_router.post("/tenders/{tender_id}/apply")
def apply_to_tender(
    tender_id: str,
    payload: ApplyBidIn,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("contractor")),
) -> dict[str, Any]:
    cfg = db.get(EgovTenderConfig, tender_id)
    if cfg is None:
        raise HTTPException(status_code=404, detail="Tender not found")
    if cfg.status != "open":
        raise HTTPException(status_code=400, detail="Tender is not open for applications")

    deadline = cfg.submission_deadline
    if deadline.tzinfo is None:
        deadline = deadline.replace(tzinfo=timezone.utc)
    if datetime.now(timezone.utc) > deadline:
        raise HTTPException(status_code=400, detail="Submission deadline has passed")

    if not payload.declarations_accepted:
        raise HTTPException(status_code=400, detail="Declarations must be accepted")

    existing = (
        db.query(TenderApplication)
        .filter_by(tender_id=tender_id, contractor_org_id=user.org_id)
        .first()
    )
    if existing:
        raise HTTPException(status_code=409, detail="Duplicate bid submission is not permitted")

    sub_id = f"SUB-{uuid.uuid4().hex[:10].upper()}"
    bid_id = f"BID-{uuid.uuid4().hex[:10].upper()}"
    doc_dir = get_settings().processed_data_dir / "egov_bids"
    doc_dir.mkdir(parents=True, exist_ok=True)
    bid_path = doc_dir / f"{bid_id}.txt"
    bid_path.write_text(payload.bid_text or f"Technical and Financial Bid by {user.org_id}", encoding="utf-8")

    sub_hash = hashlib.sha256(
        f"{tender_id}:{user.org_id}:{payload.financial_bid_amount}:{bid_id}".encode()
    ).hexdigest()
    now_ts = datetime.now(timezone.utc)
    enc_bid = encrypt_bid_amount(payload.financial_bid_amount, tender_id, user.org_id or user.user_id)

    db.add(
        Bid(
            bid_id=bid_id,
            tender_id=tender_id,
            company_id=user.org_id or user.user_id,
            application_id=sub_id,
            bid_amount=payload.financial_bid_amount,
            encrypted_financial_bid=enc_bid,
            submission_hash=sub_hash,
            submission_status="submitted",
            submitted_at=now_ts,
            is_winner=False,
            document_path=str(bid_path),
        )
    )
    app_row = TenderApplication(
        submission_id=sub_id,
        tender_id=tender_id,
        contractor_org_id=user.org_id or user.user_id,
        bid_id=bid_id,
        technical_doc_ids=payload.technical_doc_ids,
        financial_bid_amount=payload.financial_bid_amount,
        encrypted_financial_bid=enc_bid,
        emd_paid_ref=payload.emd_paid_ref,
        declarations_accepted=payload.declarations_accepted,
        submission_hash=sub_hash,
    )
    db.add(app_row)
    tender = db.get(Tender, tender_id)
    if tender:
        tender.n_bidders += 1
    log_audit_event(db, user.user_id, user.role, "bid.submitted", "application", sub_id, {"tender_id": tender_id, "company_id": user.org_id})
    db.commit()
    return {
        "submission_id": sub_id,
        "bid_id": bid_id,
        "tender_id": tender_id,
        "company_id": user.org_id,
        "submission_hash": sub_hash,
        "status": "submitted",
    }


@egov_router.get("/tenders/{tender_id}/bids")
def view_tender_bids(
    tender_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("dept_officer", "auditor", "admin")),
) -> list[dict[str, Any]]:
    cfg = db.get(EgovTenderConfig, tender_id)
    if cfg is None:
        raise HTTPException(status_code=404, detail="Tender not found")
    proj = db.get(EgovProject, cfg.project_id)
    if user.role == "dept_officer" and proj and proj.org_id != user.org_id:
        raise HTTPException(status_code=403, detail="Unauthorized access to another department's tender bids")
    apps = db.query(TenderApplication).filter_by(tender_id=tender_id).all()
    show_financial = cfg.status in ("financial_evaluation", "awarded")
    log_audit_event(db, user.user_id, user.role, "bids.listed", "tender", tender_id, {"show_financial": show_financial})
    db.commit()
    out = []
    for a in apps:
        fin_amt = None
        if show_financial:
            fin_amt = decrypt_bid_amount(a.encrypted_financial_bid, a.tender_id, a.contractor_org_id) if a.encrypted_financial_bid else a.financial_bid_amount
            log_audit_event(db, user.user_id, user.role, "bid.decrypted", "application", a.submission_id, {"tender_id": tender_id})
        out.append(
            {
                "submission_id": a.submission_id,
                "bid_id": a.bid_id,
                "tender_id": a.tender_id,
                "contractor_org_id": a.contractor_org_id,
                "financial_bid_amount": fin_amt,
                "financial_bid_sealed": not show_financial,
                "status": a.status,
                "submission_hash": a.submission_hash,
            }
        )
    if show_financial:
        db.commit()
    return out


@egov_router.get("/tenders/{tender_id}/bids/{submission_id}")
def view_single_bid(
    tender_id: str,
    submission_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    cfg = db.get(EgovTenderConfig, tender_id)
    app_row = db.get(TenderApplication, submission_id)
    if cfg is None or app_row is None or app_row.tender_id != tender_id:
        raise HTTPException(status_code=404, detail="Bid or tender not found")

    if user.role == "contractor":
        if app_row.contractor_org_id != user.org_id:
            raise HTTPException(status_code=403, detail="Contractors cannot view competitors' bids")
        show_financial = True
    elif user.role == "dept_officer":
        proj = db.get(EgovProject, cfg.project_id)
        if proj and proj.org_id != user.org_id:
            raise HTTPException(status_code=403, detail="Unauthorized access to another department's tender bid")
        show_financial = cfg.status in ("financial_evaluation", "awarded")
    elif user.role in ("auditor", "admin"):
        show_financial = cfg.status in ("financial_evaluation", "awarded")
    else:
        raise HTTPException(status_code=403, detail="Role not permitted to view bids")

    log_audit_event(db, user.user_id, user.role, "bid.viewed", "application", submission_id, {"tender_id": tender_id})
    db.commit()
    fin_amt = None
    if show_financial:
        fin_amt = decrypt_bid_amount(app_row.encrypted_financial_bid, app_row.tender_id, app_row.contractor_org_id) if app_row.encrypted_financial_bid else app_row.financial_bid_amount
        log_audit_event(db, user.user_id, user.role, "bid.decrypted", "application", submission_id, {"tender_id": tender_id})
        db.commit()
    return {
        "submission_id": app_row.submission_id,
        "bid_id": app_row.bid_id,
        "tender_id": app_row.tender_id,
        "contractor_org_id": app_row.contractor_org_id,
        "technical_doc_ids": app_row.technical_doc_ids,
        "financial_bid_amount": fin_amt,
        "financial_bid_sealed": not show_financial,
        "status": app_row.status,
        "submission_hash": app_row.submission_hash,
        "submitted_at": app_row.submitted_at.isoformat() if app_row.submitted_at else None,
    }


@egov_router.post("/tenders/{tender_id}/evaluate/technical")
def evaluate_technical(
    tender_id: str,
    payload: EvalIn,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("dept_officer")),
) -> dict[str, Any]:
    cfg = db.get(EgovTenderConfig, tender_id)
    if cfg is None:
        raise HTTPException(status_code=404, detail="Tender not found")
    ev = BidEvaluation(
        tender_id=tender_id,
        submission_id=payload.submission_id,
        stage="technical",
        qualified=payload.qualified,
        score=payload.score,
        remarks=payload.remarks,
        evaluator_id=user.user_id,
    )
    db.add(ev)
    cfg.status = "financial_evaluation"
    log_audit_event(db, user.user_id, user.role, "evaluation.technical", "application", payload.submission_id)
    db.commit()
    return {"submission_id": payload.submission_id, "stage": "technical", "qualified": payload.qualified}


@egov_router.post("/tenders/{tender_id}/evaluate/financial")
def evaluate_financial(
    tender_id: str,
    payload: EvalIn,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("dept_officer")),
) -> dict[str, Any]:
    ev = BidEvaluation(
        tender_id=tender_id,
        submission_id=payload.submission_id,
        stage="financial",
        qualified=payload.qualified,
        score=payload.score,
        remarks=payload.remarks,
        evaluator_id=user.user_id,
    )
    db.add(ev)
    log_audit_event(db, user.user_id, user.role, "evaluation.financial", "application", payload.submission_id)
    db.commit()
    return {"submission_id": payload.submission_id, "stage": "financial", "qualified": payload.qualified}


@egov_router.post("/tenders/{tender_id}/award")
def award_contract(
    tender_id: str,
    payload: AwardIn,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("dept_officer")),
) -> dict[str, Any]:
    cfg = db.get(EgovTenderConfig, tender_id)
    app_row = db.get(TenderApplication, payload.submission_id)
    if cfg is None or app_row is None or app_row.tender_id != tender_id:
        raise HTTPException(status_code=404, detail="Tender or application not found")
    if cfg.status == "awarded" and not cfg.allow_multiple_awards:
        raise HTTPException(status_code=409, detail="Single-award tender has already been awarded")
    proj = db.get(EgovProject, cfg.project_id)
    if proj is None or proj.org_id != user.org_id:
        raise HTTPException(status_code=404, detail="Project not found")

    contract_id = f"CNT-{proj.project_id}"
    if cfg.allow_multiple_awards and db.get(Contract, contract_id) is not None:
        contract_id = f"CNT-{proj.project_id}-{app_row.contractor_org_id[-6:]}"
    if db.get(Contract, contract_id) is None:
        today = date.today()
        db.add(
            Contract(
                contract_id=contract_id,
                tender_id=tender_id,
                scheme=proj.category,
                state=proj.state,
                district=proj.district,
                package_no=proj.project_id,
                road_name=proj.name,
                road_length_km=proj.road_length_km,
                estimated_cost=proj.estimated_cost,
                awarded_cost=payload.awarded_amount,
                contractor_company_id=app_row.contractor_org_id,
                tender_date=today,
                award_date=today,
                start_date=today,
                scheduled_completion=today + timedelta(days=proj.estimated_duration_months * 30),
                status="under_construction",
            )
        )
        db.add(
            RoadGeometry(
                contract_id=contract_id,
                geom="LINESTRING(85.6200 20.1800, 85.4800 20.1950)",
                source="egov_project",
                confidence="medium",
            )
        )
        for pct, months in [(25.0, 3), (50.0, 6), (75.0, 9), (100.0, proj.estimated_duration_months)]:
            db.add(
                ConstructionMilestone(
                    contract_id=contract_id,
                    title=f"{int(pct)}% Physical Milestone",
                    target_pct=pct,
                    due_date=today + timedelta(days=months * 30),
                )
            )
    if app_row.bid_id:
        b = db.get(Bid, app_row.bid_id)
        if b:
            b.is_winner = True
            b.rank = 1

    app_row.status = "awarded"
    cfg.status = "awarded"
    t = db.get(Tender, tender_id)
    if t:
        t.status = "awarded"
    proj.status = "under_construction"
    proj.contract_id = contract_id
    log_audit_event(db, user.user_id, user.role, "contract.awarded", "contract", contract_id, {"winning_company_id": app_row.contractor_org_id, "tender_id": tender_id})
    db.commit()
    return {
        "contract_id": contract_id,
        "tender_id": tender_id,
        "winning_company_id": app_row.contractor_org_id,
        "awarded_amount": payload.awarded_amount,
        "status": "under_construction",
    }


@egov_router.get("/contractor/dashboard")
def contractor_dashboard(
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("contractor")),
) -> dict[str, Any]:
    org = db.get(Organization, user.org_id) if user.org_id else None
    if org is None:
        raise HTTPException(status_code=404, detail="Contractor organization not found")

    open_cfgs = db.query(EgovTenderConfig).filter(EgovTenderConfig.status.in_(["open", "published"])).all()
    available_tenders = []
    for cfg in open_cfgs:
        t = db.get(Tender, cfg.tender_id)
        available_tenders.append(
            {
                "tender_id": cfg.tender_id,
                "tender_number": cfg.tender_number or cfg.tender_id,
                "title": t.title if t else cfg.tender_id,
                "issuing_dept": t.issuing_dept if t else "",
                "estimated_value": cfg.estimated_value,
                "submission_deadline": cfg.submission_deadline.isoformat() if cfg.submission_deadline else None,
                "status": cfg.status,
            }
        )

    my_apps = db.query(TenderApplication).filter_by(contractor_org_id=org.org_id).all()
    my_bids = db.query(Bid).filter_by(company_id=org.org_id).all()
    my_contracts = db.query(Contract).filter_by(contractor_company_id=org.org_id).all()
    contract_ids = [c.contract_id for c in my_contracts]
    my_payments = db.query(Payment).filter(Payment.contract_id.in_(contract_ids)).all() if contract_ids else []

    return {
        "company_profile": {
            "org_id": org.org_id,
            "name": org.name,
            "registration_no": org.registration_no,
            "gstin": org.gstin,
            "pan_masked": org.pan_masked,
            "address": org.address,
            "contractor_class": org.contractor_class,
            "annual_turnover": org.annual_turnover,
            "verification_status": org.approval_status,
        },
        "available_tenders": available_tenders,
        "applications": [
            {
                "submission_id": a.submission_id,
                "tender_id": a.tender_id,
                "bid_id": a.bid_id,
                "status": a.status,
                "submission_hash": a.submission_hash,
                "submitted_at": a.submitted_at.isoformat() if a.submitted_at else None,
            }
            for a in my_apps
        ],
        "bids": [
            {
                "bid_id": b.bid_id,
                "tender_id": b.tender_id,
                "application_id": b.application_id,
                "bid_amount": b.bid_amount,
                "submission_status": b.submission_status,
                "is_winner": b.is_winner,
            }
            for b in my_bids
        ],
        "contracts": [
            {
                "contract_id": c.contract_id,
                "tender_id": c.tender_id,
                "road_name": c.road_name,
                "awarded_cost": c.awarded_cost,
                "status": c.status,
            }
            for c in my_contracts
        ],
        "payments": [
            {
                "payment_id": p.payment_id,
                "contract_id": p.contract_id,
                "amount": p.amount,
                "paid_at": p.paid_at.isoformat() if p.paid_at else None,
                "bill_ref": p.bill_ref,
            }
            for p in my_payments
        ],
    }


@egov_router.get("/department/dashboard")
def department_dashboard(
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("dept_officer", "auditor", "admin")),
) -> dict[str, Any]:
    q = db.query(EgovTenderConfig)
    if user.role == "dept_officer" and user.org_id:
        q = q.filter(EgovTenderConfig.department_id == user.org_id)
    configs = q.all()

    total_apps = 0
    total_bids = 0
    total_eligible = 0
    pending_tech = 0
    pending_fin = 0
    awarded_count = 0
    tender_rows = []

    for cfg in configs:
        t = db.get(Tender, cfg.tender_id)
        apps = db.query(TenderApplication).filter_by(tender_id=cfg.tender_id).all()
        bids = db.query(Bid).filter_by(tender_id=cfg.tender_id).all()
        evals = db.query(BidEvaluation).filter_by(tender_id=cfg.tender_id).all()
        tech_eval_subs = {e.submission_id for e in evals if e.stage == "technical"}
        fin_eval_subs = {e.submission_id for e in evals if e.stage == "financial"}
        eligible_subs = {e.submission_id for e in evals if e.stage == "technical" and e.qualified}
        if not tech_eval_subs:
            eligible_count = len(apps)
        else:
            eligible_count = len(eligible_subs)

        p_tech = max(0, len(apps) - len(tech_eval_subs))
        p_fin = max(0, len(eligible_subs) - len(fin_eval_subs)) if tech_eval_subs else 0
        if cfg.status == "awarded":
            awarded_count += 1

        total_apps += len(apps)
        total_bids += len(bids)
        total_eligible += eligible_count
        pending_tech += p_tech
        pending_fin += p_fin

        tender_rows.append(
            {
                "tender_id": cfg.tender_id,
                "tender_number": cfg.tender_number or cfg.tender_id,
                "title": t.title if t else cfg.tender_id,
                "status": cfg.status,
                "applications_count": len(apps),
                "submitted_bids_count": len(bids),
                "eligible_bidders_count": eligible_count,
                "pending_technical_evaluations": p_tech,
                "pending_financial_evaluations": p_fin,
            }
        )

    return {
        "total_published_tenders": len(configs),
        "total_applications": total_apps,
        "total_submitted_bids": total_bids,
        "total_eligible_bidders": total_eligible,
        "pending_technical_evaluations": pending_tech,
        "pending_financial_evaluations": pending_fin,
        "awarded_contracts": awarded_count,
        "tenders": tender_rows,
    }


def _build_tender_analysis(db: Session, tender_id: str) -> dict[str, Any]:
    import math
    from itertools import combinations
    from project_watch.db.models import BankAccount, CompanyDirector, Director
    from project_watch.detect.similarity import _char_shingles, _load_bid_text

    bids = db.query(Bid).filter_by(tender_id=tender_id).all()
    companies = {b.company_id: db.get(Company, b.company_id) for b in bids}
    comp_ids = [cid for cid, c in companies.items() if c is not None]

    # Price analysis across all bids on this tender
    amounts = [b.bid_amount for b in bids if b.bid_amount > 0]
    price_cv = None
    spread_pct = None
    if len(amounts) >= 2:
        mean_amt = sum(amounts) / len(amounts)
        std_amt = math.sqrt(sum((x - mean_amt) ** 2 for x in amounts) / len(amounts))
        price_cv = round(std_amt / mean_amt, 4) if mean_amt > 0 else None
        sorted_amts = sorted(amounts)
        spread_pct = round(((sorted_amts[1] - sorted_amts[0]) / sorted_amts[0]) * 100.0, 2) if sorted_amts[0] > 0 else None

    # Text similarity across all bid documents on this tender
    bid_texts = {b.bid_id: _load_bid_text(b) for b in bids}
    similar_pairs = []
    for b1, b2 in combinations(bids, 2):
        t1, t2 = bid_texts.get(b1.bid_id, ""), bid_texts.get(b2.bid_id, "")
        if t1 and t2:
            s1, s2 = _char_shingles(t1), _char_shingles(t2)
            jac = round(len(s1 & s2) / len(s1 | s2), 4) if (s1 and s2) else 0.0
            if jac >= 0.55:
                similar_pairs.append(
                    {
                        "bid_1": b1.bid_id,
                        "company_1": b1.company_id,
                        "bid_2": b2.bid_id,
                        "company_2": b2.company_id,
                        "jaccard_similarity": jac,
                    }
                )

    # Bidder relationship graph (shared address, phone, directors, bank accounts)
    nodes = [{"id": cid, "type": "company", "label": companies[cid].name if companies[cid] else cid} for cid in comp_ids]
    edges: list[dict[str, Any]] = []
    dir_links = db.query(CompanyDirector).filter(CompanyDirector.company_id.in_(comp_ids)).all() if comp_ids else []
    dirs_by_comp: dict[str, set[str]] = {cid: set() for cid in comp_ids}
    for dl in dir_links:
        dirs_by_comp.setdefault(dl.company_id, set()).add(dl.din)
        d_obj = db.get(Director, dl.din)
        if not any(n["id"] == dl.din for n in nodes):
            nodes.append({"id": dl.din, "type": "director", "label": d_obj.name if d_obj else dl.din})
        edges.append({"source": dl.company_id, "target": dl.din, "relation": "director_of"})

    bank_links = db.query(BankAccount).filter(BankAccount.company_id.in_(comp_ids)).all() if comp_ids else []
    banks_by_comp: dict[str, set[str]] = {cid: set() for cid in comp_ids}
    for bl in bank_links:
        banks_by_comp.setdefault(bl.company_id, set()).add(bl.account_hash)

    for c1, c2 in combinations(comp_ids, 2):
        co1, co2 = companies[c1], companies[c2]
        if co1 and co2:
            addr1 = (co1.address_normalized or co1.registered_address or "").strip().lower()
            addr2 = (co2.address_normalized or co2.registered_address or "").strip().lower()
            if addr1 and addr1 == addr2:
                edges.append({"source": c1, "target": c2, "relation": "shared_address"})
            if co1.phone and co1.phone == co2.phone:
                edges.append({"source": c1, "target": c2, "relation": "shared_phone"})
            shared_dirs = dirs_by_comp.get(c1, set()) & dirs_by_comp.get(c2, set())
            for din in shared_dirs:
                edges.append({"source": c1, "target": c2, "relation": "common_director", "din": din})
            shared_banks = banks_by_comp.get(c1, set()) & banks_by_comp.get(c2, set())
            for acc in shared_banks:
                edges.append({"source": c1, "target": c2, "relation": "shared_bank_account", "account_hash": acc})

    signals = []
    if price_cv is not None and price_cv < 0.03:
        signals.append({"type": "low_bid_cv", "value": price_cv})
    if similar_pairs:
        signals.append({"type": "copied_bid_documents", "count": len(similar_pairs)})
    collusion_edges = [e for e in edges if e["relation"] != "director_of"]
    if collusion_edges:
        signals.append({"type": "shared_bidder_attributes", "count": len(collusion_edges)})

    return {
        "tender_id": tender_id,
        "bid_count": len(bids),
        "company_ids": comp_ids,
        "price_cv": price_cv,
        "l1_l2_spread_pct": spread_pct,
        "similar_bid_pairs": similar_pairs,
        "graph": {"nodes": nodes, "edges": edges},
        "signals": signals,
    }


@egov_router.post("/tenders/{tender_id}/analyze")
def analyze_tender_bids(
    tender_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("dept_officer", "auditor", "admin")),
) -> dict[str, Any]:
    if db.get(Tender, tender_id) is None:
        raise HTTPException(status_code=404, detail="Tender not found")
    result = _build_tender_analysis(db, tender_id)
    log_audit_event(db, user.user_id, user.role, "tender.analyzed", "tender", tender_id, {"bid_count": result["bid_count"]})
    db.commit()
    return result


@egov_router.get("/tenders/{tender_id}/network")
def get_tender_bidder_network(
    tender_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("dept_officer", "auditor", "admin")),
) -> dict[str, Any]:
    if db.get(Tender, tender_id) is None:
        raise HTTPException(status_code=404, detail="Tender not found")
    analysis = _build_tender_analysis(db, tender_id)
    return {"tender_id": tender_id, "nodes": analysis["graph"]["nodes"], "edges": analysis["graph"]["edges"]}


@egov_router.post("/contracts/{contract_id}/inspections")
def submit_site_inspection(
    contract_id: str,
    payload: InspectionIn,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("site_engineer")),
) -> dict[str, Any]:
    c = db.get(Contract, contract_id)
    if c is None:
        raise HTTPException(status_code=404, detail="Contract not found")
    insp_id = f"INSP-{uuid.uuid4().hex[:10].upper()}"
    db.add(
        SiteInspection(
            inspection_id=insp_id,
            contract_id=contract_id,
            engineer_id=user.user_id,
            reported_progress_pct=payload.reported_progress_pct,
            verified_progress_pct=payload.verified_progress_pct,
            completed_km=payload.completed_km,
            materials_verified=payload.materials_verified,
            has_geotagged_photos=payload.has_geotagged_photos,
            lat=payload.lat,
            lon=payload.lon,
            description=payload.description,
            deviations=payload.deviations,
        )
    )
    c.physical_progress_pct = payload.verified_progress_pct
    log_audit_event(db, user.user_id, user.role, "inspection.submitted", "inspection", insp_id)
    db.commit()
    return {"inspection_id": insp_id, "verified_progress_pct": payload.verified_progress_pct}


@egov_router.post("/contracts/{contract_id}/invoices")
def submit_invoice(
    contract_id: str,
    payload: InvoiceIn,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("contractor")),
) -> dict[str, Any]:
    if db.get(Contract, contract_id) is None:
        raise HTTPException(status_code=404, detail="Contract not found")
    inv_id = f"INV-{uuid.uuid4().hex[:10].upper()}"
    db.add(
        Invoice(
            invoice_id=inv_id,
            contract_id=contract_id,
            contractor_org_id=user.org_id or user.user_id,
            invoice_ref=payload.invoice_ref,
            amount=payload.amount,
            claimed_progress_pct=payload.claimed_progress_pct,
            description=payload.description,
            measurement_cert_attached=payload.measurement_cert_attached,
            supporting_doc_complete=payload.supporting_doc_complete,
        )
    )
    log_audit_event(db, user.user_id, user.role, "invoice.submitted", "invoice", inv_id)
    db.commit()
    return {"invoice_id": inv_id, "status": "submitted"}


@egov_router.post("/invoices/{invoice_id}/approve")
def approve_invoice(
    invoice_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("dept_officer")),
) -> dict[str, Any]:
    inv = db.get(Invoice, invoice_id)
    if inv is None:
        raise HTTPException(status_code=404, detail="Invoice not found")
    c = db.get(Contract, inv.contract_id)
    if c is None:
        raise HTTPException(status_code=404, detail="Contract not found")

    inv.status = "approved"
    inv.approved_by = user.user_id
    prev_paid = sum(p.amount for p in db.query(Payment).filter_by(contract_id=c.contract_id).all())
    base_cost = c.awarded_cost or c.estimated_cost
    cum_pct = round(min(100.0, ((prev_paid + inv.amount) / base_cost) * 100.0), 2) if base_cost > 0 else 0.0
    pay_id = f"PAY-{uuid.uuid4().hex[:10].upper()}"
    db.add(
        Payment(
            payment_id=pay_id,
            contract_id=c.contract_id,
            paid_at=date.today(),
            amount=inv.amount,
            cumulative_pct=cum_pct,
            milestone=f"Invoice {inv.invoice_ref}",
            bill_ref=inv.invoice_ref,
        )
    )
    c.financial_progress_pct = cum_pct
    log_audit_event(db, user.user_id, user.role, "invoice.approved", "payment", pay_id)
    db.commit()
    return {"invoice_id": invoice_id, "payment_id": pay_id, "financial_progress_pct": cum_pct}


@egov_router.post("/contracts/{contract_id}/investigate")
def open_investigation(
    contract_id: str,
    payload: InvestigateIn,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("auditor")),
) -> dict[str, Any]:
    if db.get(Contract, contract_id) is None:
        raise HTTPException(status_code=404, detail="Contract not found")
    inv_id = f"AUDIT-{uuid.uuid4().hex[:10].upper()}"
    db.add(
        Investigation(
            investigation_id=inv_id,
            contract_id=contract_id,
            auditor_id=user.user_id,
            status=payload.status,
            observations=payload.observations,
            requested_docs=payload.requested_docs,
            outcome=payload.outcome,
        )
    )
    log_audit_event(db, user.user_id, user.role, "investigation.recorded", "investigation", inv_id)
    db.commit()
    return {"investigation_id": inv_id, "status": payload.status}


@egov_router.get("/contracts/{contract_id}/ask")
def ask_ai_about_contract(
    contract_id: str,
    q: str = "Why has this contract been flagged?",
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("dept_officer", "auditor", "admin")),
) -> dict[str, Any]:
    c = db.get(Contract, contract_id)
    if c is None:
        raise HTTPException(status_code=404, detail="Contract not found")
    flags = db.query(FlagRecord).filter_by(contract_id=contract_id).all()
    rs = db.query(RiskScore).filter_by(contract_id=contract_id, version="rules-v1").first()
    active = [f for f in flags if f.flag_type != "cannot_assess"]
    modules = sorted({f.module for f in active})
    return {
        "contract_id": contract_id,
        "question": q,
        "risk_score": rs.score if rs else 0.0,
        "modules_triggered": modules,
        "answer": " ".join(f"[{f.module}] {f.explanation}" for f in active) + f" {DISCLAIMER}",
        "referenced_flags": [{"module": f.module, "flag_type": f.flag_type, "evidence": f.evidence} for f in active],
    }


VALID_INVESTIGATION_STATUSES = {
    "open",
    "under_review",
    "evidence_requested",
    "evidence_received",
    "escalated",
    "closed_no_finding",
    "closed_findings_recorded",
}


class InvestigateUpdateIn(BaseModel):
    status: str
    observations: Optional[str] = None
    requested_docs: Optional[list[str]] = None
    outcome: Optional[str] = None


class LocationVerifyIn(BaseModel):
    lat: Optional[float] = None
    lon: Optional[float] = None
    accuracy_m: Optional[float] = None
    permission_denied: bool = False


class SatelliteSceneIn(BaseModel):
    provider: str = "Sentinel-2"
    acquisition_date: date
    resolution_m: float = Field(default=10.0, gt=0)
    cloud_cover_pct: float = Field(default=5.0, ge=0, le=100)
    crs: str = "EPSG:4326"
    is_baseline: bool = False
    is_synthetic_fixture: bool = False
    ndvi_mean: Optional[float] = None
    change_detected: bool = False
    change_summary: Optional[str] = None
    image_ref: Optional[str] = None


class PublicComplaintIn(BaseModel):
    project_id: Optional[str] = None
    category: str
    description: str = Field(..., min_length=5)
    district: Optional[str] = None


@egov_router.get("/investigations")
def list_investigations(
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("auditor", "admin", "dept_officer")),
) -> list[dict[str, Any]]:
    rows = db.query(Investigation).order_by(Investigation.created_at.desc()).all()
    return [
        {
            "investigation_id": r.investigation_id,
            "contract_id": r.contract_id,
            "auditor_id": r.auditor_id,
            "status": r.status,
            "observations": r.observations,
            "requested_docs": r.requested_docs,
            "outcome": r.outcome,
            "created_at": r.created_at.isoformat() if r.created_at else None,
        }
        for r in rows
    ]


@egov_router.patch("/investigations/{investigation_id}")
def update_investigation(
    investigation_id: str,
    payload: InvestigateUpdateIn,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("auditor", "admin")),
) -> dict[str, Any]:
    inv = db.get(Investigation, investigation_id)
    if inv is None:
        raise HTTPException(status_code=404, detail="Investigation not found")
    if payload.status not in VALID_INVESTIGATION_STATUSES:
        raise HTTPException(status_code=400, detail="Invalid investigation status")
    inv.status = payload.status
    if payload.observations is not None:
        inv.observations = f"{inv.observations}\n[UPDATE] {payload.observations}".strip()
    if payload.requested_docs is not None:
        inv.requested_docs = payload.requested_docs
    if payload.outcome is not None:
        inv.outcome = payload.outcome
    log_audit_event(db, user.user_id, user.role, "investigation.updated", "investigation", investigation_id, {"status": payload.status})
    db.commit()
    return {"investigation_id": investigation_id, "status": inv.status, "outcome": inv.outcome}


@egov_router.get("/audit-intelligence/dashboard")
def audit_intelligence_dashboard(
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("auditor", "admin", "dept_officer")),
) -> dict[str, Any]:
    projects = db.query(EgovProject).all()
    contracts = db.query(Contract).all()
    tenders = db.query(Tender).all()
    bids = db.query(Bid).all()
    payments = db.query(Payment).all()
    flags = db.query(FlagRecord).filter(FlagRecord.flag_type != "cannot_assess").all()
    scores = db.query(RiskScore).filter_by(version="rules-v1").all()
    investigations = db.query(Investigation).all()

    high = sum(1 for s in scores if s.score >= 50)
    med = sum(1 for s in scores if 20 <= s.score < 50)
    low = sum(1 for s in scores if s.score < 20)

    return {
        "total_projects": len(projects),
        "active_projects": sum(1 for p in projects if p.status in ("approved", "tender_published", "under_evaluation", "awarded", "under_construction")),
        "completed_projects": sum(1 for p in projects if p.status == "completed"),
        "total_tenders": len(tenders),
        "total_bids": len(bids),
        "total_contracts": len(contracts),
        "total_contract_value": round(sum((c.awarded_cost or c.estimated_cost) for c in contracts), 2),
        "total_payments": round(sum(p.amount for p in payments), 2),
        "payment_anomaly_contracts": len({f.contract_id for f in flags if f.module == "payments"}),
        "construction_discrepancy_contracts": len({f.contract_id for f in flags if f.module in ("construction", "satellite")}),
        "high_risk_count": high,
        "medium_risk_count": med,
        "low_risk_count": low,
        "open_investigations": sum(1 for i in investigations if i.status not in ("closed_no_finding", "closed_findings_recorded")),
        "recent_anomalies": [
            {
                "contract_id": f.contract_id,
                "module": f.module,
                "flag_type": f.flag_type,
                "score": f.score_contribution,
                "explanation": f.explanation,
            }
            for f in flags[-10:]
        ],
    }


@egov_router.get("/audit-intelligence/payments")
def audit_intelligence_payments(
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("auditor", "admin", "dept_officer")),
) -> list[dict[str, Any]]:
    flags = db.query(FlagRecord).filter(FlagRecord.module == "payments", FlagRecord.flag_type != "cannot_assess").all()
    return [
        {
            "contract_id": f.contract_id,
            "rule": f.flag_type,
            "severity": "high" if f.score_contribution >= 15 else "medium",
            "score": f.score_contribution,
            "evidence": f.evidence,
            "explanation": f.explanation,
            "recommended_action": "Verify measurement certificate and running-account bill before further disbursement.",
        }
        for f in flags
    ]


@egov_router.get("/audit-intelligence/construction")
def audit_intelligence_construction(
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("auditor", "admin", "dept_officer", "site_engineer")),
) -> list[dict[str, Any]]:
    contracts = db.query(Contract).all()
    out = []
    for c in contracts:
        inspections = db.query(SiteInspection).filter_by(contract_id=c.contract_id).all()
        reports = db.query(InspectionReport).filter_by(contract_id=c.contract_id).all()
        photos = db.query(SitePhotograph).filter_by(contract_id=c.contract_id).all()
        discrepancies = []
        for ins in inspections:
            if abs(ins.reported_progress_pct - ins.verified_progress_pct) >= 15.0:
                discrepancies.append(f"Reported {ins.reported_progress_pct}% vs verified {ins.verified_progress_pct}%")
        for rep in reports:
            if abs(rep.reported_progress - rep.verified_progress) >= 15.0:
                discrepancies.append(f"Reported {rep.reported_progress}% vs verified {rep.verified_progress}%")
        if inspections or reports or photos:
            out.append(
                {
                    "contract_id": c.contract_id,
                    "road_name": c.road_name,
                    "physical_progress_pct": c.physical_progress_pct,
                    "financial_progress_pct": c.financial_progress_pct,
                    "inspection_count": len(inspections) + len(reports),
                    "photo_count": len(photos),
                    "discrepancies": discrepancies,
                    "status": "REPORTED PROGRESS DIFFERS FROM AVAILABLE EVIDENCE" if discrepancies else "consistent",
                }
            )
    return out


@egov_router.get("/audit-intelligence/evidence")
def audit_intelligence_evidence(
    project_id: Optional[str] = None,
    contract_id: Optional[str] = None,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("auditor", "admin", "dept_officer")),
) -> dict[str, Any]:
    docs = db.query(ManagedDocument)
    photos = db.query(SitePhotograph)
    scenes = db.query(SatelliteScene)
    if project_id:
        docs = docs.filter(ManagedDocument.entity_id == project_id)
        photos = photos.filter(SitePhotograph.project_id == project_id)
        scenes = scenes.filter(SatelliteScene.project_id == project_id)
    if contract_id:
        photos = photos.filter(SitePhotograph.contract_id == contract_id)
    return {
        "documents": [
            {"doc_id": d.doc_id, "entity_type": d.entity_type, "entity_id": d.entity_id, "filename": d.filename, "sha256": d.sha256_hash, "verification_status": d.verification_status}
            for d in docs.limit(100).all()
        ],
        "site_photographs": [
            {"photo_id": p.photo_id, "project_id": p.project_id, "capture_method": p.capture_method, "location_status": p.location_status, "sha256": p.sha256_hash, "device_captured_at": p.device_captured_at.isoformat() if p.device_captured_at else None}
            for p in photos.limit(100).all()
        ],
        "satellite_scenes": [
            {"scene_id": s.scene_id, "project_id": s.project_id, "provider": s.provider, "acquisition_date": s.acquisition_date.isoformat(), "quality_status": s.quality_status, "is_synthetic_fixture": s.is_synthetic_fixture}
            for s in scenes.limit(100).all()
        ],
    }


def _parse_wkt_points(wkt: str) -> list[tuple[float, float]]:
    inner = wkt.strip()
    if "(" in inner and ")" in inner:
        inner = inner[inner.index("(") + 1 : inner.rindex(")")]
    pts: list[tuple[float, float]] = []
    for part in inner.split(","):
        coords = part.strip().split()
        if len(coords) >= 2:
            try:
                lon, lat = float(coords[0]), float(coords[1])
                pts.append((lat, lon))
            except ValueError:
                continue
    return pts


def _corridor_distance_m(db: Session, project_id: str, lat: Optional[float], lon: Optional[float]) -> Optional[float]:
    if lat is None or lon is None:
        return None
    proj = db.get(EgovProject, project_id)
    contract_id = proj.contract_id if proj and proj.contract_id else f"CNT-{project_id}"
    geom = db.get(RoadGeometry, contract_id) or db.get(RoadGeometry, project_id)
    if geom is None:
        return None
    pts = _parse_wkt_points(geom.geom)
    if not pts:
        return None
    return round(min(haversine_m(lat, lon, p_lat, p_lon) for p_lat, p_lon in pts), 2)


@egov_router.post("/projects/{project_id}/location/verify")
def verify_project_location(
    project_id: str,
    payload: LocationVerifyIn,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    if payload.permission_denied:
        status_str = "LOCATION_PERMISSION_DENIED"
        dist = None
    elif payload.accuracy_m is not None and payload.accuracy_m > 100.0:
        status_str = "LOCATION_ACCURACY_INSUFFICIENT"
        dist = None
    elif payload.lat is None or payload.lon is None:
        status_str = "LOCATION_ACCURACY_INSUFFICIENT"
        dist = None
    else:
        dist = _corridor_distance_m(db, project_id, payload.lat, payload.lon)
        if dist is None:
            status_str = "PROJECT_GEOMETRY_UNAVAILABLE"
        elif dist <= 1000.0:
            status_str = "LOCATION_MATCHED"
        else:
            status_str = "LOCATION_OUTSIDE_PROJECT_AREA"

    vid = f"LOC-{uuid.uuid4().hex[:10].upper()}"
    db.add(
        LocationVerification(
            verification_id=vid,
            project_id=project_id,
            user_id=user.user_id,
            lat=payload.lat,
            lon=payload.lon,
            accuracy_m=payload.accuracy_m,
            distance_m=dist,
            result_status=status_str,
        )
    )
    db.commit()
    return {"verification_id": vid, "project_id": project_id, "result_status": status_str, "distance_m": dist}


@egov_router.post("/projects/{project_id}/photos/capture-session")
def create_photo_capture_session(
    project_id: str,
    user: User = Depends(require_roles("site_engineer", "contractor", "dept_officer", "admin")),
) -> dict[str, str]:
    return {"capture_token": issue_capture_token(user.user_id, project_id)}


@egov_router.post("/projects/{project_id}/photos/capture")
def capture_site_photograph(
    project_id: str,
    capture_method: str = Form(default="file_upload"),
    capture_token: Optional[str] = Form(default=None),
    lat: Optional[float] = Form(default=None),
    lon: Optional[float] = Form(default=None),
    gps_accuracy_m: Optional[float] = Form(default=None),
    milestone_id: Optional[str] = Form(default=None),
    device_captured_at: Optional[str] = Form(default=None),
    notes: str = Form(default=""),
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("site_engineer", "contractor", "dept_officer", "admin")),
) -> dict[str, Any]:
    ext = Path(file.filename or "").suffix.lower()
    if ext not in {".jpg", ".jpeg", ".png"}:
        raise HTTPException(status_code=400, detail="Only JPG, JPEG, and PNG site photographs are allowed")
    content = file.file.read()
    if len(content) > 25 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="Photograph exceeds 25 MB limit")
    if not _valid_magic_bytes(ext, content):
        raise HTTPException(status_code=400, detail="Photograph content does not match declared image signature")

    sha = hashlib.sha256(content).hexdigest()
    dup = db.query(SitePhotograph).filter_by(sha256_hash=sha).first()
    dist = _corridor_distance_m(db, project_id, lat, lon)
    if lat is None or lon is None:
        loc_status = "LOCATION_PERMISSION_DENIED"
    elif gps_accuracy_m is not None and gps_accuracy_m > 100.0:
        loc_status = "LOCATION_ACCURACY_INSUFFICIENT"
    elif dist is None:
        loc_status = "PROJECT_GEOMETRY_UNAVAILABLE"
    elif dist <= 1000.0:
        loc_status = "LOCATION_MATCHED"
    else:
        loc_status = "LOCATION_OUTSIDE_PROJECT_AREA"

    dev_dt = None
    if device_captured_at:
        try:
            dev_dt = datetime.fromisoformat(device_captured_at.replace("Z", "+00:00"))
        except ValueError:
            dev_dt = None

    photo_dir = get_settings().processed_data_dir / "site_photos"
    photo_dir.mkdir(parents=True, exist_ok=True)
    photo_id = f"PHT-{uuid.uuid4().hex[:10].upper()}"
    out_path = photo_dir / f"{photo_id}{ext}"
    out_path.write_bytes(content)

    proj = db.get(EgovProject, project_id)
    effective_method = capture_method
    if capture_method == "live_camera" and not (capture_token and verify_capture_token(capture_token, user.user_id, project_id)):
        effective_method = "file_upload"
        ver_status = "duplicate_flagged" if dup else "unverified_capture_claim"
    else:
        ver_status = "duplicate_flagged" if dup else ("uploaded_evidence" if effective_method == "file_upload" else "verified_capture")
    db.add(
        SitePhotograph(
            photo_id=photo_id,
            project_id=project_id,
            contract_id=proj.contract_id if proj else f"CNT-{project_id}",
            milestone_id=milestone_id,
            user_id=user.user_id,
            org_id=user.org_id,
            lat=lat,
            lon=lon,
            gps_accuracy_m=gps_accuracy_m,
            corridor_distance_m=dist,
            location_status=loc_status,
            device_captured_at=dev_dt,
            capture_method=effective_method,
            sha256_hash=sha,
            duplicate_of_photo_id=dup.photo_id if dup else None,
            filename=Path(file.filename or f"{photo_id}{ext}").name,
            mime_type=file.content_type or "image/jpeg",
            size_bytes=len(content),
            storage_path=str(out_path),
            verification_status=ver_status,
            notes=notes,
        )
    )
    log_audit_event(db, user.user_id, user.role, "photo.captured", "site_photograph", photo_id, {"location_status": loc_status, "duplicate_of": dup.photo_id if dup else None})
    db.commit()
    return {
        "photo_id": photo_id,
        "sha256": sha,
        "capture_method": effective_method,
        "location_status": loc_status,
        "distance_m": dist,
        "duplicate_of_photo_id": dup.photo_id if dup else None,
        "verification_status": ver_status,
    }


@egov_router.post("/projects/{project_id}/satellite/scenes")
def register_satellite_scene(
    project_id: str,
    payload: SatelliteSceneIn,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("dept_officer", "auditor", "admin")),
) -> dict[str, Any]:
    existing_latest = (
        db.query(SatelliteScene)
        .filter_by(project_id=project_id)
        .order_by(SatelliteScene.acquisition_date.desc())
        .first()
    )
    if not payload.is_baseline and existing_latest and payload.acquisition_date < existing_latest.acquisition_date:
        raise HTTPException(status_code=400, detail="Older satellite scene cannot be registered as latest")

    quality = "suitable"
    if payload.resolution_m > 30.0:
        quality = "INSUFFICIENT_SATELLITE_RESOLUTION"
    elif payload.cloud_cover_pct > 40.0:
        quality = "CLOUDY_WARNING"

    sid = f"SAT-{uuid.uuid4().hex[:10].upper()}"
    db.add(
        SatelliteScene(
            scene_id=sid,
            project_id=project_id,
            provider=payload.provider,
            acquisition_date=payload.acquisition_date,
            resolution_m=payload.resolution_m,
            cloud_cover_pct=payload.cloud_cover_pct,
            crs=payload.crs,
            quality_status=quality,
            is_baseline=payload.is_baseline,
            is_synthetic_fixture=payload.is_synthetic_fixture,
            ndvi_mean=payload.ndvi_mean,
            change_detected=payload.change_detected,
            change_summary=payload.change_summary,
            image_ref=payload.image_ref,
        )
    )
    log_audit_event(db, user.user_id, user.role, "satellite.scene_registered", "satellite_scene", sid)
    db.commit()
    return {"scene_id": sid, "quality_status": quality, "acquisition_date": payload.acquisition_date.isoformat()}


@egov_router.get("/satellite/health")
def satellite_provider_health(
    user: User = Depends(require_roles("dept_officer", "auditor", "admin", "site_engineer")),
) -> dict[str, Any]:
    from project_watch.detect.satellite import check_gee_health

    return check_gee_health()


@egov_router.post("/projects/{project_id}/satellite/fetch-latest")
def fetch_latest_project_satellite(
    project_id: str,
    is_baseline: bool = False,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles("dept_officer", "auditor", "admin")),
) -> dict[str, Any]:
    from project_watch.detect.satellite import fetch_latest_gee_scene

    try:
        result = fetch_latest_gee_scene(db, project_id, is_baseline=is_baseline)
    except Exception as exc:
        log_audit_event(db, user.user_id, user.role, "satellite.fetch_failed", "project", project_id, {"error": str(exc)})
        db.commit()
        raise HTTPException(status_code=503, detail=f"Satellite provider error: {exc}")

    if result.get("status") in ("CREDENTIALS_MISSING", "PACKAGE_MISSING", "AUTH_FAILED"):
        raise HTTPException(status_code=503, detail=result.get("detail", "GEE provider unavailable"))
    log_audit_event(db, user.user_id, user.role, "satellite.fetch_latest", "project", project_id, {"status": result.get("status"), "scene_id": result.get("scene_id")})
    db.commit()
    return result


@egov_router.get("/projects/{project_id}/satellite/scenes")
def list_project_satellite_scenes(
    project_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> list[dict[str, Any]]:
    scenes = db.query(SatelliteScene).filter_by(project_id=project_id).order_by(SatelliteScene.acquisition_date.asc()).all()
    return [
        {
            "scene_id": s.scene_id,
            "project_id": s.project_id,
            "provider": s.provider,
            "acquisition_date": s.acquisition_date.isoformat(),
            "resolution_m": s.resolution_m,
            "cloud_cover_pct": s.cloud_cover_pct,
            "crs": s.crs,
            "quality_status": s.quality_status,
            "is_baseline": s.is_baseline,
            "is_synthetic_fixture": s.is_synthetic_fixture,
            "ndvi_mean": s.ndvi_mean,
            "change_detected": s.change_detected,
            "change_summary": s.change_summary,
        }
        for s in scenes
    ]


@egov_router.get("/projects/{project_id}/satellite/compare")
def compare_project_satellite_scenes(
    project_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    scenes = db.query(SatelliteScene).filter_by(project_id=project_id).order_by(SatelliteScene.acquisition_date.asc()).all()
    if len(scenes) < 2:
        return {
            "project_id": project_id,
            "status": "NO SUITABLE SATELLITE IMAGERY AVAILABLE" if not scenes else "BASELINE_ONLY",
            "scene_count": len(scenes),
        }
    baseline = next((s for s in scenes if s.is_baseline), scenes[0])
    latest = scenes[-1]
    ndvi_delta = (
        round(latest.ndvi_mean - baseline.ndvi_mean, 4)
        if (latest.ndvi_mean is not None and baseline.ndvi_mean is not None)
        else None
    )
    return {
        "project_id": project_id,
        "status": "COMPARED",
        "previous_image_date": baseline.acquisition_date.isoformat(),
        "latest_image_date": latest.acquisition_date.isoformat(),
        "provider": latest.provider,
        "scene_ids": [baseline.scene_id, latest.scene_id],
        "ndvi_delta": ndvi_delta,
        "change_detected": latest.change_detected,
        "change_category": "earthwork_or_surface_change" if latest.change_detected else "limited_visible_change",
        "methodology": "Sentinel-2 road-corridor vs control-ring NDVI/brightness differencing",
        "limitations": "Optical imagery is affected by cloud cover, tree canopy, revisit intervals, and 10m spatial resolution; non-detection is not proof of non-construction.",
    }


@egov_router.get("/projects/{project_id}/verification-timeline")
def get_project_verification_timeline(
    project_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict[str, Any]:
    proj = db.get(EgovProject, project_id)
    contract_id = proj.contract_id if proj and proj.contract_id else f"CNT-{project_id}"
    scenes = db.query(SatelliteScene).filter_by(project_id=project_id).order_by(SatelliteScene.acquisition_date.asc()).all()
    photos = db.query(SitePhotograph).filter_by(project_id=project_id).order_by(SitePhotograph.server_received_at.asc()).all()
    inspections = db.query(SiteInspection).filter_by(contract_id=contract_id).order_by(SiteInspection.inspected_at.asc()).all()

    discrepancy_alerts = []
    for ins in inspections:
        if abs(ins.reported_progress_pct - ins.verified_progress_pct) >= 15.0:
            discrepancy_alerts.append(
                {
                    "flag": "REPORTED PROGRESS DIFFERS FROM AVAILABLE EVIDENCE",
                    "reported_progress_pct": ins.reported_progress_pct,
                    "verified_progress_pct": ins.verified_progress_pct,
                    "inspection_id": ins.inspection_id,
                }
            )

    baseline = next((s for s in scenes if s.is_baseline), scenes[0] if scenes else None)
    latest = scenes[-1] if scenes else None
    return {
        "project_id": project_id,
        "baseline_status": "AVAILABLE" if baseline else "SATELLITE BASELINE PENDING",
        "baseline_scene": {
            "scene_id": baseline.scene_id,
            "provider": baseline.provider,
            "acquisition_date": baseline.acquisition_date.isoformat(),
            "cloud_cover_pct": baseline.cloud_cover_pct,
            "resolution_m": baseline.resolution_m,
            "quality_status": baseline.quality_status,
            "is_synthetic_fixture": baseline.is_synthetic_fixture,
        } if baseline else None,
        "latest_scene": {
            "scene_id": latest.scene_id,
            "provider": latest.provider,
            "acquisition_date": latest.acquisition_date.isoformat(),
            "cloud_cover_pct": latest.cloud_cover_pct,
            "resolution_m": latest.resolution_m,
            "quality_status": latest.quality_status,
            "change_detected": latest.change_detected,
            "change_summary": latest.change_summary,
            "is_synthetic_fixture": latest.is_synthetic_fixture,
        } if latest else None,
        "site_photographs": [
            {
                "photo_id": p.photo_id,
                "capture_method": p.capture_method,
                "lat": p.lat,
                "lon": p.lon,
                "location_status": p.location_status,
                "device_captured_at": p.device_captured_at.isoformat() if p.device_captured_at else None,
                "server_received_at": p.server_received_at.isoformat() if p.server_received_at else None,
                "verification_status": p.verification_status,
            }
            for p in photos
        ],
        "inspections": [
            {
                "inspection_id": i.inspection_id,
                "reported_progress_pct": i.reported_progress_pct,
                "verified_progress_pct": i.verified_progress_pct,
                "inspected_at": i.inspected_at.isoformat() if i.inspected_at else None,
            }
            for i in inspections
        ],
        "discrepancy_alerts": discrepancy_alerts,
    }


@public_router.get("/projects")
def public_projects_overview(
    q: Optional[str] = None,
    district: Optional[str] = None,
    department: Optional[str] = None,
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    """Public disclosure portal: excludes confidential bids, PAN, bank accounts, and internal audit alerts."""
    query = db.query(EgovProject).filter(
        EgovProject.status.in_(["approved", "tender_published", "under_evaluation", "awarded", "under_construction", "completed"])
    )
    if district:
        query = query.filter(EgovProject.district.ilike(f"%{district}%"))
    if department:
        query = query.filter(EgovProject.department.ilike(f"%{department}%"))
    projects = query.all()
    if q:
        ql = q.lower()
        projects = [p for p in projects if ql in p.project_id.lower() or ql in p.name.lower() or ql in p.district.lower()]

    out = []
    for p in projects:
        contract = db.get(Contract, p.contract_id) if p.contract_id else None
        out.append(
            {
                "project_id": p.project_id,
                "name": p.name,
                "department": p.department,
                "district": p.district,
                "state": p.state,
                "road_length_km": p.road_length_km,
                "approved_budget": p.approved_budget,
                "status": p.status,
                "awarded_cost": contract.awarded_cost if contract else None,
                "verified_progress_pct": contract.physical_progress_pct if contract else 0.0,
            }
        )
    return out


@public_router.get("/projects/{project_id}")
def public_project_detail(project_id: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    p = db.get(EgovProject, project_id)
    if p is None or p.status == "draft":
        raise HTTPException(status_code=404, detail="Public project not found")
    contract = db.get(Contract, p.contract_id) if p.contract_id else None
    comp = db.get(Company, contract.contractor_company_id) if (contract and contract.contractor_company_id) else None
    payments = db.query(Payment).filter_by(contract_id=contract.contract_id).all() if contract else []
    scenes = db.query(SatelliteScene).filter_by(project_id=project_id).order_by(SatelliteScene.acquisition_date.asc()).all()
    return {
        "project_id": p.project_id,
        "name": p.name,
        "department": p.department,
        "district": p.district,
        "state": p.state,
        "road_length_km": p.road_length_km,
        "approved_budget": p.approved_budget,
        "status": p.status,
        "awarded_contractor_name": comp.name if comp else None,
        "awarded_cost": contract.awarded_cost if contract else None,
        "verified_progress_pct": contract.physical_progress_pct if contract else 0.0,
        "total_paid_amount": round(sum(pay.amount for pay in payments), 2),
        "satellite_comparisons": [
            {"scene_id": s.scene_id, "provider": s.provider, "acquisition_date": s.acquisition_date.isoformat(), "is_synthetic_fixture": s.is_synthetic_fixture}
            for s in scenes
        ],
    }


@public_router.post("/complaints")
def submit_public_complaint(payload: PublicComplaintIn, db: Session = Depends(get_db)) -> dict[str, str]:
    ref = f"CMP-{uuid.uuid4().hex[:10].upper()}"
    db.add(
        PublicComplaint(
            reference_no=ref,
            project_id=payload.project_id,
            category=payload.category,
            description=payload.description,
            district=payload.district,
            status="received",
        )
    )
    db.commit()
    return {"reference_no": ref, "status": "received"}


@public_router.get("/complaints/{reference_no}")
def track_public_complaint(reference_no: str, db: Session = Depends(get_db)) -> dict[str, Any]:
    row = db.get(PublicComplaint, reference_no)
    if row is None:
        raise HTTPException(status_code=404, detail="Complaint reference not found")
    return {
        "reference_no": row.reference_no,
        "project_id": row.project_id,
        "category": row.category,
        "status": row.status,
        "public_response": row.public_response,
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }
