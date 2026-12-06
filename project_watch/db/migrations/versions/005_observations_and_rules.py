"""Add observations and rule_configs tables.

Revision ID: 005_observations_and_rules
Revises: 004_contract_reviews
Create Date: 2026-12-06
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "005_observations_and_rules"
down_revision: Union[str, None] = "004_contract_reviews"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "observations",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("contract_id", sa.String(64), sa.ForeignKey("contracts.contract_id"), nullable=True),
        sa.Column("lat", sa.Float(), nullable=True),
        sa.Column("lon", sa.Float(), nullable=True),
        sa.Column("accuracy_m", sa.Float(), nullable=False, server_default="0"),
        sa.Column("distance_m", sa.Float(), nullable=True),
        sa.Column("matched", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("image_path", sa.String(512), nullable=False),
        sa.Column("source", sa.String(32), nullable=False, server_default="web"),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("captured_at", sa.String(64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_observations_contract_id", "observations", ["contract_id"])

    op.create_table(
        "rule_configs",
        sa.Column("rule_key", sa.String(64), primary_key=True),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("severity", sa.String(16), nullable=False, server_default="medium"),
        sa.Column("weight", sa.Float(), nullable=False, server_default="10"),
        sa.Column("action", sa.String(32), nullable=False, server_default="send_to_review"),
    )


def downgrade() -> None:
    op.drop_table("rule_configs")
    op.drop_table("observations")
