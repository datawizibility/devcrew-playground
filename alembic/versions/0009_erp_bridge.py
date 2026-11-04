"""erp bridge tables with RLS

Revision ID: 0009
Revises: 0008
Create Date: 2026-11-04
"""

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB, UUID

from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # 1. erp_configs
    op.create_table(
        "erp_configs",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("tenant_id", UUID(as_uuid=True), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False),
        sa.Column("erp_type", sa.String(30), nullable=False, server_default="GENERIC_CSV"),
        sa.Column("adapter_name", sa.String(100), nullable=False, server_default="Default ERP Adapter"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("settings", JSONB, nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_erp_configs_tenant_id", "erp_configs", ["tenant_id"])
    op.create_index("ix_erp_configs_erp_type", "erp_configs", ["erp_type"])

    op.execute("ALTER TABLE erp_configs ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE erp_configs FORCE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY tenant_isolation ON erp_configs USING "
        "(tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)"
    )

    # 2. erp_postings
    op.create_table(
        "erp_postings",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("tenant_id", UUID(as_uuid=True), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False),
        sa.Column("invoice_id", UUID(as_uuid=True), sa.ForeignKey("invoices.id", ondelete="CASCADE"), nullable=False),
        sa.Column(
            "erp_config_id", UUID(as_uuid=True), sa.ForeignKey("erp_configs.id", ondelete="SET NULL"), nullable=True
        ),
        sa.Column("status", sa.String(30), nullable=False, server_default="PENDING"),
        sa.Column("erp_reference", sa.String(100), nullable=True),
        sa.Column("payload", JSONB, nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("response", JSONB, nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("posted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_erp_postings_tenant_id", "erp_postings", ["tenant_id"])
    op.create_index("ix_erp_postings_invoice_id", "erp_postings", ["invoice_id"])
    op.create_index("ix_erp_postings_status", "erp_postings", ["status"])
    op.create_index("ix_erp_postings_erp_reference", "erp_postings", ["erp_reference"])

    op.execute("ALTER TABLE erp_postings ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE erp_postings FORCE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY tenant_isolation ON erp_postings USING "
        "(tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)"
    )


def downgrade() -> None:
    op.drop_table("erp_postings")
    op.drop_table("erp_configs")
