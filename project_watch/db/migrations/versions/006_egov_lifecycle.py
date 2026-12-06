"""Add E-Gov lifecycle, auth, DMS, inspection, invoice, and investigation tables.

Revision ID: 006_egov_lifecycle
Revises: 005_observations_and_rules
Create Date: 2026-12-06
"""

from typing import Sequence, Union

from alembic import op

from project_watch.db import models_egov  # noqa: F401
from project_watch.db.models import Base

revision: str = "006_egov_lifecycle"
down_revision: Union[str, None] = "005_observations_and_rules"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    for table_name in [
        "organizations",
        "users",
        "user_sessions",
        "managed_documents",
        "egov_projects",
        "egov_tender_configs",
        "tender_applications",
        "bid_evaluations",
        "construction_milestones",
        "site_inspections",
        "invoices",
        "investigations",
        "system_audit_logs",
    ]:
        Base.metadata.tables[table_name].create(bind=bind, checkfirst=True)


def downgrade() -> None:
    for table_name in [
        "system_audit_logs",
        "investigations",
        "invoices",
        "site_inspections",
        "construction_milestones",
        "bid_evaluations",
        "tender_applications",
        "egov_tender_configs",
        "egov_projects",
        "managed_documents",
        "user_sessions",
        "users",
        "organizations",
    ]:
        op.drop_table(table_name)
