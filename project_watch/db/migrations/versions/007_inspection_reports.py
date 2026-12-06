"""Add inspection_reports table for detailed construction monitoring.

Revision ID: 007_inspection_reports
Revises: 006_egov_lifecycle
Create Date: 2026-12-06
"""

from typing import Sequence, Union

from alembic import op

from project_watch.db import models_egov  # noqa: F401
from project_watch.db.models import Base

revision: str = "007_inspection_reports"
down_revision: Union[str, None] = "006_egov_lifecycle"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    Base.metadata.tables["inspection_reports"].create(bind=bind, checkfirst=True)


def downgrade() -> None:
    op.drop_table("inspection_reports")
