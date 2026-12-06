"""Phase 8 tests: FastAPI endpoints, data_access_log, auditor review, PDF export, and docs."""

from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from project_watch.api.auth import create_user_session, hash_password
from project_watch.api.main import app
from project_watch.db.models import DataAccessLog
from project_watch.db.models_egov import User
from project_watch.db.session import get_db
from project_watch.detect.payments import run_and_persist as run_payments
from project_watch.detect.pricing import run_and_persist as run_pricing
from project_watch.score.explain import DISCLAIMER
from project_watch.score.rules import score_all_contracts


def test_api_endpoints_end_to_end(db_session: Session) -> None:
    """Verify all FastAPI endpoints, data_access_log, review POST, and PDF export."""
    run_pricing(db_session)
    run_payments(db_session)
    score_all_contracts(db_session)

    def _override_db():
        yield db_session

    app.dependency_overrides[get_db] = _override_db
    client = TestClient(app)
    try:
        # 1. GET /contracts
        resp = client.get("/contracts?min_score=10&sort=score_desc")
        assert resp.status_code == 200
        items = resp.json()
        assert len(items) > 0
        top_cid = items[0]["contract_id"]

        # 2. GET /contracts/{id}
        detail = client.get(f"/contracts/{top_cid}")
        assert detail.status_code == 200
        d_json = detail.json()
        assert d_json["explanation"].endswith(DISCLAIMER)
        assert len(d_json["flags"]) > 0

        # 3. GET /contracts/{id}/graph
        graph_resp = client.get(f"/contracts/{top_cid}/graph")
        assert graph_resp.status_code == 200
        assert "<html" in graph_resp.text.lower()

        # 4. GET /contracts/{id}/thumbs
        thumbs_resp = client.get(f"/contracts/{top_cid}/thumbs")
        assert thumbs_resp.status_code == 200
        assert thumbs_resp.json()["contract_id"] == top_cid

        # 5. GET /companies/{id} -> logs to data_access_log
        comp_id = d_json["bids"][0]["company_id"]
        comp_resp = client.get(f"/companies/{comp_id}?viewer=test_auditor")
        assert comp_resp.status_code == 200
        assert comp_resp.json()["bank_accounts_synthetic_only"][0]["note"] == "synthetic_only"
        logs = db_session.query(DataAccessLog).filter_by(entity_id=comp_id).all()
        assert len(logs) == 1
        assert logs[0].user == "test_auditor"

        # 6. GET /stats
        stats_resp = client.get("/stats")
        assert stats_resp.status_code == 200
        assert stats_resp.json()["total_contracts"] == 300

        # 7. POST /contracts/{id}/review (requires auditor/admin auth)
        auditor = User(
            user_id="USR-TEST-AUD",
            email="auditor@test.example",
            full_name="Test Auditor",
            password_hash=hash_password("TestPass123!"),
            role="auditor",
        )
        db_session.add(auditor)
        db_session.commit()
        token, _ = create_user_session(db_session, auditor)
        rev_resp = client.post(
            f"/contracts/{top_cid}/review",
            json={"status": "escalated", "note": "Field audit requested", "reviewer": "cag_lead"},
            headers={"Authorization": f"Bearer {token}"},
        )
        assert rev_resp.status_code == 200
        assert rev_resp.json()["status"] == "escalated"

        # 8. GET /export/{id}.pdf
        pdf_resp = client.get(f"/export/{top_cid}.pdf")
        assert pdf_resp.status_code == 200
        assert pdf_resp.headers["content-type"] == "application/pdf"
        assert pdf_resp.content.startswith(b"%PDF-")
    finally:
        app.dependency_overrides.clear()


def test_methodology_and_demo_docs_exist() -> None:
    """Verify docs/methodology.md and docs/demo_script.md exist with required content."""
    meth = Path("docs/methodology.md").read_text(encoding="utf-8")
    demo = Path("docs/demo_script.md").read_text(encoding="utf-8")
    assert "lead for audit, not evidence of wrongdoing" in meth
    assert "synthetic_only" in meth
    assert "Risk Table" in demo
