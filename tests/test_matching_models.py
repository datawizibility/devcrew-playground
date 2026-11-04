import datetime
from decimal import Decimal
import uuid
import pytest
from sqlalchemy import text

from app.db import SessionLocal, set_tenant
from app.models import Tenant, Vendor, Invoice
from app.models.matching import (
    PurchaseOrder,
    PurchaseOrderLine,
    GoodsReceipt,
    GoodsReceiptLine,
    MatchRecord,
    MatchingToleranceConfig,
)


async def test_matching_models_and_rls(test_database):
    async with SessionLocal() as session:
        async with session.begin():
            tenant = Tenant(name="MatchTestCo")
            session.add(tenant)
            await session.flush()
            await set_tenant(session, tenant.id)

            vendor = Vendor(
                tenant_id=tenant.id,
                legal_name="Industrial Fasteners India",
                gstin="27AAPCS1234A1Z5",
                pan="AAPCS1234A",
            )
            session.add(vendor)
            await session.flush()

            # 1. Purchase Order
            po = PurchaseOrder(
                tenant_id=tenant.id,
                vendor_id=vendor.id,
                po_number="PO-2026-1001",
                po_date=datetime.date(2026, 10, 15),
                status="OPEN",
                currency="INR",
                total_amount=Decimal("118000.00"),
            )
            session.add(po)
            await session.flush()

            po_line = PurchaseOrderLine(
                tenant_id=tenant.id,
                po_id=po.id,
                line_number=1,
                item_code="FAST-HEX-M10",
                item_description="Hex Bolt M10 x 50mm",
                hsn_code="73181500",
                quantity=Decimal("1000.0000"),
                unit_price=Decimal("100.0000"),
                taxable_amount=Decimal("100000.00"),
                tax_rate=Decimal("18.00"),
                total_amount=Decimal("118000.00"),
            )
            session.add(po_line)
            await session.flush()

            # 2. Goods Receipt
            grn = GoodsReceipt(
                tenant_id=tenant.id,
                po_id=po.id,
                vendor_id=vendor.id,
                grn_number="GRN-2026-0501",
                receipt_date=datetime.date(2026, 10, 20),
                status="ACCEPTED",
            )
            session.add(grn)
            await session.flush()

            grn_line = GoodsReceiptLine(
                tenant_id=tenant.id,
                grn_id=grn.id,
                po_line_id=po_line.id,
                line_number=1,
                item_code="FAST-HEX-M10",
                item_description="Hex Bolt M10 x 50mm",
                quantity_received=Decimal("1000.0000"),
                quantity_accepted=Decimal("1000.0000"),
                quantity_rejected=Decimal("0.0000"),
            )
            session.add(grn_line)
            await session.flush()

            # 3. Invoice
            invoice = Invoice(
                tenant_id=tenant.id,
                vendor_id=vendor.id,
                invoice_number="INV-2026-9001",
                invoice_date=datetime.date(2026, 10, 22),
                status="extracted",
                taxable_amount=Decimal("100000.00"),
                total_amount=Decimal("118000.00"),
            )
            session.add(invoice)
            await session.flush()

            # 4. Match Record
            match_rec = MatchRecord(
                tenant_id=tenant.id,
                invoice_id=invoice.id,
                po_id=po.id,
                grn_id=grn.id,
                match_type="3_WAY",
                status="MATCHED",
                price_variance=Decimal("0.00"),
                quantity_variance=Decimal("0.00"),
                tax_variance=Decimal("0.00"),
                total_variance=Decimal("0.00"),
                details={"line_matches": [{"line": 1, "status": "MATCHED"}]},
            )
            session.add(match_rec)

            # 5. Matching Tolerance Config
            tol_cfg = MatchingToleranceConfig(
                tenant_id=tenant.id,
                vendor_id=vendor.id,
                price_tolerance_pct=Decimal("2.50"),
                quantity_tolerance_pct=Decimal("1.00"),
                amount_tolerance_abs=Decimal("100.00"),
            )
            session.add(tol_cfg)
            await session.flush()

            t_id = tenant.id
            po_id = po.id
            grn_id = grn.id
            m_id = match_rec.id
            tol_id = tol_cfg.id

    # Verify retrieval within tenant context
    async with SessionLocal() as session:
        async with session.begin():
            await set_tenant(session, t_id)

            loaded_po = await session.get(PurchaseOrder, po_id)
            assert loaded_po is not None
            assert loaded_po.po_number == "PO-2026-1001"
            assert len(loaded_po.lines) == 1
            assert loaded_po.lines[0].item_code == "FAST-HEX-M10"

            loaded_grn = await session.get(GoodsReceipt, grn_id)
            assert loaded_grn is not None
            assert len(loaded_grn.lines) == 1
            assert loaded_grn.lines[0].quantity_accepted == Decimal("1000.0000")

            loaded_match = await session.get(MatchRecord, m_id)
            assert loaded_match is not None
            assert loaded_match.match_type == "3_WAY"
            assert loaded_match.status == "MATCHED"

            loaded_tol = await session.get(MatchingToleranceConfig, tol_id)
            assert loaded_tol is not None
            assert loaded_tol.price_tolerance_pct == Decimal("2.50")

    # Verify RLS prevents access without tenant context
    async with SessionLocal() as session:
        async with session.begin():
            po_rows = (await session.execute(text("SELECT id FROM purchase_orders"))).scalars().all()
            assert po_rows == []

            grn_rows = (await session.execute(text("SELECT id FROM goods_receipts"))).scalars().all()
            assert grn_rows == []

            mr_rows = (await session.execute(text("SELECT id FROM match_records"))).scalars().all()
            assert mr_rows == []
