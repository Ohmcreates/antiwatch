"""Add contract_reviews table for auditor workflow.

Revision ID: 004_contract_reviews
Revises: 003_risk_scores_composite_pk
Create Date: 2026-12-05
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "004_contract_reviews"
down_revision: Union[str, None] = "003_risk_scores_composite_pk"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "contract_reviews",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("contract_id", sa.String(64), sa.ForeignKey("contracts.contract_id"), nullable=False),
        sa.Column("status", sa.String(32), nullable=False, server_default="open"),
        sa.Column("note", sa.Text(), nullable=False, server_default=""),
        sa.Column("reviewer", sa.String(128), nullable=False, server_default="auditor"),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_contract_reviews_contract_id", "contract_reviews", ["contract_id"])


def downgrade() -> None:
    op.drop_table("contract_reviews")
