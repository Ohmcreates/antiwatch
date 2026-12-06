"""Make risk_scores primary key composite (contract_id, version).

Revision ID: 003_risk_scores_composite_pk
Revises: 002_graph_tables
Create Date: 2026-12-05
"""

from typing import Sequence, Union

from alembic import op

revision: str = "003_risk_scores_composite_pk"
down_revision: Union[str, None] = "002_graph_tables"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.drop_constraint("risk_scores_pkey", "risk_scores", type_="primary")
        op.create_primary_key("risk_scores_pkey", "risk_scores", ["contract_id", "version"])


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.drop_constraint("risk_scores_pkey", "risk_scores", type_="primary")
        op.create_primary_key("risk_scores_pkey", "risk_scores", ["contract_id"])
