"""reconciliation period scoping and erp posting guards

Revision ID: 0012
Revises: 0011
Create Date: 2026-11-04
"""

import sqlalchemy as sa

from alembic import op

revision = "0012"
down_revision = "0011"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # 1. Add filing_period to reconciliation_records
    op.add_column("reconciliation_records", sa.Column("filing_period", sa.String(10), nullable=True))
    op.create_index("ix_reconciliation_records_filing_period", "reconciliation_records", ["filing_period"])

    # 2. Add partial unique index on erp_postings to prevent duplicate successful postings per invoice
    op.create_index(
        "uq_erp_postings_tenant_invoice_success",
        "erp_postings",
        ["tenant_id", "invoice_id"],
        unique=True,
        postgresql_where=sa.text("status = 'SUCCESS'"),
    )


def downgrade() -> None:
    op.drop_index("uq_erp_postings_tenant_invoice_success", table_name="erp_postings")
    op.drop_index("ix_reconciliation_records_filing_period", table_name="reconciliation_records")
    op.drop_column("reconciliation_records", "filing_period")
