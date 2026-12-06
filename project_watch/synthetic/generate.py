"""Synthetic PMGSY dataset generator for Phase 1.

Generates 300 contracts across 6 districts (2020-2024), 40 companies, 60 directors,
3-6 bidders per tender, spread payments, LINESTRING road geometries around real
district centroids, and planted fraud scenarios recorded in `planted_fraud.json`.
"""

import hashlib
import json
import random
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

from project_watch.config.logging import configure_logging, get_logger
from project_watch.db.models import (
    BankAccount,
    Bid,
    Company,
    CompanyDirector,
    Contract,
    Director,
    GroundTruth,
    Payment,
    RoadGeometry,
    Tender,
)
from project_watch.db.session import get_session_factory, init_db

logger = get_logger(__name__)

DISTRICTS: dict[str, tuple[float, float]] = {
    "Lucknow": (26.8467, 80.9462),
    "Agra": (27.1767, 78.0081),
    "Jhansi": (25.4484, 78.5685),
    "Varanasi": (25.3176, 82.9739),
    "Kanpur": (26.4499, 80.3319),
    "Gorakhpur": (26.7606, 83.3732),
}

SHARED_TEMPLATE_TEXT = (
    "PRADHAN MANTRI GRAM SADAK YOJANA (PMGSY) STANDARD BIDDING DOCUMENT.\n"
    "SECTION 1: INSTRUCTIONS TO BIDDERS. All bidders shall furnish earnest money "
    "deposit, valid GSTIN, PAN, and five-year maintenance undertaking as per NRRDA norms.\n"
    "SECTION 2: GENERAL CONDITIONS OF CONTRACT. Work shall conform to MoRD "
    "specifications for rural roads including GSB, WBM, and premix carpet."
)


def _normalize_address(addr: str) -> str:
    return " ".join(addr.lower().replace(",", " ").replace(".", " ").split())


def _write_bid_text(bid_dir: Path, bid_id: str, text: str) -> str:
    bid_dir.mkdir(parents=True, exist_ok=True)
    path = bid_dir / f"{bid_id}.txt"
    path.write_text(text, encoding="utf-8")
    return str(path)


def generate_synthetic_dataset(
    output_dir: Path = Path("data/processed"),
    seed: int = 42,
) -> tuple[dict[str, list[dict[str, Any]]], dict[str, Any]]:
    """Generate 300 synthetic PMGSY contracts and planted fraud manifest.

    Args:
        output_dir: Directory where `planted_fraud.json` and `synth_bids/` are written.
        seed: Random seed for reproducibility.

    Returns:
        Tuple of (entity_records_dict, planted_fraud_manifest).
    """
    rng = random.Random(seed)
    bid_dir = output_dir / "synth_bids"

    # 1. Directors (60)
    directors = [
        {"din": f"07{100000 + i:06d}", "name": f"Director_{i:02d} Kumar"}
        for i in range(1, 61)
    ]

    # 2. Companies (40)
    district_names = list(DISTRICTS.keys())
    street_names = [
        "Civil Lines", "Gomti Nagar", "MG Marg", "Cantt Road",
        "Ashok Nagar", "Mall Road", "Nehru Enclave", "Subhash Chowk",
    ]
    companies: list[dict[str, Any]] = []
    for i in range(1, 41):
        dist = district_names[(i - 1) % len(district_names)]
        street = street_names[(i - 1) % len(street_names)]
        addr = f"{10 + i} {street}, {dist}, UP {226000 + i:06d}"
        companies.append(
            {
                "company_id": f"COMP-{i:03d}",
                "name": f"UP Rural Infra {i:02d} Pvt Ltd",
                "cin": f"U45201UP{2010 + (i % 12)}PTC{100000 + i}",
                "gstin": f"09AABC{chr(65 + (i % 26))}{1000 + i}A1Z5",
                "incorporation_date": date(2010 + (i % 9), 1 + (i % 12), 1 + (i % 28)),
                "registered_address": addr,
                "address_normalized": _normalize_address(addr),
                "phone": f"+9198390{10000 + i:05d}",
                "email": f"bids{i:02d}@upruralinfra.example.in",
                "pan_masked": f"AABCX{1000 + i}K",
            }
        )

    # Planted network pairs (disjoint company pairs for clean verification)
    # 6 bidder pairs sharing a director: (1,2), (3,4), (5,6), (7,8), (9,10), (11,12)
    shared_director_pairs = [(f"COMP-{2*k-1:03d}", f"COMP-{2*k:03d}") for k in range(1, 7)]
    # 4 bidder pairs sharing an address: (13,14), (15,16), (17,18), (19,20)
    shared_address_pairs = [(f"COMP-{2*k-1:03d}", f"COMP-{2*k:03d}") for k in range(7, 11)]
    for c1, c2 in shared_address_pairs:
        idx2 = int(c2.split("-")[1]) - 1
        idx1 = int(c1.split("-")[1]) - 1
        companies[idx2]["registered_address"] = companies[idx1]["registered_address"]
        companies[idx2]["address_normalized"] = companies[idx1]["address_normalized"]

    # 3 bidder pairs sharing a phone: (21,22), (23,24), (25,26)
    shared_phone_pairs = [(f"COMP-{2*k-1:03d}", f"COMP-{2*k:03d}") for k in range(11, 14)]
    for c1, c2 in shared_phone_pairs:
        idx2 = int(c2.split("-")[1]) - 1
        idx1 = int(c1.split("-")[1]) - 1
        companies[idx2]["phone"] = companies[idx1]["phone"]

    # Company-Director links (each company gets 1 primary director, plus shared directors for the 6 pairs)
    company_directors: list[dict[str, Any]] = []
    for i in range(1, 41):
        company_directors.append(
            {
                "company_id": f"COMP-{i:03d}",
                "din": directors[i - 1]["din"],
                "from_date": companies[i - 1]["incorporation_date"],
                "to_date": None,
            }
        )
    for k, (c1, c2) in enumerate(shared_director_pairs):
        shared_din = directors[40 + k]["din"]
        company_directors.append(
            {"company_id": c1, "din": shared_din, "from_date": date(2019, 1, 1), "to_date": None}
        )
        company_directors.append(
            {"company_id": c2, "din": shared_din, "from_date": date(2019, 1, 1), "to_date": None}
        )

    # Synthetic bank accounts (synthetic_only)
    bank_accounts = [
        {
            "company_id": c["company_id"],
            "account_hash": hashlib.sha256(f"SYNTH-{c['company_id']}".encode()).hexdigest()[:24],
            "ifsc": f"SBIN000{1000 + idx:04d}",
        }
        for idx, c in enumerate(companies, start=1)
    ]

    # Bid rotation ring: 4 companies (COMP-027..COMP-030) across 12 tenders (TEND-009..TEND-020)
    rotation_ring = ["COMP-027", "COMP-028", "COMP-029", "COMP-030"]

    # Partition 300 contracts/tenders cleanly so planted frauds don't accidentally overlap
    # 001..008: 8 copied bid document tenders
    # 009..020: 12 bid rotation ring tenders
    # 021..030: 10 payments far ahead of progress
    # 031..035: 5 fully paid with 0% physical progress
    # 036..050: 15 artificially low bid variation
    # 051..070: 20 explicitly tracked clean tenders
    # 071..300: 230 normal tenders
    copied_tender_ids = [f"TEND-{i:03d}" for i in range(1, 9)]
    rotation_tender_ids = [f"TEND-{i:03d}" for i in range(9, 21)]
    payments_ahead_cids = [f"PMGSY-UP-{i:03d}" for i in range(21, 31)]
    zero_progress_paid_cids = [f"PMGSY-UP-{i:03d}" for i in range(31, 36)]
    low_cv_cids = [f"PMGSY-UP-{i:03d}" for i in range(36, 51)]
    clean_tender_ids = [f"TEND-{i:03d}" for i in range(51, 71)]

    tenders: list[dict[str, Any]] = []
    contracts: list[dict[str, Any]] = []
    bids: list[dict[str, Any]] = []
    payments: list[dict[str, Any]] = []
    road_geometries: list[dict[str, Any]] = []
    ground_truth: list[dict[str, Any]] = []

    copied_paragraph = (
        "Specific Technical Execution Plan: We shall deploy two hot-mix plants at chainage 4+200, "
        "procure 20mm graded stone ballast from the eastern quarry, and conduct field density "
        "tests at 250m intervals with a dedicated quality engineer."
    )

    for idx in range(1, 301):
        cid = f"PMGSY-UP-{idx:03d}"
        tid = f"TEND-{idx:03d}"
        district = district_names[(idx - 1) % len(district_names)]
        year = 2020 + ((idx - 1) % 5)  # 2020..2024
        month = 1 + ((idx * 3) % 12)
        tender_date = date(year, month, 10)
        award_date = tender_date + timedelta(days=35)
        start_date = award_date + timedelta(days=15)
        sched_comp = start_date + timedelta(days=365)

        road_len = round(rng.uniform(3.0, 14.0), 2)
        est_cost = round(road_len * rng.uniform(4_500_000, 6_000_000), 2)

        # Select bidders (3 to 6)
        n_bidders = rng.randint(3, 6)
        if tid in rotation_tender_ids:
            # All 4 ring companies participate, winner rotates deterministically
            ring_pos = rotation_tender_ids.index(tid)
            winner_cid = rotation_ring[ring_pos % len(rotation_ring)]
            other_ring = [c for c in rotation_ring if c != winner_cid]
            extra_pool = [c["company_id"] for c in companies[30:]]
            bidders = [winner_cid] + other_ring + rng.sample(extra_pool, k=max(0, n_bidders - 4))
            n_bidders = len(bidders)
        else:
            # Sample from 23 mutually independent companies (one per planted pair +
            # COMP-031..COMP-040) so normal contracts don't trigger false network/repeat flags.
            independent_cids = [companies[2 * k]["company_id"] for k in range(13)] + [
                c["company_id"] for c in companies[30:]
            ]
            bidders = rng.sample(independent_cids, k=n_bidders)
            winner_cid = bidders[0]

        # Generate bid amounts
        if cid in low_cv_cids:
            # Artificially low variation: all bids within ~0.3% of each other
            base_bid = est_cost * 0.99
            bid_amounts = [round(base_bid * (1.0 + 0.001 * r), 2) for r in range(n_bidders)]
        else:
            # Normal competitive spread: 0.85 to 1.05 of estimate
            winner_bid = est_cost * rng.uniform(0.86, 0.96)
            bid_amounts = [round(winner_bid, 2)] + [
                round(winner_bid * rng.uniform(1.02 + 0.02 * r, 1.05 + 0.03 * r), 2)
                for r in range(1, n_bidders)
            ]
        bid_amounts.sort()
        awarded_cost = bid_amounts[0]

        tenders.append(
            {
                "tender_id": tid,
                "portal": "eprocure_up",
                "title": f"Construction of {district} Rural Link Road Pkg {idx:03d}",
                "issuing_dept": "UP Rural Roads Development Agency",
                "published_at": datetime.combine(tender_date, datetime.min.time(), tzinfo=timezone.utc),
                "bid_open_at": datetime.combine(tender_date + timedelta(days=21), datetime.min.time(), tzinfo=timezone.utc),
                "n_bidders": n_bidders,
                "template_id": f"PMGSY-TPL-{year}",
            }
        )

        # Bids + text documents
        equipment_opts = ["vibratory roller", "tandem compactor", "motor grader", "bitumen sprayer", "paver finisher", "stone crusher"]
        quarry_opts = ["Barabanki", "Mirzapur", "Banda", "Haldwani", "Dhaulpur", "Sonbhadra"]
        for rank_idx, (comp_id, amt) in enumerate(zip(bidders, bid_amounts), start=1):
            bid_id = f"BID-{idx:03d}-{rank_idx}"
            if tid in copied_tender_ids and rank_idx in (1, 2):
                doc_text = f"{SHARED_TEMPLATE_TEXT}\n\n{copied_paragraph}\nSubmitted by {comp_id}."
            else:
                eq = equipment_opts[(idx + rank_idx) % len(equipment_opts)]
                qr = quarry_opts[(idx * 2 + rank_idx) % len(quarry_opts)]
                doc_text = (
                    f"{SHARED_TEMPLATE_TEXT}\n\n"
                    f"Methodology {bid_id} by {comp_id}: For {district} {road_len} km "
                    f"alignment we deploy {eq}, haul aggregate from {qr} quarry, "
                    f"and schedule {10 + rank_idx * 2}-day curing with lab batch {idx * 17 + rank_idx}."
                )
            doc_path = _write_bid_text(bid_dir, bid_id, doc_text)
            bids.append(
                {
                    "bid_id": bid_id,
                    "tender_id": tid,
                    "company_id": comp_id,
                    "bid_amount": amt,
                    "rank": rank_idx,
                    "is_winner": rank_idx == 1,
                    "document_path": doc_path,
                }
            )

        # Progress & payments
        if cid in zero_progress_paid_cids:
            phys_pct = 0.0
            fin_pct = 100.0
            n_pay = 2
            pay_fractions = [0.5, 0.5]
            actual_comp = None
            status = "flagged_demo"
        elif cid in payments_ahead_cids:
            phys_pct = 30.0
            fin_pct = 85.0
            n_pay = 3
            pay_fractions = [0.30, 0.30, 0.25]
            actual_comp = None
            status = "ongoing"
        else:
            phys_pct = 100.0 if year <= 2022 else round(rng.uniform(45.0, 95.0), 1)
            fin_pct = round(max(0.0, min(100.0, phys_pct - rng.uniform(0.0, 5.0))), 1)
            n_pay = 3
            per_pay = (fin_pct / 100.0) / n_pay
            pay_fractions = [per_pay, per_pay, per_pay]
            actual_comp = sched_comp - timedelta(days=rng.randint(1, 20)) if phys_pct == 100.0 else None
            status = "completed" if phys_pct == 100.0 else "ongoing"

        contracts.append(
            {
                "contract_id": cid,
                "tender_id": tid,
                "scheme": "PMGSY",
                "state": "UP",
                "district": district,
                "package_no": f"UP-{district[:3].upper()}-{year}-{idx:03d}",
                "road_name": f"{district} Block Link Road {idx:03d}",
                "road_length_km": road_len,
                "estimated_cost": est_cost,
                "awarded_cost": awarded_cost,
                "contractor_company_id": winner_cid,
                "tender_date": tender_date,
                "award_date": award_date,
                "start_date": start_date,
                "scheduled_completion": sched_comp,
                "actual_completion": actual_comp,
                "physical_progress_pct": phys_pct,
                "financial_progress_pct": fin_pct,
                "status": status,
            }
        )

        cum_pct = 0.0
        for p_idx, frac in enumerate(pay_fractions, start=1):
            cum_pct = round(cum_pct + frac * 100.0, 2)
            # Spread payments in non-March months for normal contracts
            pay_date = start_date + timedelta(days=90 * p_idx)
            if pay_date.month == 3:
                pay_date = pay_date + timedelta(days=32)
            payments.append(
                {
                    "payment_id": f"PAY-{idx:03d}-{p_idx}",
                    "contract_id": cid,
                    "paid_at": pay_date,
                    "amount": round(awarded_cost * frac, 2),
                    "cumulative_pct": min(100.0, cum_pct),
                    "milestone": f"RA Bill {p_idx}",
                    "bill_ref": f"BILL-{idx:03d}-{p_idx}",
                }
            )

        # Road geometry around real district centroid
        clat, clon = DISTRICTS[district]
        dlat1 = rng.uniform(-0.18, 0.18)
        dlon1 = rng.uniform(-0.18, 0.18)
        dlat2 = dlat1 + rng.uniform(0.01, 0.04)
        dlon2 = dlon1 + rng.uniform(0.01, 0.04)
        wkt = f"LINESTRING({clon + dlon1:.5f} {clat + dlat1:.5f}, {clon + dlon2:.5f} {clat + dlat2:.5f})"
        road_geometries.append(
            {
                "contract_id": cid,
                "geom": wkt,
                "source": "ommas_synth",
                "confidence": "high",
            }
        )

        # Ground truth for planted fraud contracts
        is_planted = (
            tid in copied_tender_ids
            or tid in rotation_tender_ids
            or cid in payments_ahead_cids
            or cid in zero_progress_paid_cids
            or cid in low_cv_cids
        )
        if is_planted:
            ground_truth.append(
                {
                    "contract_id": cid,
                    "source": "synthetic_cag_planted",
                    "finding": "Planted anomaly for Phase 1-8 validation",
                    "url": "https://example.org/synthetic-cag",
                }
            )

    planted_fraud = {
        "copied_bid_tenders": copied_tender_ids,
        "clean_bid_tenders": clean_tender_ids,
        "shared_director_pairs": [list(p) for p in shared_director_pairs],
        "shared_address_pairs": [list(p) for p in shared_address_pairs],
        "shared_phone_pairs": [list(p) for p in shared_phone_pairs],
        "bid_rotation_ring": {
            "companies": rotation_ring,
            "tender_ids": rotation_tender_ids,
        },
        "payments_ahead_contracts": payments_ahead_cids,
        "zero_progress_paid_contracts": zero_progress_paid_cids,
        "low_bid_variation_contracts": low_cv_cids,
    }

    output_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = output_dir / "planted_fraud.json"
    manifest_path.write_text(json.dumps(planted_fraud, indent=2), encoding="utf-8")
    logger.info("Wrote planted fraud manifest to %s", manifest_path)

    records = {
        "directors": directors,
        "companies": companies,
        "company_directors": company_directors,
        "bank_accounts": bank_accounts,
        "tenders": tenders,
        "contracts": contracts,
        "bids": bids,
        "payments": payments,
        "road_geometry": road_geometries,
        "ground_truth": ground_truth,
    }
    return records, planted_fraud


def seed_database(
    session: Session,
    output_dir: Path = Path("data/processed"),
    seed: int = 42,
) -> dict[str, Any]:
    """Generate and load the 300-contract synthetic dataset into the database.

    Args:
        session: Active SQLAlchemy session.
        output_dir: Output directory for `planted_fraud.json` and bid text files.
        seed: Random seed.

    Returns:
        The `planted_fraud` manifest dictionary.
    """
    existing = session.query(Contract).count()
    if existing > 0:
        logger.info("Database already contains %d contracts; skipping seed.", existing)
        manifest_path = output_dir / "planted_fraud.json"
        if manifest_path.exists():
            return json.loads(manifest_path.read_text(encoding="utf-8"))
        return {}

    records, planted_fraud = generate_synthetic_dataset(output_dir=output_dir, seed=seed)

    model_order = [
        (Director, "directors"),
        (Company, "companies"),
        (CompanyDirector, "company_directors"),
        (BankAccount, "bank_accounts"),
        (Tender, "tenders"),
        (Contract, "contracts"),
        (Bid, "bids"),
        (Payment, "payments"),
        (RoadGeometry, "road_geometry"),
        (GroundTruth, "ground_truth"),
    ]
    for model_cls, key in model_order:
        session.bulk_insert_mappings(model_cls, records[key])

    session.commit()
    logger.info(
        "Seeded %d contracts, %d companies, %d directors, %d bids, %d payments.",
        len(records["contracts"]),
        len(records["companies"]),
        len(records["directors"]),
        len(records["bids"]),
        len(records["payments"]),
    )
    return planted_fraud


if __name__ == "__main__":
    configure_logging()
    init_db()
    SessionLocal = get_session_factory()
    with SessionLocal() as db_session:
        seed_database(db_session)
