"""compliance_gate tables with RLS

Revision ID: 0006
Revises: 0005
Create Date: 2026-11-04
"""

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB, UUID

from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # 1. compliance_results
    op.create_table(
        "compliance_results",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("tenant_id", UUID(as_uuid=True), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False),
        sa.Column("invoice_id", UUID(as_uuid=True), sa.ForeignKey("invoices.id", ondelete="CASCADE"), nullable=False),
        sa.Column("check_code", sa.String(50), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="PASS"),
        sa.Column("severity", sa.String(20), nullable=False, server_default="BLOCK"),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("evidence", JSONB, nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_compliance_results_tenant_id", "compliance_results", ["tenant_id"])
    op.create_index("ix_compliance_results_invoice_id", "compliance_results", ["invoice_id"])
    op.create_index("ix_compliance_results_check_code", "compliance_results", ["check_code"])

    op.execute("ALTER TABLE compliance_results ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE compliance_results FORCE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY tenant_isolation ON compliance_results USING "
        "(tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)"
    )

    # 2. tds_rates
    op.create_table(
        "tds_rates",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("tenant_id", UUID(as_uuid=True), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False),
        sa.Column("section_code", sa.String(20), nullable=False),
        sa.Column("new_section_code_2025", sa.String(20), nullable=True),
        sa.Column("nature_of_payment", sa.String(100), nullable=False),
        sa.Column("rate_individual", sa.Numeric(5, 2), nullable=False),
        sa.Column("rate_company", sa.Numeric(5, 2), nullable=False),
        sa.Column("threshold_amount", sa.Numeric(15, 2), nullable=False, server_default="0.00"),
        sa.Column("effective_from", sa.Date(), nullable=False),
        sa.Column("effective_to", sa.Date(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_tds_rates_tenant_id", "tds_rates", ["tenant_id"])
    op.create_index("ix_tds_rates_section_code", "tds_rates", ["section_code"])

    op.execute("ALTER TABLE tds_rates ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE tds_rates FORCE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY tenant_isolation ON tds_rates USING "
        "(tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)"
    )

    # 3. validation_rule_configs
    op.create_table(
        "validation_rule_configs",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("tenant_id", UUID(as_uuid=True), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False),
        sa.Column("rule_code", sa.String(50), nullable=False),
        sa.Column("rule_name", sa.String(100), nullable=False),
        sa.Column("is_enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("severity", sa.String(20), nullable=False, server_default="BLOCK"),
        sa.Column("parameters", JSONB, nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_validation_rule_configs_tenant_id", "validation_rule_configs", ["tenant_id"])
    op.create_index("ix_validation_rule_configs_rule_code", "validation_rule_configs", ["rule_code"])

    op.execute("ALTER TABLE validation_rule_configs ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE validation_rule_configs FORCE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY tenant_isolation ON validation_rule_configs USING "
        "(tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)"
    )


def downgrade() -> None:
    op.drop_table("validation_rule_configs")
    op.drop_table("tds_rates")
    op.drop_table("compliance_results")
