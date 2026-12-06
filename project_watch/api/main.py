"""FastAPI application for Project Watch (Phase 8)."""

import csv
import datetime as dt
import io
import os
import uuid
from collections import Counter
from pathlib import Path
from typing import Optional

from fastapi import Depends, FastAPI, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from sqlalchemy.orm import Session

from project_watch.api.auth import require_roles
from project_watch.api.routers.egov import admin_router, auth_router, egov_router, public_router
from project_watch.api.schemas import (
    AuditTrailOut,
    BidOut,
    CompanyDetailOut,
    ContractDetailOut,
    ContractListItem,
    FlagOut,
    ObservationOut,
    PaymentOut,
    ReviewIn,
    ReviewOut,
    RuleConfigOut,
    RuleConfigPatch,
    SatelliteOut,
    StatsOut,
    ThumbsOut,
)
from project_watch.config.settings import get_settings
from project_watch.core.exif import extract_gps
from project_watch.core.geo import geometry_centroid, haversine_m, nearest_contract_by_coords
from project_watch.db.models import (
    BankAccount,
    Bid,
    Company,
    CompanyDirector,
    Contract,
    ContractReview,
    DataAccessLog,
    Director,
    FlagRecord,
    Observation,
    Payment,
    RiskScore,
    RoadGeometry,
    RuleConfig,
    SatelliteResult,
)
from project_watch.db.models_egov import InspectionReport, Invoice, Investigation, SiteInspection
from project_watch.db.session import get_db
from project_watch.detect.network import export_contract_subgraph_html
from project_watch.score.explain import DISCLAIMER, explain_contract_flags
from project_watch.score.synthesizer import CrossModuleSynthesizer

app = FastAPI(
    title="Project Watch API",
    description="AI-powered public procurement monitoring for PMGSY rural road contracts.",
    version="0.1.0",
)

_settings = get_settings()
_raw_origins = [o.strip() for o in _settings.cors_origins.split(",") if o.strip()]
if _settings.app_env.lower() == "production":
    _cors_origins = [
        o for o in _raw_origins if "localhost" not in o and "127.0.0.1" not in o
    ]
else:
    _cors_origins = _raw_origins

app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)


from project_watch.api.rate_limit import check_rate_limit, reset_rate_limiter


@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    import os
    import uuid
    from fastapi.responses import JSONResponse

    req_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex[:12]
    max_reqs = int(os.getenv("RATE_LIMIT_MAX_REQUESTS", "300"))
    client_ip = request.client.host if request.client else "unknown"
    is_auth = request.url.path.startswith("/auth/")
    allowed, reason = check_rate_limit(f"{client_ip}:{'auth' if is_auth else 'api'}", max_reqs, 60, is_auth_endpoint=is_auth)
    if not allowed:
        return JSONResponse(status_code=429, content={"detail": f"Rate limit exceeded ({reason})"}, headers={"X-Request-ID": req_id})

    resp = await call_next(request)
    resp.headers["X-Request-ID"] = req_id
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["X-Frame-Options"] = "DENY"
    resp.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    resp.headers["Content-Security-Policy"] = (
        "default-src 'self'; img-src 'self' data: blob:; object-src 'none'"
    )
    return resp

_upload_dir = get_settings().upload_dir
_upload_dir.mkdir(parents=True, exist_ok=True)
app.mount("/uploads", StaticFiles(directory=str(_upload_dir)), name="uploads")

app.include_router(auth_router)
app.include_router(egov_router)
app.include_router(admin_router)
app.include_router(public_router)


@app.get("/")
def root() -> dict[str, str]:
    return {
        "service": "Project Watch API",
        "docs": "/docs",
        "health": "/health",
        "contracts": "/contracts",
        "stats": "/stats",
        "frontend": "http://localhost:5173",
    }


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/ready")
def readiness(db: Session = Depends(get_db)) -> Response:
    """Readiness probe checking database and optional Redis connectivity."""
    import json
    import os
    from sqlalchemy import text

    checks: dict[str, str] = {"database": "ok", "redis": "not_configured"}
    ready = True
    try:
        db.execute(text("SELECT 1"))
    except Exception:
        checks["database"] = "unavailable"
        ready = False

    redis_url = os.getenv("REDIS_URL", get_settings().redis_url)
    if redis_url:
        try:
            import redis

            redis.Redis.from_url(redis_url, socket_connect_timeout=1.5, socket_timeout=1.5).ping()
            checks["redis"] = "ok"
        except Exception:
            checks["redis"] = "unavailable"
            ready = False

    return Response(
        content=json.dumps({"status": "ready" if ready else "degraded", "checks": checks}),
        status_code=200 if ready else 503,
        media_type="application/json",
    )


@app.get("/contracts", response_model=list[ContractListItem])
def list_contracts(
    district: Optional[str] = Query(default=None),
    year: Optional[int] = Query(default=None),
    contractor: Optional[str] = Query(default=None),
    min_score: float = Query(default=0.0, ge=0.0, le=100.0),
    sort: str = Query(default="score_desc"),
    db: Session = Depends(get_db),
) -> list[ContractListItem]:
    """List contracts with optional filtering and sorting."""
    q = db.query(Contract)
    if district:
        q = q.filter(Contract.district == district)
    if contractor:
        q = q.filter(Contract.contractor_company_id == contractor)
    contracts = q.all()

    scores = {
        rs.contract_id: rs
        for rs in db.query(RiskScore).filter(RiskScore.version == "rules-v1").all()
    }
    flag_counts: Counter[str] = Counter()
    for f in db.query(FlagRecord).filter(FlagRecord.flag_type != "cannot_assess").all():
        flag_counts[f.contract_id] += 1

    items: list[ContractListItem] = []
    for c in contracts:
        if year and (not c.tender_date or c.tender_date.year != year):
            continue
        rs = scores.get(c.contract_id)
        sc = rs.score if rs else 0.0
        if sc < min_score:
            continue
        top_f = rs.top_flags[0]["flag_type"] if (rs and rs.top_flags) else None
        items.append(
            ContractListItem(
                contract_id=c.contract_id,
                district=c.district,
                road_name=c.road_name,
                package_no=c.package_no,
                contractor_company_id=c.contractor_company_id,
                tender_date=c.tender_date,
                estimated_cost=c.estimated_cost,
                awarded_cost=c.awarded_cost,
                physical_progress_pct=c.physical_progress_pct,
                financial_progress_pct=c.financial_progress_pct,
                status=c.status,
                score=sc,
                n_flags=flag_counts[c.contract_id],
                top_flag=top_f,
            )
        )

    if sort == "score_asc":
        items.sort(key=lambda x: (x.score, x.contract_id))
    elif sort == "contract_id":
        items.sort(key=lambda x: x.contract_id)
    else:
        items.sort(key=lambda x: (-x.score, x.contract_id))
    return items


@app.get("/contracts/{contract_id}", response_model=ContractDetailOut)
def get_contract_detail(
    contract_id: str,
    db: Session = Depends(get_db),
) -> ContractDetailOut:
    """Return full contract details, bids, payments, flags, satellite results, and explanation."""
    c = db.get(Contract, contract_id)
    if c is None:
        raise HTTPException(status_code=404, detail="Contract not found")

    rs = (
        db.query(RiskScore)
        .filter_by(contract_id=contract_id, version="rules-v1")
        .first()
    )
    bids = (
        db.query(Bid).filter_by(tender_id=c.tender_id).order_by(Bid.rank).all()
        if c.tender_id
        else []
    )
    payments = (
        db.query(Payment).filter_by(contract_id=contract_id).order_by(Payment.paid_at).all()
    )
    flags = db.query(FlagRecord).filter_by(contract_id=contract_id).all()
    sat_rows = db.query(SatelliteResult).filter_by(contract_id=contract_id).all()
    review = (
        db.query(ContractReview)
        .filter_by(contract_id=contract_id)
        .order_by(ContractReview.id.desc())
        .first()
    )

    explanation = explain_contract_flags(contract_id, flags)
    top_f = rs.top_flags[0]["flag_type"] if (rs and rs.top_flags) else None

    return ContractDetailOut(
        contract=ContractListItem(
            contract_id=c.contract_id,
            district=c.district,
            road_name=c.road_name,
            package_no=c.package_no,
            contractor_company_id=c.contractor_company_id,
            tender_date=c.tender_date,
            estimated_cost=c.estimated_cost,
            awarded_cost=c.awarded_cost,
            physical_progress_pct=c.physical_progress_pct,
            financial_progress_pct=c.financial_progress_pct,
            status=c.status,
            score=rs.score if rs else 0.0,
            n_flags=sum(1 for f in flags if f.flag_type != "cannot_assess"),
            top_flag=top_f,
        ),
        bids=[
            BidOut(
                bid_id=b.bid_id,
                company_id=b.company_id,
                bid_amount=b.bid_amount,
                rank=b.rank,
                is_winner=b.is_winner,
            )
            for b in bids
        ],
        payments=[
            PaymentOut(
                payment_id=p.payment_id,
                paid_at=p.paid_at,
                amount=p.amount,
                cumulative_pct=p.cumulative_pct,
                milestone=p.milestone,
                bill_ref=p.bill_ref,
            )
            for p in payments
        ],
        flags=[
            FlagOut(
                module=f.module,
                flag_type=f.flag_type,
                severity=f.severity,
                score_contribution=f.score_contribution,
                evidence=f.evidence,
                explanation=f.explanation,
            )
            for f in flags
        ],
        satellite_results=[
            SatelliteOut(
                window_before=s.window_before,
                window_after=s.window_after,
                ndvi_change=s.ndvi_change,
                brightness_change=s.brightness_change,
                control_ndvi_change=s.control_ndvi_change,
                result=s.result,
                cloud_pct=s.cloud_pct,
                image_dates=s.image_dates,
            )
            for s in sat_rows
        ],
        explanation=explanation,
        latest_review=ReviewOut(
            contract_id=review.contract_id,
            status=review.status,
            note=review.note,
            reviewer=review.reviewer,
            updated_at=review.updated_at,
        )
        if review
        else None,
    )


@app.get("/contracts/{contract_id}/graph", response_class=HTMLResponse)
def get_contract_graph(contract_id: str, db: Session = Depends(get_db)) -> HTMLResponse:
    """Return interactive pyvis HTML subgraph for the contract's bidders."""
    if db.get(Contract, contract_id) is None:
        raise HTTPException(status_code=404, detail="Contract not found")
    html_path = export_contract_subgraph_html(db, contract_id)
    return HTMLResponse(content=html_path.read_text(encoding="utf-8"))


@app.get("/contracts/{contract_id}/thumbs", response_model=ThumbsOut)
def get_contract_thumbs(contract_id: str, db: Session = Depends(get_db)) -> ThumbsOut:
    """Return before/after satellite thumbnail paths for a contract."""
    if db.get(Contract, contract_id) is None:
        raise HTTPException(status_code=404, detail="Contract not found")
    tdir = get_settings().processed_data_dir / "thumbs" / contract_id
    before = tdir / "before.png"
    after = tdir / "after.png"
    return ThumbsOut(
        contract_id=contract_id,
        before_path=str(before) if before.exists() else None,
        after_path=str(after) if after.exists() else None,
    )


@app.get("/companies/{company_id}", response_model=CompanyDetailOut)
def get_company_detail(
    company_id: str,
    viewer: str = Query(default="api_auditor"),
    db: Session = Depends(get_db),
) -> CompanyDetailOut:
    """Return company details and log the view to `data_access_log`."""
    comp = db.get(Company, company_id)
    if comp is None:
        raise HTTPException(status_code=404, detail="Company not found")

    db.add(DataAccessLog(user=viewer, entity_type="company", entity_id=company_id))
    db.commit()

    dir_links = db.query(CompanyDirector).filter_by(company_id=company_id).all()
    directors = []
    for link in dir_links:
        d = db.get(Director, link.din)
        if d:
            directors.append({"din": d.din, "name": d.name})

    bank_rows = db.query(BankAccount).filter_by(company_id=company_id).all()
    banks = [
        {"account_hash": b.account_hash, "ifsc": b.ifsc, "note": "synthetic_only"}
        for b in bank_rows
    ]

    return CompanyDetailOut(
        company_id=comp.company_id,
        name=comp.name,
        cin=comp.cin,
        gstin=comp.gstin,
        incorporation_date=comp.incorporation_date,
        registered_address=comp.registered_address,
        phone=comp.phone,
        email=comp.email,
        pan_masked=comp.pan_masked,
        directors=directors,
        bank_accounts_synthetic_only=banks,
    )


@app.get("/stats", response_model=StatsOut)
def get_stats(db: Session = Depends(get_db)) -> StatsOut:
    """Return contract counts by district and flag counts by module."""
    contracts = db.query(Contract).all()
    flags = db.query(FlagRecord).filter(FlagRecord.flag_type != "cannot_assess").all()
    by_district = Counter(c.district for c in contracts)
    by_module = Counter(f.module for f in flags)
    return StatsOut(
        total_contracts=len(contracts),
        total_flags=len(flags),
        by_district=dict(by_district),
        by_module=dict(by_module),
    )


@app.post("/contracts/{contract_id}/review", response_model=ReviewOut)
def post_contract_review(
    contract_id: str,
    payload: ReviewIn,
    db: Session = Depends(get_db),
    user=Depends(require_roles("auditor", "admin")),
) -> ReviewOut:
    """Record an auditor review note and status (open, reviewed, escalated, cleared)."""
    if db.get(Contract, contract_id) is None:
        raise HTTPException(status_code=404, detail="Contract not found")
    rev = ContractReview(
        contract_id=contract_id,
        status=payload.status,
        note=payload.note,
        reviewer=payload.reviewer,
    )
    db.add(rev)
    db.commit()
    db.refresh(rev)
    return ReviewOut(
        contract_id=rev.contract_id,
        status=rev.status,
        note=rev.note,
        reviewer=rev.reviewer,
        updated_at=rev.updated_at,
    )


class AskRequest(BaseModel):
    question: str


@app.post("/contracts/{contract_id}/ask")
def ask_contract_question(
    contract_id: str,
    payload: AskRequest,
    db: Session = Depends(get_db),
    user=Depends(require_roles("dept_officer", "auditor", "admin")),
) -> dict[str, object]:
    """Grounded AI/deterministic Q&A over real DB flags and evidence (Section 6)."""
    c = db.get(Contract, contract_id)
    if c is None:
        raise HTTPException(status_code=404, detail="Contract not found")

    synth = CrossModuleSynthesizer().synthesize(db, contract_id)
    flags = db.query(FlagRecord).filter_by(contract_id=contract_id).all()
    active = [f for f in flags if f.flag_type != "cannot_assess"]
    q_low = payload.question.lower()

    if "relationship" in q_low or "bidder" in q_low or "owner" in q_low:
        subset = [f for f in active if f.module in ("network", "similarity")]
        answer = (
            " ".join(f.explanation for f in subset)
            if subset
            else "No suspicious bidder relationship flags are recorded in the database for this contract."
        )
    elif "invoice" in q_low or "duplicat" in q_low or "payment" in q_low:
        subset = [f for f in active if f.module == "payments"]
        answer = (
            " ".join(f.explanation for f in subset)
            if subset
            else "No payment or duplicate-invoice flags are recorded in the database for this contract."
        )
    elif "progress" in q_low or "construction" in q_low or "verified" in q_low:
        subset = [f for f in active if f.module == "satellite"]
        answer = (
            " ".join(f.explanation for f in subset)
            if subset
            else f"Reported financial progress is {c.financial_progress_pct:.1f}% vs physical progress {c.physical_progress_pct:.1f}%."
        )
    elif "missing" in q_low or "document" in q_low:
        missing = synth["missing_documents"]
        answer = (
            "Missing or requested documents: " + "; ".join(missing)
            if missing
            else "No missing-document flags are currently recorded."
        )
    elif "first" in q_low or "recommend" in q_low:
        answer = " ".join(synth["recommended_actions"])
    else:
        answer = str(synth["narrative"])

    if not answer.endswith(DISCLAIMER):
        answer = f"{answer.rstrip()} {DISCLAIMER}"

    return {
        "answer": answer,
        "contract_id": contract_id,
        "risk_level": synth["risk_level"],
        "supporting_flags": [
            {"module": f.module, "flag_type": f.flag_type, "severity": f.severity, "explanation": f.explanation}
            for f in active
        ],
        "evidence_references": [
            {"module": f.module, "flag_type": f.flag_type, "evidence": f.evidence}
            for f in active
        ],
        "missing_documents": synth["missing_documents"],
        "confidence_or_limitations": "Grounded strictly in persisted database records; no unverified external claims.",
        "disclaimer": DISCLAIMER,
    }


@app.get("/export/{contract_id}.pdf")
def export_contract_pdf(contract_id: str, db: Session = Depends(get_db)) -> Response:
    """Generate a 12-section multi-page PDF audit case file using ReportLab Platypus."""
    c = db.get(Contract, contract_id)
    if c is None:
        raise HTTPException(status_code=404, detail="Contract not found")

    rs = db.query(RiskScore).filter_by(contract_id=contract_id, version="rules-v1").first()
    flags = db.query(FlagRecord).filter_by(contract_id=contract_id).all()
    bids = db.query(Bid).filter_by(tender_id=c.tender_id).order_by(Bid.rank).all() if c.tender_id else []
    payments = db.query(Payment).filter_by(contract_id=contract_id).order_by(Payment.paid_at).all()
    invoices = db.query(Invoice).filter_by(contract_id=contract_id).all()
    inspections = db.query(SiteInspection).filter_by(contract_id=contract_id).all()
    reports = db.query(InspectionReport).filter_by(contract_id=contract_id).all()
    review = db.query(ContractReview).filter_by(contract_id=contract_id).order_by(ContractReview.id.desc()).first()
    inv_row = db.query(Investigation).filter_by(contract_id=contract_id).order_by(Investigation.created_at.desc()).first()
    synth = CrossModuleSynthesizer().synthesize(db, contract_id)

    report_id = f"RPT-{uuid.uuid4().hex[:8].upper()}"
    ts = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    styles = getSampleStyleSheet()
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=40, rightMargin=40, topMargin=50, bottomMargin=45)
    story = []

    def _add_heading(title: str) -> None:
        story.append(Spacer(1, 8))
        story.append(Paragraph(f"<b>{title}</b>", styles["Heading3"]))

    def _add_table(data: list[list[str]], col_widths: list[int]) -> None:
        tbl = Table(data, colWidths=col_widths, repeatRows=1)
        tbl.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#141413")),
                    ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                    ("FONTSIZE", (0, 0), (-1, -1), 8),
                    ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#d6d3cd")),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ]
            )
        )
        story.append(tbl)

    story.append(Paragraph(f"<b>Project Watch Audit Case File: {c.contract_id}</b>", styles["Title"]))
    story.append(Paragraph(f"CONFIDENTIAL — FOR AUTHORIZED AUDITORS ONLY | Report ID: {report_id} | Generated: {ts}", styles["Normal"]))

    _add_heading("SECTION 1: Executive Summary")
    story.append(Paragraph(f"Risk Score: <b>{rs.score if rs else 0.0:.1f}/100 ({synth['risk_level']})</b>. {synth['narrative']}", styles["Normal"]))

    _add_heading("SECTION 2: Project Information")
    story.append(Paragraph(f"Road: {c.road_name} ({c.road_length_km} km) | District: {c.district}, {c.state} | Package: {c.package_no} | Budget: INR {c.estimated_cost:,.0f}", styles["Normal"]))

    _add_heading("SECTION 3: Contractor Information")
    story.append(Paragraph(f"Awarded Contractor: {c.contractor_company_id or 'N/A'} | Awarded Value: INR {(c.awarded_cost or 0):,.0f} | Status: {c.status}", styles["Normal"]))

    _add_heading("SECTION 4: Procurement Analysis")
    if bids:
        bid_rows = [["Bid ID", "Company", "Amount (INR)", "Rank", "Winner"]] + [
            [b.bid_id, b.company_id, f"{b.bid_amount:,.0f}", str(b.rank or "-"), "Yes" if b.is_winner else "No"]
            for b in bids
        ]
        _add_table(bid_rows, [95, 130, 110, 50, 55])
    else:
        story.append(Paragraph("No bids recorded.", styles["Normal"]))

    _add_heading("SECTION 5: Bidder Relationship Analysis")
    net_flags = [f for f in flags if f.module in ("network", "similarity") and f.flag_type != "cannot_assess"]
    story.append(Paragraph("; ".join(f.explanation for f in net_flags) if net_flags else "No suspicious bidder relationships flagged.", styles["Normal"]))

    _add_heading("SECTION 6: Financial and Payment Analysis")
    if payments:
        pay_rows = [["Payment ID", "Date", "Amount (INR)", "Cum %", "Bill Ref"]] + [
            [p.payment_id, str(p.paid_at), f"{p.amount:,.0f}", f"{p.cumulative_pct:.1f}%", p.bill_ref or "-"]
            for p in payments
        ]
        _add_table(pay_rows, [85, 75, 110, 60, 110])
    else:
        story.append(Paragraph("No payment transactions recorded.", styles["Normal"]))
    if invoices:
        story.append(Paragraph(f"Invoices recorded: {len(invoices)} ({', '.join(i.invoice_ref for i in invoices)})", styles["Normal"]))

    _add_heading("SECTION 7: Construction Progress Analysis")
    story.append(Paragraph(f"Reported Financial Progress: {c.financial_progress_pct:.1f}% | Verified Physical Progress: {c.physical_progress_pct:.1f}%", styles["Normal"]))
    if reports or inspections:
        insp_rows = [["ID", "Reported %", "Verified %", "Notes"]] + [
            [f"IR-{r.id}", f"{r.reported_progress:.1f}%", f"{r.verified_progress:.1f}%", r.inspection_notes[:60]]
            for r in reports
        ] + [
            [s.inspection_id, f"{s.reported_progress_pct:.1f}%", f"{s.verified_progress_pct:.1f}%", s.description[:60]]
            for s in inspections
        ]
        _add_table(insp_rows, [80, 75, 75, 210])

    _add_heading("SECTION 8: Cross-Module Risk Assessment")
    story.append(Paragraph(synth["narrative"], styles["Normal"]))

    _add_heading("SECTION 9: Evidence and Supporting Records")
    for f in flags:
        story.append(Paragraph(f"• <b>[{f.module}] {f.flag_type}</b> (sev {f.severity}, +{f.score_contribution}): {f.explanation}", styles["Normal"]))

    _add_heading("SECTION 10: Missing Documentation")
    story.append(Paragraph("; ".join(synth["missing_documents"]) if synth["missing_documents"] else "No missing documentation flagged.", styles["Normal"]))

    _add_heading("SECTION 11: Recommended Audit Actions")
    for act in synth["recommended_actions"]:
        story.append(Paragraph(f"• {act}", styles["Normal"]))

    _add_heading("SECTION 12: Investigation Status and Disclaimer")
    status_txt = inv_row.status if inv_row else (review.status if review else "open")
    story.append(Paragraph(f"Investigation Status: <b>{status_txt}</b>. {DISCLAIMER}", styles["Normal"]))

    def _add_page_number(canvas_obj, _doc) -> None:
        canvas_obj.setFont("Helvetica", 8)
        canvas_obj.drawRightString(A4[0] - 40, 25, f"Page {canvas_obj.getPageNumber()} | {report_id}")

    doc.build(story, onFirstPage=_add_page_number, onLaterPages=_add_page_number)
    return Response(
        content=buf.getvalue(),
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{contract_id}.pdf"'},
    )


def _save_upload(file: UploadFile) -> str:
    upload_dir = get_settings().upload_dir
    upload_dir.mkdir(parents=True, exist_ok=True)
    ext = os.path.splitext(file.filename or "")[1].lower()
    if ext not in (".jpg", ".jpeg", ".png", ".webp"):
        ext = ".jpg"
    path = upload_dir / f"{uuid.uuid4().hex}{ext}"
    path.write_bytes(file.file.read())
    return str(path)


def _obs_out(request: Request, obs: Observation) -> ObservationOut:
    url = str(request.base_url).rstrip("/") + "/uploads/" + os.path.basename(obs.image_path)
    return ObservationOut(
        id=obs.id,
        contract_id=obs.contract_id,
        lat=obs.lat,
        lon=obs.lon,
        accuracy_m=obs.accuracy_m,
        distance_m=obs.distance_m,
        matched=obs.matched,
        image_url=url,
        source=obs.source,
        note=obs.note,
        captured_at=obs.captured_at,
    )


@app.post("/contracts/{contract_id}/observations", response_model=ObservationOut)
def add_contract_observation(
    contract_id: str,
    request: Request,
    file: UploadFile = File(...),
    lat: Optional[float] = Form(default=None),
    lon: Optional[float] = Form(default=None),
    accuracy: float = Form(default=0.0),
    captured_at: Optional[str] = Form(default=None),
    note: Optional[str] = Form(default=None),
    source: str = Form(default="web"),
    db: Session = Depends(get_db),
) -> ObservationOut:
    """Upload a geotagged field photo for a contract and verify GPS proximity."""
    if db.get(Contract, contract_id) is None:
        raise HTTPException(status_code=404, detail="Contract not found")
    path = _save_upload(file)
    if lat is None or lon is None:
        gps = extract_gps(path)
        if gps:
            lat, lon = gps

    distance: Optional[float] = None
    matched = 0
    geom = db.get(RoadGeometry, contract_id)
    if geom and lat is not None and lon is not None:
        pt = geometry_centroid(geom.geom)
        if pt:
            distance = round(haversine_m(lat, lon, pt[0], pt[1]), 1)
            matched = 1 if distance <= get_settings().match_radius_m else 0

    obs = Observation(
        contract_id=contract_id,
        lat=lat,
        lon=lon,
        accuracy_m=accuracy,
        distance_m=distance,
        matched=matched,
        image_path=path,
        source=source,
        note=note,
        captured_at=captured_at or dt.datetime.now(dt.timezone.utc).isoformat(),
    )
    db.add(obs)
    db.commit()
    db.refresh(obs)
    return _obs_out(request, obs)


@app.post("/observations", response_model=ObservationOut)
def add_auto_observation(
    request: Request,
    file: UploadFile = File(...),
    lat: Optional[float] = Form(default=None),
    lon: Optional[float] = Form(default=None),
    accuracy: float = Form(default=0.0),
    captured_at: Optional[str] = Form(default=None),
    note: Optional[str] = Form(default=None),
    source: str = Form(default="app"),
    db: Session = Depends(get_db),
) -> ObservationOut:
    """Upload a field photo and auto-match it to the nearest road contract by GPS."""
    path = _save_upload(file)
    if lat is None or lon is None:
        gps = extract_gps(path)
        if gps:
            lat, lon = gps
    if lat is None or lon is None:
        raise HTTPException(status_code=400, detail="No GPS in form data or image EXIF")

    geoms = db.query(RoadGeometry).all()
    nearest_cid, dist = nearest_contract_by_coords(geoms, lat, lon)
    matched = 1 if (nearest_cid and dist <= get_settings().match_radius_m) else 0

    obs = Observation(
        contract_id=nearest_cid if matched else None,
        lat=lat,
        lon=lon,
        accuracy_m=accuracy,
        distance_m=round(dist, 1) if nearest_cid else None,
        matched=matched,
        image_path=path,
        source=source,
        note=note,
        captured_at=captured_at or dt.datetime.now(dt.timezone.utc).isoformat(),
    )
    db.add(obs)
    db.commit()
    db.refresh(obs)
    return _obs_out(request, obs)


@app.get("/contracts/{contract_id}/observations", response_model=list[ObservationOut])
def list_contract_observations(
    contract_id: str,
    request: Request,
    db: Session = Depends(get_db),
) -> list[ObservationOut]:
    """List field-photo observations for a contract."""
    rows = (
        db.query(Observation)
        .filter_by(contract_id=contract_id)
        .order_by(Observation.id.desc())
        .all()
    )
    return [_obs_out(request, r) for r in rows]


DEFAULT_RULE_ROWS = [
    ("copied_bid_document", True, "high", 20.0, "send_to_review"),
    ("shared_director", True, "high", 15.0, "send_to_review"),
    ("shared_bank_account", True, "critical", 20.0, "escalate"),
    ("bid_rotation", True, "critical", 18.0, "escalate"),
    ("low_bid_cv", True, "high", 15.0, "request_clarification"),
    ("payment_ahead_of_progress", True, "high", 20.0, "hold_award_review"),
    ("payment_without_visible_change", True, "critical", 20.0, "escalate"),
]


def _ensure_default_rules(db: Session) -> list[RuleConfig]:
    rows = db.query(RuleConfig).order_by(RuleConfig.rule_key).all()
    if not rows:
        for rk, en, sev, wt, act in DEFAULT_RULE_ROWS:
            db.add(RuleConfig(rule_key=rk, enabled=en, severity=sev, weight=wt, action=act))
        db.commit()
        rows = db.query(RuleConfig).order_by(RuleConfig.rule_key).all()
    return rows


@app.get("/rules", response_model=list[RuleConfigOut])
def list_rules(db: Session = Depends(get_db)) -> list[RuleConfigOut]:
    """List configurable detection rule weights and auto-actions."""
    rows = _ensure_default_rules(db)
    return [
        RuleConfigOut(
            rule_key=r.rule_key,
            enabled=r.enabled,
            severity=r.severity,
            weight=r.weight,
            action=r.action,
        )
        for r in rows
    ]


@app.patch("/rules/{rule_key}", response_model=RuleConfigOut)
def update_rule(
    rule_key: str,
    payload: RuleConfigPatch,
    db: Session = Depends(get_db),
    user=Depends(require_roles("admin", "auditor")),
) -> RuleConfigOut:
    """Update a rule's enabled flag, severity, weight, or auto-action."""
    _ensure_default_rules(db)
    rule = db.get(RuleConfig, rule_key)
    if rule is None:
        raise HTTPException(status_code=404, detail="Rule not found")
    if payload.enabled is not None:
        rule.enabled = payload.enabled
    if payload.severity is not None:
        rule.severity = payload.severity
    if payload.weight is not None:
        rule.weight = payload.weight
    if payload.action is not None:
        rule.action = payload.action
    db.commit()
    db.refresh(rule)
    return RuleConfigOut(
        rule_key=rule.rule_key,
        enabled=rule.enabled,
        severity=rule.severity,
        weight=rule.weight,
        action=rule.action,
    )


@app.get("/audit", response_model=AuditTrailOut)
def get_audit_trail(
    db: Session = Depends(get_db),
    user=Depends(require_roles("admin", "auditor")),
) -> AuditTrailOut:
    """Return recent data_access_log entries and auditor contract reviews."""
    logs = db.query(DataAccessLog).order_by(DataAccessLog.id.desc()).limit(100).all()
    reviews = db.query(ContractReview).order_by(ContractReview.id.desc()).limit(100).all()
    return AuditTrailOut(
        data_access_logs=[
            {
                "id": l.id,
                "user": l.user,
                "entity_type": l.entity_type,
                "entity_id": l.entity_id,
                "viewed_at": l.viewed_at.isoformat() if l.viewed_at else None,
            }
            for l in logs
        ],
        reviews=[
            {
                "id": r.id,
                "contract_id": r.contract_id,
                "status": r.status,
                "note": r.note,
                "reviewer": r.reviewer,
                "updated_at": r.updated_at.isoformat() if r.updated_at else None,
            }
            for r in reviews
        ],
    )


def escape_csv_cell(val: object) -> str:
    """Prevent CSV formula injection by prefixing =, +, -, @ with a single quote."""
    s = "" if val is None else str(val)
    if s.startswith(("=", "+", "-", "@")):
        return "'" + s
    return s


@app.get("/export/contracts.csv")
def export_contracts_csv(db: Session = Depends(get_db)) -> Response:
    """Export scored contracts as formula-injection-safe CSV."""
    contracts = db.query(Contract).order_by(Contract.contract_id).all()
    scores = {
        rs.contract_id: rs.score
        for rs in db.query(RiskScore).filter(RiskScore.version == "rules-v1").all()
    }
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["contract_id", "district", "road_name", "physical_pct", "financial_pct", "score"])
    for c in contracts:
        writer.writerow(
            [
                escape_csv_cell(c.contract_id),
                escape_csv_cell(c.district),
                escape_csv_cell(c.road_name),
                c.physical_progress_pct,
                c.financial_progress_pct,
                scores.get(c.contract_id, 0.0),
            ]
        )
    return Response(
        content=buf.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="project_watch_contracts.csv"'},
    )
