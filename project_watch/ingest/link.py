"""Link e-procurement tenders to OMMAS contracts by package number and fuzzy road name."""

import csv
from pathlib import Path
from typing import Optional

from rapidfuzz import fuzz
from sqlalchemy.orm import Session

from project_watch.config.logging import get_logger
from project_watch.config.settings import get_settings
from project_watch.db.models import Bid, Contract, Tender

logger = get_logger(__name__)

FUZZY_MATCH_THRESHOLD = 90.0


def link_tenders_to_contracts(
    session: Session,
    unmatched_csv_path: Optional[Path] = None,
    fuzzy_threshold: float = FUZZY_MATCH_THRESHOLD,
) -> dict[str, int]:
    """Match unlinked Tenders to Contracts by package_no, then fuzzy road_name + district.

    Also sets `contractor_company_id` on linked Contracts from the winning Bid.
    Writes unmatched tenders and contracts to `data/processed/unmatched.csv`.

    Returns:
        Summary dictionary with counts:
        `linked_by_package`, `linked_by_fuzzy`, `unmatched_tenders`, `unmatched_contracts`.
    """
    settings = get_settings()
    csv_path = unmatched_csv_path or (settings.processed_data_dir / "unmatched.csv")
    csv_path.parent.mkdir(parents=True, exist_ok=True)

    contracts = session.query(Contract).all()
    tenders = session.query(Tender).all()

    linked_tender_ids = {c.tender_id for c in contracts if c.tender_id}
    unlinked_tenders = [t for t in tenders if t.tender_id not in linked_tender_ids]
    unlinked_contracts = [c for c in contracts if not c.tender_id]

    linked_by_package = 0
    linked_by_fuzzy = 0

    # Pass 1: Exact package_no substring/token match in tender title
    still_unlinked_contracts: list[Contract] = []
    for contract in unlinked_contracts:
        matched_tender: Optional[Tender] = None
        pkg_lower = contract.package_no.lower()
        for tender in unlinked_tenders:
            if pkg_lower in tender.title.lower():
                matched_tender = tender
                break
        if matched_tender is not None:
            contract.tender_id = matched_tender.tender_id
            unlinked_tenders.remove(matched_tender)
            linked_by_package += 1
        else:
            still_unlinked_contracts.append(contract)

    # Pass 2: Fuzzy match on road_name + district (rapidfuzz >= 90)
    final_unlinked_contracts: list[Contract] = []
    for contract in still_unlinked_contracts:
        target = f"{contract.road_name} {contract.district}".lower()
        best_score = 0.0
        best_tender: Optional[Tender] = None
        for tender in unlinked_tenders:
            score = fuzz.token_set_ratio(target, tender.title.lower())
            if score >= fuzzy_threshold and score > best_score:
                best_score = score
                best_tender = tender
        if best_tender is not None:
            contract.tender_id = best_tender.tender_id
            unlinked_tenders.remove(best_tender)
            linked_by_fuzzy += 1
        else:
            final_unlinked_contracts.append(contract)

    # Backfill contractor_company_id from winning bid where missing
    for contract in contracts:
        if contract.tender_id and not contract.contractor_company_id:
            winner = (
                session.query(Bid)
                .filter_by(tender_id=contract.tender_id, is_winner=True)
                .first()
            )
            if winner:
                contract.contractor_company_id = winner.company_id

    session.commit()

    # Log unmatched items to CSV
    with csv_path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(["item_type", "id", "label", "district"])
        for c in final_unlinked_contracts:
            writer.writerow(["contract", c.contract_id, c.road_name, c.district])
        for t in unlinked_tenders:
            writer.writerow(["tender", t.tender_id, t.title, ""])

    summary = {
        "linked_by_package": linked_by_package,
        "linked_by_fuzzy": linked_by_fuzzy,
        "unmatched_tenders": len(unlinked_tenders),
        "unmatched_contracts": len(final_unlinked_contracts),
    }
    logger.info("Linking complete: %s (unmatched written to %s)", summary, csv_path)
    return summary
