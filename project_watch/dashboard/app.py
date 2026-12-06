"""Project Watch 5-page Streamlit Dashboard (Phase 8)."""

from pathlib import Path

import folium
import pandas as pd
import streamlit as st
import streamlit.components.v1 as components
from pyvis.network import Network
from shapely import wkt as shapely_wkt
from streamlit_folium import st_folium

from project_watch.config.settings import get_settings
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
    GraphEdge,
    GraphNode,
    Payment,
    RiskScore,
    RoadGeometry,
    SatelliteResult,
)
from project_watch.db.session import get_session_factory
from project_watch.detect.network import export_contract_subgraph_html
from project_watch.score.explain import DISCLAIMER, explain_contract_flags

st.set_page_config(page_title="Project Watch — PMGSY Audit Monitor", layout="wide")


def _score_color(score: float) -> str:
    if score >= 80:
        return "#dc2626"
    if score >= 60:
        return "#ea580c"
    if score >= 30:
        return "#ca8a04"
    return "#16a34a"


def main() -> None:
    st.title("Project Watch — PMGSY Road Procurement Monitor")
    st.caption(DISCLAIMER)

    SessionLocal = get_session_factory()
    if "selected_contract_id" not in st.session_state:
        st.session_state["selected_contract_id"] = None

    pages = ["Risk Table", "Contract Page", "Map", "Bidder Network", "Methodology"]
    default_idx = 1 if st.session_state.get("jump_to_contract") else 0
    page = st.sidebar.radio("Navigation", pages, index=default_idx)
    st.session_state["jump_to_contract"] = False

    with SessionLocal() as db:
        if page == "Risk Table":
            _render_risk_table(db)
        elif page == "Contract Page":
            _render_contract_page(db)
        elif page == "Map":
            _render_map_page(db)
        elif page == "Bidder Network":
            _render_network_page(db)
        elif page == "Methodology":
            _render_methodology_page()


def _render_risk_table(db) -> None:
    st.subheader("Contract Risk Table")
    contracts = db.query(Contract).all()
    scores = {rs.contract_id: rs for rs in db.query(RiskScore).filter_by(version="rules-v1").all()}

    rows = []
    for c in contracts:
        rs = scores.get(c.contract_id)
        top_flag = rs.top_flags[0]["flag_type"] if (rs and rs.top_flags) else ""
        rows.append(
            {
                "contract_id": c.contract_id,
                "district": c.district,
                "year": c.tender_date.year if c.tender_date else None,
                "road_name": c.road_name,
                "contractor": c.contractor_company_id or "",
                "estimated_cost": c.estimated_cost,
                "physical_pct": c.physical_progress_pct,
                "financial_pct": c.financial_progress_pct,
                "score": rs.score if rs else 0.0,
                "top_flag": top_flag,
            }
        )
    df = pd.DataFrame(rows)
    if df.empty:
        st.info("No contracts found. Run `make synth` or `make ingest` first.")
        return

    col1, col2, col3 = st.columns(3)
    dist_filter = col1.multiselect("District", sorted(df["district"].dropna().unique()))
    min_score = col2.slider("Minimum Risk Score", 0.0, 100.0, 0.0, 5.0)
    sort_desc = col3.checkbox("Sort Highest Risk First", value=True)

    if dist_filter:
        df = df[df["district"].isin(dist_filter)]
    df = df[df["score"] >= min_score]
    df = df.sort_values("score", ascending=not sort_desc)

    def _color_score(val: float) -> str:
        return f"background-color: {_score_color(val)}; color: white; font-weight: bold;"

    st.dataframe(df.style.map(_color_score, subset=["score"]), use_container_width=True)

    chosen = st.selectbox("Open Contract Detail", df["contract_id"].tolist())
    if st.button("Open Selected Contract"):
        st.session_state["selected_contract_id"] = chosen
        st.session_state["jump_to_contract"] = True
        st.rerun()


def _render_contract_page(db) -> None:
    contracts = db.query(Contract).order_by(Contract.contract_id).all()
    if not contracts:
        st.info("No contracts in database.")
        return
    cids = [c.contract_id for c in contracts]
    default_cid = st.session_state.get("selected_contract_id")
    idx = cids.index(default_cid) if default_cid in cids else 0
    cid = st.selectbox("Select Contract", cids, index=idx)
    st.session_state["selected_contract_id"] = cid

    c = db.get(Contract, cid)
    rs = db.query(RiskScore).filter_by(contract_id=cid, version="rules-v1").first()
    flags = db.query(FlagRecord).filter_by(contract_id=cid).all()
    payments = db.query(Payment).filter_by(contract_id=cid).order_by(Payment.paid_at).all()
    sat_rows = db.query(SatelliteResult).filter_by(contract_id=cid).all()
    bids = db.query(Bid).filter_by(tender_id=c.tender_id).order_by(Bid.rank).all() if c.tender_id else []

    score_val = rs.score if rs else 0.0
    st.markdown(
        f"### {c.contract_id} — {c.road_name} "
        f"<span style='background:{_score_color(score_val)};color:white;padding:4px 10px;border-radius:6px;'>"
        f"Score: {score_val:.1f}/100</span>",
        unsafe_allow_html=True,
    )
    st.write(f"**District:** {c.district} | **Package:** {c.package_no} | **Status:** {c.status}")
    st.info(explain_contract_flags(cid, flags))

    st.subheader("Timeline (Tender, Award, Payments, Satellite)")
    tl_rows = []
    if c.tender_date:
        tl_rows.append({"date": str(c.tender_date), "event": "Tender Published"})
    if c.award_date:
        tl_rows.append({"date": str(c.award_date), "event": "Contract Awarded"})
    for p in payments:
        tl_rows.append({"date": str(p.paid_at), "event": f"Payment INR {p.amount:,.0f} ({p.cumulative_pct:.1f}%)"})
    for s in sat_rows:
        tl_rows.append({"date": s.window_after or "", "event": f"Satellite: {s.result}"})
    if tl_rows:
        st.table(pd.DataFrame(tl_rows))

    st.subheader("Flags & Evidence")
    for f in flags:
        with st.expander(f"[{f.module}] {f.flag_type} — Severity {f.severity} (+{f.score_contribution})"):
            st.write(f.explanation)
            st.json(f.evidence)

    st.subheader("Satellite Before / After")
    tdir = get_settings().processed_data_dir / "thumbs" / cid
    b_img, a_img = tdir / "before.png", tdir / "after.png"
    if b_img.exists() and a_img.exists():
        c1, c2 = st.columns(2)
        c1.image(str(b_img), caption="Before")
        c2.image(str(a_img), caption="After")
    else:
        st.write("No satellite thumbnails generated for this contract yet.")

    st.subheader("Bidder Connection Graph")
    if bids:
        html_path = export_contract_subgraph_html(db, cid)
        components.html(html_path.read_text(encoding="utf-8"), height=460, scrolling=True)

    if c.contractor_company_id:
        with st.expander(f"Contractor Record: {c.contractor_company_id} (logs access)"):
            comp = db.get(Company, c.contractor_company_id)
            if comp:
                db.add(DataAccessLog(user="streamlit_auditor", entity_type="company", entity_id=comp.company_id))
                db.commit()
                st.write(f"**Name:** {comp.name} | **CIN:** {comp.cin} | **GSTIN:** {comp.gstin}")
                banks = db.query(BankAccount).filter_by(company_id=comp.company_id).all()
                st.caption("Bank accounts below are `synthetic_only` demo records (not public data):")
                st.write([{"account_hash": b.account_hash, "ifsc": b.ifsc, "synthetic_only": True} for b in banks])

    st.subheader("Auditor Review & Case Export")
    with st.form("review_form"):
        status = st.selectbox("Status", ["open", "reviewed", "escalated", "cleared"])
        note = st.text_area("Auditor Note")
        if st.form_submit_button("Save Review"):
            db.add(ContractReview(contract_id=cid, status=status, note=note, reviewer="streamlit_auditor"))
            db.commit()
            st.success(f"Saved review ({status}) for {cid}.")


def _render_map_page(db) -> None:
    st.subheader("PMGSY Roads Risk Map")
    geoms = db.query(RoadGeometry).all()
    contracts = {c.contract_id: c for c in db.query(Contract).all()}
    scores = {rs.contract_id: rs for rs in db.query(RiskScore).filter_by(version="rules-v1").all()}

    fmap = folium.Map(location=[26.85, 80.95], zoom_start=7)
    for g in geoms:
        c = contracts.get(g.contract_id)
        rs = scores.get(g.contract_id)
        sc = rs.score if rs else 0.0
        top_f = rs.top_flags[0]["flag_type"] if (rs and rs.top_flags) else "none"
        line = shapely_wkt.loads(g.geom)
        coords = [(lat, lon) for lon, lat in line.coords]
        folium.PolyLine(
            coords,
            color=_score_color(sc),
            weight=4,
            popup=f"{g.contract_id} | Score: {sc:.1f} | Top Flag: {top_f} | {c.road_name if c else ''}",
        ).add_to(fmap)

    st_folium(fmap, width=1100, height=580)


def _render_network_page(db) -> None:
    st.subheader("State-Wide Flagged Bidder Network")
    flagged_cids = {
        f.contract_id
        for f in db.query(FlagRecord).filter(
            FlagRecord.module == "network", FlagRecord.flag_type != "cannot_assess"
        ).all()
    }
    if not flagged_cids:
        st.info("No flagged network connections found. Run `make detect-network` first.")
        return

    nodes = {n.node_id: n for n in db.query(GraphNode).all()}
    edges = db.query(GraphEdge).all()
    net = Network(height="550px", width="100%", bgcolor="#ffffff", font_color="#222222")
    for nid, n in list(nodes.items())[:150]:
        net.add_node(nid, label=n.label, title=n.node_type)
    for e in edges[:300]:
        if e.source_id in nodes and e.target_id in nodes:
            net.add_edge(e.source_id, e.target_id, label=e.edge_type)
    out = get_settings().processed_data_dir / "graphs" / "statewide.html"
    out.parent.mkdir(parents=True, exist_ok=True)
    net.save_graph(str(out))
    components.html(out.read_text(encoding="utf-8"), height=580, scrolling=True)


def _render_methodology_page() -> None:
    meth_path = Path("docs/methodology.md")
    if meth_path.exists():
        st.markdown(meth_path.read_text(encoding="utf-8"))
    else:
        st.write(DISCLAIMER)


if __name__ == "__main__":
    main()
