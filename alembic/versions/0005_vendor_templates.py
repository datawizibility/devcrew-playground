"""vendor_templates with RLS

Revision ID: 0005
Revises: 0004
Create Date: 2026-11-04
"""

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB, UUID

from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "vendor_templates",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("tenant_id", UUID(as_uuid=True), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False),
        sa.Column("vendor_id", UUID(as_uuid=True), sa.ForeignKey("vendors.id", ondelete="CASCADE"), nullable=False),
        sa.Column("template_name", sa.String(255), nullable=False, server_default="Default Layout"),
        sa.Column("layout_signature", sa.String(128), nullable=False),
        sa.Column(
            "sample_document_id", UUID(as_uuid=True), sa.ForeignKey("documents.id", ondelete="SET NULL"), nullable=True
        ),
        sa.Column("confirmation_count", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("is_trusted", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("field_rules", JSONB, nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_vendor_templates_tenant_id", "vendor_templates", ["tenant_id"])
    op.create_index("ix_vendor_templates_vendor_id", "vendor_templates", ["vendor_id"])
    op.create_index("ix_vendor_templates_layout_signature", "vendor_templates", ["layout_signature"])

    op.execute("ALTER TABLE vendor_templates ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE vendor_templates FORCE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY tenant_isolation ON vendor_templates USING "
        "(tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)"
    )


def downgrade() -> None:
    op.drop_table("vendor_templates")
