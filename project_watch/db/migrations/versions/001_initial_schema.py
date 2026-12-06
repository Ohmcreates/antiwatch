"""Initial Project Watch schema with PostGIS support.

Revision ID: 001_initial_schema
Revises:
Create Date: 2026-12-05
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "001_initial_schema"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    is_pg = bind.dialect.name == "postgresql"
    if is_pg:
        op.execute("CREATE EXTENSION IF NOT EXISTS postgis")
        json_type = postgresql.JSONB(astext_type=sa.Text())
    else:
        json_type = sa.JSON()

    op.create_table(
        "companies",
        sa.Column("company_id", sa.String(64), primary_key=True),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("cin", sa.String(32), nullable=True),
        sa.Column("gstin", sa.String(32), nullable=True),
        sa.Column("incorporation_date", sa.Date(), nullable=True),
        sa.Column("registered_address", sa.Text(), nullable=True),
        sa.Column("address_normalized", sa.Text(), nullable=True),
        sa.Column("phone", sa.String(32), nullable=True),
        sa.Column("email", sa.String(255), nullable=True),
        sa.Column("pan_masked", sa.String(16), nullable=True),
    )
    op.create_index("ix_companies_name", "companies", ["name"])
    op.create_index("ix_companies_cin", "companies", ["cin"])
    op.create_index("ix_companies_gstin", "companies", ["gstin"])
    op.create_index("ix_companies_phone", "companies", ["phone"])
    op.create_index("ix_companies_email", "companies", ["email"])

    op.create_table(
        "directors",
        sa.Column("din", sa.String(32), primary_key=True),
        sa.Column("name", sa.String(255), nullable=False),
    )
    op.create_index("ix_directors_name", "directors", ["name"])

    op.create_table(
        "company_directors",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("company_id", sa.String(64), sa.ForeignKey("companies.company_id"), nullable=False),
        sa.Column("din", sa.String(32), sa.ForeignKey("directors.din"), nullable=False),
        sa.Column("from_date", sa.Date(), nullable=True),
        sa.Column("to_date", sa.Date(), nullable=True),
    )
    op.create_index("ix_company_directors_company_id", "company_directors", ["company_id"])
    op.create_index("ix_company_directors_din", "company_directors", ["din"])

    # synthetic_only: bank-account data is not publicly available
    op.create_table(
        "bank_accounts",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("company_id", sa.String(64), sa.ForeignKey("companies.company_id"), nullable=False),
        sa.Column("account_hash", sa.String(128), nullable=False),
        sa.Column("ifsc", sa.String(16), nullable=True),
    )
    op.create_index("ix_bank_accounts_company_id", "bank_accounts", ["company_id"])
    op.create_index("ix_bank_accounts_account_hash", "bank_accounts", ["account_hash"])

    op.create_table(
        "tenders",
        sa.Column("tender_id", sa.String(64), primary_key=True),
        sa.Column("portal", sa.String(64), nullable=False, server_default="eprocure"),
        sa.Column("title", sa.String(512), nullable=False),
        sa.Column("issuing_dept", sa.String(255), nullable=False),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("bid_open_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("n_bidders", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("template_id", sa.String(64), nullable=True),
    )

    op.create_table(
        "contracts",
        sa.Column("contract_id", sa.String(64), primary_key=True),
        sa.Column("tender_id", sa.String(64), sa.ForeignKey("tenders.tender_id"), nullable=True),
        sa.Column("scheme", sa.String(32), nullable=False, server_default="PMGSY"),
        sa.Column("state", sa.String(16), nullable=False),
        sa.Column("district", sa.String(128), nullable=False),
        sa.Column("package_no", sa.String(64), nullable=False),
        sa.Column("road_name", sa.String(255), nullable=False),
        sa.Column("road_length_km", sa.Float(), nullable=False),
        sa.Column("estimated_cost", sa.Float(), nullable=False),
        sa.Column("awarded_cost", sa.Float(), nullable=True),
        sa.Column("contractor_company_id", sa.String(64), sa.ForeignKey("companies.company_id"), nullable=True),
        sa.Column("tender_date", sa.Date(), nullable=True),
        sa.Column("award_date", sa.Date(), nullable=True),
        sa.Column("start_date", sa.Date(), nullable=True),
        sa.Column("scheduled_completion", sa.Date(), nullable=True),
        sa.Column("actual_completion", sa.Date(), nullable=True),
        sa.Column("physical_progress_pct", sa.Float(), nullable=False, server_default="0"),
        sa.Column("financial_progress_pct", sa.Float(), nullable=False, server_default="0"),
        sa.Column("status", sa.String(32), nullable=False, server_default="ongoing"),
    )
    op.create_index("ix_contracts_tender_id", "contracts", ["tender_id"])
    op.create_index("ix_contracts_state", "contracts", ["state"])
    op.create_index("ix_contracts_district", "contracts", ["district"])
    op.create_index("ix_contracts_package_no", "contracts", ["package_no"])

    op.create_table(
        "bids",
        sa.Column("bid_id", sa.String(64), primary_key=True),
        sa.Column("tender_id", sa.String(64), sa.ForeignKey("tenders.tender_id"), nullable=False),
        sa.Column("company_id", sa.String(64), sa.ForeignKey("companies.company_id"), nullable=False),
        sa.Column("bid_amount", sa.Float(), nullable=False),
        sa.Column("rank", sa.Integer(), nullable=True),
        sa.Column("is_winner", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("document_path", sa.String(512), nullable=True),
    )
    op.create_index("ix_bids_tender_id", "bids", ["tender_id"])
    op.create_index("ix_bids_company_id", "bids", ["company_id"])

    op.create_table(
        "payments",
        sa.Column("payment_id", sa.String(64), primary_key=True),
        sa.Column("contract_id", sa.String(64), sa.ForeignKey("contracts.contract_id"), nullable=False),
        sa.Column("paid_at", sa.Date(), nullable=False),
        sa.Column("amount", sa.Float(), nullable=False),
        sa.Column("cumulative_pct", sa.Float(), nullable=False),
        sa.Column("milestone", sa.String(128), nullable=True),
        sa.Column("bill_ref", sa.String(128), nullable=True),
    )
    op.create_index("ix_payments_contract_id", "payments", ["contract_id"])
    op.create_index("ix_payments_paid_at", "payments", ["paid_at"])

    geom_col_type = sa.Text()
    if is_pg:
        from geoalchemy2 import Geometry

        geom_col_type = Geometry("LINESTRING", srid=4326)

    op.create_table(
        "road_geometry",
        sa.Column("contract_id", sa.String(64), sa.ForeignKey("contracts.contract_id"), primary_key=True),
        sa.Column("geom", geom_col_type, nullable=False),
        sa.Column("source", sa.String(64), nullable=False, server_default="ommas"),
        sa.Column("confidence", sa.String(16), nullable=False, server_default="medium"),
    )

    op.create_table(
        "satellite_results",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("contract_id", sa.String(64), sa.ForeignKey("contracts.contract_id"), nullable=False),
        sa.Column("window_before", sa.String(64), nullable=True),
        sa.Column("window_after", sa.String(64), nullable=True),
        sa.Column("ndvi_change", sa.Float(), nullable=True),
        sa.Column("brightness_change", sa.Float(), nullable=True),
        sa.Column("control_ndvi_change", sa.Float(), nullable=True),
        sa.Column("result", sa.String(32), nullable=False),
        sa.Column("cloud_pct", sa.Float(), nullable=True),
        sa.Column("image_dates", json_type, nullable=True),
    )
    op.create_index("ix_satellite_results_contract_id", "satellite_results", ["contract_id"])

    op.create_table(
        "flags",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("contract_id", sa.String(64), sa.ForeignKey("contracts.contract_id"), nullable=False),
        sa.Column("module", sa.String(32), nullable=False),
        sa.Column("flag_type", sa.String(64), nullable=False),
        sa.Column("severity", sa.Integer(), nullable=False),
        sa.Column("score_contribution", sa.Float(), nullable=False),
        sa.Column("evidence", json_type, nullable=False),
        sa.Column("explanation", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_flags_contract_id", "flags", ["contract_id"])
    op.create_index("ix_flags_module", "flags", ["module"])
    op.create_index("ix_flags_flag_type", "flags", ["flag_type"])

    op.create_table(
        "risk_scores",
        sa.Column("contract_id", sa.String(64), sa.ForeignKey("contracts.contract_id"), primary_key=True),
        sa.Column("score", sa.Float(), nullable=False),
        sa.Column("version", sa.String(32), nullable=False, server_default="rules-v1"),
        sa.Column("computed_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("top_flags", json_type, nullable=False),
    )

    op.create_table(
        "data_access_log",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("user", sa.String(128), nullable=False, server_default="dashboard_auditor"),
        sa.Column("entity_type", sa.String(32), nullable=False),
        sa.Column("entity_id", sa.String(64), nullable=False),
        sa.Column("viewed_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_data_access_log_entity_type", "data_access_log", ["entity_type"])
    op.create_index("ix_data_access_log_entity_id", "data_access_log", ["entity_id"])

    op.create_table(
        "ground_truth",
        sa.Column("contract_id", sa.String(64), sa.ForeignKey("contracts.contract_id"), primary_key=True),
        sa.Column("source", sa.String(64), nullable=False),
        sa.Column("finding", sa.Text(), nullable=False),
        sa.Column("url", sa.String(512), nullable=True),
    )


def downgrade() -> None:
    for table in [
        "ground_truth",
        "data_access_log",
        "risk_scores",
        "flags",
        "satellite_results",
        "road_geometry",
        "payments",
        "bids",
        "contracts",
        "tenders",
        "bank_accounts",
        "company_directors",
        "directors",
        "companies",
    ]:
        op.drop_table(table)
