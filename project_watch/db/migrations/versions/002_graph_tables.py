"""Add graph_nodes and graph_edges tables for bidder network persistence.

Revision ID: 002_graph_tables
Revises: 001_initial_schema
Create Date: 2026-12-05
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "002_graph_tables"
down_revision: Union[str, None] = "001_initial_schema"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    json_type = (
        postgresql.JSONB(astext_type=sa.Text())
        if bind.dialect.name == "postgresql"
        else sa.JSON()
    )

    op.create_table(
        "graph_nodes",
        sa.Column("node_id", sa.String(128), primary_key=True),
        sa.Column("node_type", sa.String(32), nullable=False),
        sa.Column("label", sa.String(255), nullable=False),
        sa.Column("properties", json_type, nullable=False),
    )
    op.create_index("ix_graph_nodes_node_type", "graph_nodes", ["node_type"])

    op.create_table(
        "graph_edges",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("source_id", sa.String(128), sa.ForeignKey("graph_nodes.node_id"), nullable=False),
        sa.Column("target_id", sa.String(128), sa.ForeignKey("graph_nodes.node_id"), nullable=False),
        sa.Column("edge_type", sa.String(64), nullable=False),
        sa.Column("properties", json_type, nullable=False),
    )
    op.create_index("ix_graph_edges_source_id", "graph_edges", ["source_id"])
    op.create_index("ix_graph_edges_target_id", "graph_edges", ["target_id"])
    op.create_index("ix_graph_edges_edge_type", "graph_edges", ["edge_type"])


def downgrade() -> None:
    op.drop_table("graph_edges")
    op.drop_table("graph_nodes")
