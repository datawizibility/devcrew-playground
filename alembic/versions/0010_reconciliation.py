"""reconciliation tables with RLS

Revision ID: 0010
Revises: 0009
Create Date: 2026-11-04
"""

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB, UUID

from alembic import op

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # 1. gstr2b_entries
    op.create_table(
        "gstr2b_entries",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("tenant_id", UUID(as_uuid=True), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False),
        sa.Column("supplier_gstin", sa.String(15), nullable=False),
        sa.Column("supplier_name", sa.String(255), nullable=True),
        sa.Column("invoice_number", sa.String(100), nullable=False),
        sa.Column("invoice_date", sa.Date(), nullable=False),
        sa.Column("invoice_type", sa.String(20), nullable=False, server_default="R"),
        sa.Column("total_amount", sa.Numeric(15, 2), nullable=False, server_default="0.00"),
        sa.Column("taxable_amount", sa.Numeric(15, 2), nullable=False, server_default="0.00"),
        sa.Column("cgst_amount", sa.Numeric(15, 2), nullable=False, server_default="0.00"),
        sa.Column("sgst_amount", sa.Numeric(15, 2), nullable=False, server_default="0.00"),
        sa.Column("igst_amount", sa.Numeric(15, 2), nullable=False, server_default="0.00"),
        sa.Column("itc_available", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("filing_period", sa.String(10), nullable=True),
        sa.Column("raw_data", JSONB, nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_gstr2b_entries_tenant_id", "gstr2b_entries", ["tenant_id"])
    op.create_index("ix_gstr2b_entries_supplier_gstin", "gstr2b_entries", ["supplier_gstin"])
    op.create_index("ix_gstr2b_entries_invoice_number", "gstr2b_entries", ["invoice_number"])
    op.create_index("ix_gstr2b_entries_filing_period", "gstr2b_entries", ["filing_period"])

    op.execute("ALTER TABLE gstr2b_entries ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE gstr2b_entries FORCE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY tenant_isolation ON gstr2b_entries USING "
        "(tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)"
    )

    # 2. reconciliation_records
    op.create_table(
        "reconciliation_records",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("tenant_id", UUID(as_uuid=True), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False),
        sa.Column("invoice_id", UUID(as_uuid=True), sa.ForeignKey("invoices.id", ondelete="SET NULL"), nullable=True),
        sa.Column(
            "gstr2b_entry_id",
            UUID(as_uuid=True),
            sa.ForeignKey("gstr2b_entries.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("match_status", sa.String(30), nullable=False),
        sa.Column("tax_difference", sa.Numeric(15, 2), nullable=False, server_default="0.00"),
        sa.Column("itc_eligible", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("reconciled_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("details", JSONB, nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_reconciliation_records_tenant_id", "reconciliation_records", ["tenant_id"])
    op.create_index("ix_reconciliation_records_invoice_id", "reconciliation_records", ["invoice_id"])
    op.create_index("ix_reconciliation_records_gstr2b_entry_id", "reconciliation_records", ["gstr2b_entry_id"])
    op.create_index("ix_reconciliation_records_match_status", "reconciliation_records", ["match_status"])

    op.execute("ALTER TABLE reconciliation_records ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE reconciliation_records FORCE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY tenant_isolation ON reconciliation_records USING "
        "(tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)"
    )


def downgrade() -> None:
    op.drop_table("reconciliation_records")
    op.drop_table("gstr2b_entries")
