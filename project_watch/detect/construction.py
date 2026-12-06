"""Construction site inspection & physical verification detector."""

from collections import Counter, defaultdict
from typing import Optional

from sqlalchemy.orm import Session

from project_watch.config.logging import configure_logging, get_logger
from project_watch.db.models import Contract, FlagRecord
from project_watch.db.models_egov import InspectionReport, SiteInspection
from project_watch.db.session import get_session_factory
from project_watch.detect.base import Flag, cannot_assess_flag

logger = get_logger(__name__)

PROGRESS_GAP_THRESHOLD_PCT = 15.0


def _valid_gps(lat: Optional[float], lon: Optional[float]) -> bool:
    if lat is None or lon is None:
        return True  # Not provided (handled separately if missing)
    if lat == 0.0 and lon == 0.0:
        return False
    return -90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0


def detect_construction_anomalies(
    session: Session,
    contract_ids: Optional[list[str]] = None,
) -> list[Flag]:
    """Detect site-inspection progress discrepancies, material mismatches, missing photos, and invalid GPS."""
    query = session.query(Contract)
    if contract_ids is not None:
        query = query.filter(Contract.contract_id.in_(contract_ids))
    contracts = query.all()

    site_by_cid: dict[str, list[SiteInspection]] = defaultdict(list)
    for insp in session.query(SiteInspection).order_by(SiteInspection.inspected_at).all():
        site_by_cid[insp.contract_id].append(insp)

    rep_by_cid: dict[str, list[InspectionReport]] = defaultdict(list)
    for rep in session.query(InspectionReport).order_by(InspectionReport.inspection_date).all():
        rep_by_cid[rep.contract_id].append(rep)

    flags: list[Flag] = []
    for c in contracts:
        reps = rep_by_cid.get(c.contract_id, [])
        sites = site_by_cid.get(c.contract_id, [])

        # Normalize into a unified chronological list of dicts
        records = [
            {
                "id": f"IR-{r.id}",
                "reported": r.reported_progress,
                "verified": r.verified_progress,
                "km": r.road_length_completed,
                "mat_rep": r.material_quantity_reported,
                "mat_ver": r.material_quantity_verified,
                "has_photos": len(r.evidence_references or []) > 0,
                "materials_ok": r.material_quantity_verified >= r.material_quantity_reported * 0.9
                if r.material_quantity_reported > 0
                else True,
                "lat": r.lat,
                "lon": r.lon,
                "desc": r.inspection_notes,
            }
            for r in reps
        ] + [
            {
                "id": s.inspection_id,
                "reported": s.reported_progress_pct,
                "verified": s.verified_progress_pct,
                "km": s.completed_km,
                "mat_rep": 0.0,
                "mat_ver": 0.0,
                "has_photos": s.has_geotagged_photos,
                "materials_ok": s.materials_verified,
                "lat": s.lat,
                "lon": s.lon,
                "desc": s.description,
            }
            for s in sites
        ]

        if not records:
            flags.append(cannot_assess_flag(c.contract_id, "satellite", "No site inspection records found"))
            continue

        latest = records[-1]
        gap = latest["reported"] - latest["verified"]
        if gap >= PROGRESS_GAP_THRESHOLD_PCT:
            flags.append(
                Flag(
                    contract_id=c.contract_id,
                    module="satellite",
                    flag_type="construction_progress_discrepancy",
                    severity=5 if gap >= 30.0 else 4,
                    score_contribution=15.0,
                    evidence={
                        "inspection_id": latest["id"],
                        "reported_progress_pct": latest["reported"],
                        "verified_progress_pct": latest["verified"],
                        "gap_pct": round(gap, 2),
                        "completed_km": latest["km"],
                        "threshold_pct": PROGRESS_GAP_THRESHOLD_PCT,
                    },
                    explanation=(
                        f"Inspection {latest['id']}: contractor reported {latest['reported']:.1f}% "
                        f"vs verified {latest['verified']:.1f}% ({latest['km']:.2f}/{c.road_length_km:.2f} km)."
                    ),
                )
            )

        # Contradictory progress (verified progress drops between consecutive inspections)
        for prev, curr in zip(records, records[1:]):
            if curr["verified"] < prev["verified"]:
                flags.append(
                    Flag(
                        contract_id=c.contract_id,
                        module="satellite",
                        flag_type="contradictory_progress",
                        severity=4,
                        score_contribution=10.0,
                        evidence={"prev_id": prev["id"], "prev_pct": prev["verified"], "curr_id": curr["id"], "curr_pct": curr["verified"]},
                        explanation=f"Verified progress dropped from {prev['verified']:.1f}% ({prev['id']}) to {curr['verified']:.1f}% ({curr['id']}).",
                    )
                )
                break

        no_photo_ids = [r["id"] for r in records if not r["has_photos"]]
        if no_photo_ids:
            flags.append(
                Flag(
                    contract_id=c.contract_id,
                    module="satellite",
                    flag_type="missing_geotagged_photos",
                    severity=3,
                    score_contribution=6.0,
                    evidence={"inspection_ids": no_photo_ids},
                    explanation=f"Site inspection(s) {', '.join(no_photo_ids)} lack geotagged photographs.",
                )
            )

        unverified_mat_ids = [r["id"] for r in records if not r["materials_ok"]]
        if unverified_mat_ids:
            flags.append(
                Flag(
                    contract_id=c.contract_id,
                    module="satellite",
                    flag_type="unverified_materials",
                    severity=4,
                    score_contribution=8.0,
                    evidence={"inspection_ids": unverified_mat_ids},
                    explanation=f"Claimed materials could not be verified on-site in {', '.join(unverified_mat_ids)}.",
                )
            )

        bad_gps = [r["id"] for r in records if not _valid_gps(r["lat"], r["lon"])]
        if bad_gps:
            flags.append(
                Flag(
                    contract_id=c.contract_id,
                    module="satellite",
                    flag_type="invalid_gps_coordinates",
                    severity=3,
                    score_contribution=6.0,
                    evidence={"inspection_ids": bad_gps},
                    explanation=f"Invalid GPS coordinates recorded on inspection(s) {', '.join(bad_gps)}.",
                )
            )

        descs = Counter(r["desc"].strip().lower() for r in records if r["desc"])
        if any(cnt >= 2 for cnt in descs.values()):
            flags.append(
                Flag(
                    contract_id=c.contract_id,
                    module="satellite",
                    flag_type="identical_inspection_descriptions",
                    severity=3,
                    score_contribution=6.0,
                    evidence={"inspection_ids": [r["id"] for r in records]},
                    explanation="Multiple site inspection reports contain identical progress descriptions.",
                )
            )

    return flags


def run_and_persist(session: Session) -> list[Flag]:
    flags = detect_construction_anomalies(session)
    for f in flags:
        session.add(
            FlagRecord(
                contract_id=f.contract_id,
                module=f.module,
                flag_type=f.flag_type,
                severity=f.severity,
                score_contribution=f.score_contribution,
                evidence=f.evidence,
                explanation=f.explanation,
            )
        )
    session.commit()
    return flags


if __name__ == "__main__":
    configure_logging()
    SessionLocal = get_session_factory()
    with SessionLocal() as db_session:
        run_and_persist(db_session)
