"""Phase 4 tests: entity resolution, network graph, planted pairs, rotation ring, and pyvis export."""

import json
from datetime import date
from pathlib import Path

from sqlalchemy.orm import Session

from project_watch.db.models import Bid, Company, Contract, GraphEdge, GraphNode, Tender
from project_watch.detect.network import (
    detect_bidder_network,
    export_contract_subgraph_html,
    normalize_address,
    normalize_phone_e164,
)


def test_entity_resolution_normalization() -> None:
    """Addresses, phones, and emails normalize consistently."""
    assert normalize_address("14, Civil Lines Rd, Opp. GPO, Lucknow 226001") == (
        "14 civil lines road opposite gpo lucknow"
    )
    assert normalize_phone_e164("09839012345") == "+919839012345"
    assert normalize_phone_e164("+91-98390-12345") == "+919839012345"


def test_network_detects_rotation_ring_and_persists_graph(
    db_session: Session, synth_output_dir: Path
) -> None:
    """Detect the 4-company bid-rotation ring across 12 tenders and persist graph tables."""
    manifest = json.loads((synth_output_dir / "planted_fraud.json").read_text(encoding="utf-8"))
    ring_tenders = set(manifest["bid_rotation_ring"]["tender_ids"])
    ring_cids = [
        c.contract_id
        for c in db_session.query(Contract).filter(Contract.tender_id.in_(ring_tenders)).all()
    ]

    flags = detect_bidder_network(db_session, persist_graph=True)
    assert db_session.query(GraphNode).count() > 0
    assert db_session.query(GraphEdge).count() > 0

    rotation_flagged_cids = {
        f.contract_id for f in flags if f.flag_type == "bid_rotation"
    }
    assert set(ring_cids).issubset(rotation_flagged_cids)


def test_network_detects_all_planted_pair_types_and_pyvis_export(
    db_session: Session, synth_output_dir: Path, tmp_path: Path
) -> None:
    """Verify shared_director, shared_address, shared_phone, shell_signal, and pyvis export."""
    manifest = json.loads((synth_output_dir / "planted_fraud.json").read_text(encoding="utf-8"))

    # Create a dedicated tender for each planted pair so all 6+4+3 pairs are co-bidding
    test_cids: list[str] = []
    pair_specs = [
        ("shared_director", manifest["shared_director_pairs"]),
        ("shared_address", manifest["shared_address_pairs"]),
        ("shared_phone", manifest["shared_phone_pairs"]),
    ]
    idx = 0
    for expected_flag, pairs in pair_specs:
        for c1, c2 in pairs:
            idx += 1
            tid = f"TEND-PAIR-{idx}"
            cid = f"PMGSY-PAIR-{idx}"
            db_session.add(Tender(tender_id=tid, portal="test", title=f"Pair {idx}", issuing_dept="UPRRDA", n_bidders=2))
            db_session.add(
                Contract(
                    contract_id=cid,
                    tender_id=tid,
                    scheme="PMGSY",
                    state="UP",
                    district="Lucknow",
                    package_no=f"PKG-P-{idx}",
                    road_name=f"Pair Road {idx}",
                    road_length_km=2.0,
                    estimated_cost=10_000_000.0,
                    contractor_company_id=c1,
                    tender_date=date(2023, 5, 1),
                )
            )
            db_session.add(Bid(bid_id=f"BP-{idx}-1", tender_id=tid, company_id=c1, bid_amount=9_500_000.0, rank=1, is_winner=True))
            db_session.add(Bid(bid_id=f"BP-{idx}-2", tender_id=tid, company_id=c2, bid_amount=9_800_000.0, rank=2, is_winner=False))
            test_cids.append(cid)

    # Also test shell_signal + cannot_assess
    shell_comp = Company(
        company_id="COMP-SHELL",
        name="Shell Infra",
        incorporation_date=date(2023, 3, 1),
        registered_address="Flat 4B, Mohalla Sector 9, Lucknow",
    )
    db_session.add(shell_comp)
    db_session.add(Tender(tender_id="TEND-SHELL", portal="test", title="Shell", issuing_dept="UPRRDA", n_bidders=2))
    db_session.add(
        Contract(
            contract_id="PMGSY-SHELL-1",
            tender_id="TEND-SHELL",
            scheme="PMGSY",
            state="UP",
            district="Lucknow",
            package_no="PKG-SH",
            road_name="Shell Road",
            road_length_km=2.0,
            estimated_cost=10_000_000.0,
            contractor_company_id="COMP-SHELL",
            tender_date=date(2023, 5, 1),
        )
    )
    db_session.add(Bid(bid_id="BSH-1", tender_id="TEND-SHELL", company_id="COMP-SHELL", bid_amount=9_000_000.0, rank=1, is_winner=True))
    db_session.add(Bid(bid_id="BSH-2", tender_id="TEND-SHELL", company_id="COMP-031", bid_amount=9_500_000.0, rank=2, is_winner=False))
    db_session.add(
        Contract(
            contract_id="PMGSY-NET-MISS",
            tender_id=None,
            scheme="PMGSY",
            state="UP",
            district="Agra",
            package_no="PKG-NM",
            road_name="No Tender",
            road_length_km=1.0,
            estimated_cost=5_000_000.0,
        )
    )
    db_session.commit()

    flags = detect_bidder_network(
        db_session,
        contract_ids=test_cids + ["PMGSY-SHELL-1", "PMGSY-NET-MISS"],
        persist_graph=False,
    )
    flag_types_by_cid: dict[str, set[str]] = {}
    for f in flags:
        flag_types_by_cid.setdefault(f.contract_id, set()).add(f.flag_type)

    for i in range(1, 7):
        assert "shared_director" in flag_types_by_cid[f"PMGSY-PAIR-{i}"]
    for i in range(7, 11):
        assert "shared_address" in flag_types_by_cid[f"PMGSY-PAIR-{i}"]
    for i in range(11, 14):
        assert "shared_phone" in flag_types_by_cid[f"PMGSY-PAIR-{i}"]
    assert "shell_signal" in flag_types_by_cid["PMGSY-SHELL-1"]
    assert "cannot_assess" in flag_types_by_cid["PMGSY-NET-MISS"]

    html_out = export_contract_subgraph_html(
        db_session, "PMGSY-PAIR-1", output_path=tmp_path / "subgraph.html"
    )
    assert html_out.exists()
    assert "COMP-001" in html_out.read_text(encoding="utf-8")
