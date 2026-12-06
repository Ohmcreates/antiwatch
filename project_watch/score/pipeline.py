"""End-to-end Phase 7 scoring pipeline (`make score`)."""

from project_watch.config.logging import configure_logging
from project_watch.db.session import get_session_factory
from project_watch.score.evaluate import evaluate_scores
from project_watch.score.ml import train_and_score_ml
from project_watch.score.rules import score_all_contracts


def run_scoring_pipeline() -> dict[str, float]:
    """Run weighted rules scoring, optional LightGBM+SHAP, and evaluation."""
    SessionLocal = get_session_factory()
    with SessionLocal() as session:
        score_all_contracts(session)
        train_and_score_ml(session)
        return evaluate_scores(session, version="rules-v1")


if __name__ == "__main__":
    configure_logging()
    run_scoring_pipeline()
