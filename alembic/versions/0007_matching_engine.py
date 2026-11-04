"""matching engine tables with RLS

Revision ID: 0007
Revises: 0006
Create Date: 2026-11-04
"""

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB, UUID

from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # 1. purchase_orders
    op.create_table(
        "purchase_orders",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("tenant_id", UUID(as_uuid=True), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False),
        sa.Column("vendor_id", UUID(as_uuid=True), sa.ForeignKey("vendors.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("po_number", sa.String(100), nullable=False),
        sa.Column("po_date", sa.Date(), nullable=False),
        sa.Column("status", sa.String(30), nullable=False, server_default="OPEN"),
        sa.Column("currency", sa.String(3), nullable=False, server_default="INR"),
        sa.Column("total_amount", sa.Numeric(15, 2), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_purchase_orders_tenant_id", "purchase_orders", ["tenant_id"])
    op.create_index("ix_purchase_orders_vendor_id", "purchase_orders", ["vendor_id"])
    op.create_index("ix_purchase_orders_po_number", "purchase_orders", ["po_number"])
    op.create_index("ix_purchase_orders_status", "purchase_orders", ["status"])

    op.execute("ALTER TABLE purchase_orders ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE purchase_orders FORCE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY tenant_isolation ON purchase_orders USING "
        "(tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)"
    )

    # 2. purchase_order_lines
    op.create_table(
        "purchase_order_lines",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("tenant_id", UUID(as_uuid=True), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False),
        sa.Column("po_id", UUID(as_uuid=True), sa.ForeignKey("purchase_orders.id", ondelete="CASCADE"), nullable=False),
        sa.Column("line_number", sa.Integer(), nullable=False),
        sa.Column("item_code", sa.String(100), nullable=True),
        sa.Column("item_description", sa.String(500), nullable=False),
        sa.Column("hsn_code", sa.String(20), nullable=True),
        sa.Column("quantity", sa.Numeric(12, 4), nullable=False),
        sa.Column("unit_price", sa.Numeric(15, 4), nullable=False),
        sa.Column("taxable_amount", sa.Numeric(15, 2), nullable=False),
        sa.Column("tax_rate", sa.Numeric(5, 2), nullable=True),
        sa.Column("total_amount", sa.Numeric(15, 2), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_purchase_order_lines_tenant_id", "purchase_order_lines", ["tenant_id"])
    op.create_index("ix_purchase_order_lines_po_id", "purchase_order_lines", ["po_id"])
    op.create_index("ix_purchase_order_lines_item_code", "purchase_order_lines", ["item_code"])

    op.execute("ALTER TABLE purchase_order_lines ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE purchase_order_lines FORCE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY tenant_isolation ON purchase_order_lines USING "
        "(tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)"
    )

    # 3. goods_receipts
    op.create_table(
        "goods_receipts",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("tenant_id", UUID(as_uuid=True), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False),
        sa.Column("po_id", UUID(as_uuid=True), sa.ForeignKey("purchase_orders.id", ondelete="CASCADE"), nullable=False),
        sa.Column("vendor_id", UUID(as_uuid=True), sa.ForeignKey("vendors.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("grn_number", sa.String(100), nullable=False),
        sa.Column("receipt_date", sa.Date(), nullable=False),
        sa.Column("status", sa.String(30), nullable=False, server_default="RECEIVED"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_goods_receipts_tenant_id", "goods_receipts", ["tenant_id"])
    op.create_index("ix_goods_receipts_po_id", "goods_receipts", ["po_id"])
    op.create_index("ix_goods_receipts_vendor_id", "goods_receipts", ["vendor_id"])
    op.create_index("ix_goods_receipts_grn_number", "goods_receipts", ["grn_number"])

    op.execute("ALTER TABLE goods_receipts ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE goods_receipts FORCE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY tenant_isolation ON goods_receipts USING "
        "(tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)"
    )

    # 4. goods_receipt_lines
    op.create_table(
        "goods_receipt_lines",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("tenant_id", UUID(as_uuid=True), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False),
        sa.Column("grn_id", UUID(as_uuid=True), sa.ForeignKey("goods_receipts.id", ondelete="CASCADE"), nullable=False),
        sa.Column(
            "po_line_id",
            UUID(as_uuid=True),
            sa.ForeignKey("purchase_order_lines.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("line_number", sa.Integer(), nullable=False),
        sa.Column("item_code", sa.String(100), nullable=True),
        sa.Column("item_description", sa.String(500), nullable=False),
        sa.Column("quantity_received", sa.Numeric(12, 4), nullable=False),
        sa.Column("quantity_accepted", sa.Numeric(12, 4), nullable=False),
        sa.Column("quantity_rejected", sa.Numeric(12, 4), nullable=False, server_default="0.0000"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_goods_receipt_lines_tenant_id", "goods_receipt_lines", ["tenant_id"])
    op.create_index("ix_goods_receipt_lines_grn_id", "goods_receipt_lines", ["grn_id"])
    op.create_index("ix_goods_receipt_lines_po_line_id", "goods_receipt_lines", ["po_line_id"])

    op.execute("ALTER TABLE goods_receipt_lines ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE goods_receipt_lines FORCE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY tenant_isolation ON goods_receipt_lines USING "
        "(tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)"
    )

    # 5. match_records
    op.create_table(
        "match_records",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("tenant_id", UUID(as_uuid=True), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False),
        sa.Column("invoice_id", UUID(as_uuid=True), sa.ForeignKey("invoices.id", ondelete="CASCADE"), nullable=False),
        sa.Column("po_id", UUID(as_uuid=True), sa.ForeignKey("purchase_orders.id", ondelete="SET NULL"), nullable=True),
        sa.Column("grn_id", UUID(as_uuid=True), sa.ForeignKey("goods_receipts.id", ondelete="SET NULL"), nullable=True),
        sa.Column("match_type", sa.String(20), nullable=False, server_default="2_WAY"),
        sa.Column("status", sa.String(20), nullable=False, server_default="MATCHED"),
        sa.Column("price_variance", sa.Numeric(15, 2), nullable=False, server_default="0.00"),
        sa.Column("quantity_variance", sa.Numeric(12, 4), nullable=False, server_default="0.0000"),
        sa.Column("tax_variance", sa.Numeric(15, 2), nullable=False, server_default="0.00"),
        sa.Column("total_variance", sa.Numeric(15, 2), nullable=False, server_default="0.00"),
        sa.Column("details", JSONB, nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_match_records_tenant_id", "match_records", ["tenant_id"])
    op.create_index("ix_match_records_invoice_id", "match_records", ["invoice_id"])
    op.create_index("ix_match_records_po_id", "match_records", ["po_id"])
    op.create_index("ix_match_records_grn_id", "match_records", ["grn_id"])

    op.execute("ALTER TABLE match_records ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE match_records FORCE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY tenant_isolation ON match_records USING "
        "(tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)"
    )

    # 6. matching_tolerances
    op.create_table(
        "matching_tolerances",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("tenant_id", UUID(as_uuid=True), sa.ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False),
        sa.Column("vendor_id", UUID(as_uuid=True), sa.ForeignKey("vendors.id", ondelete="CASCADE"), nullable=True),
        sa.Column("price_tolerance_pct", sa.Numeric(5, 2), nullable=False, server_default="2.00"),
        sa.Column("quantity_tolerance_pct", sa.Numeric(5, 2), nullable=False, server_default="0.00"),
        sa.Column("amount_tolerance_abs", sa.Numeric(15, 2), nullable=False, server_default="50.00"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_matching_tolerances_tenant_id", "matching_tolerances", ["tenant_id"])
    op.create_index("ix_matching_tolerances_vendor_id", "matching_tolerances", ["vendor_id"])

    op.execute("ALTER TABLE matching_tolerances ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE matching_tolerances FORCE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY tenant_isolation ON matching_tolerances USING "
        "(tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)"
    )


def downgrade() -> None:
    op.drop_table("matching_tolerances")
    op.drop_table("match_records")
    op.drop_table("goods_receipt_lines")
    op.drop_table("goods_receipts")
    op.drop_table("purchase_order_lines")
    op.drop_table("purchase_orders")
