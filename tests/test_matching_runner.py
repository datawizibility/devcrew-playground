import datetime
from decimal import Decimal
import uuid
import pytest

from app.db import SessionLocal, set_tenant
from app.models import Tenant, Vendor, Invoice, InvoiceLine
from app.models.matching import (
    PurchaseOrder,
    PurchaseOrderLine,
    GoodsReceipt,
    GoodsReceiptLine,
    MatchRecord,
)
from app.services.matching.runner import run_matching_pipeline


async def test_matching_runner_success(test_database):
    async with SessionLocal() as session:
        async with session.begin():
            tenant = Tenant(name="RunnerPassCo")
            session.add(tenant)
            await session.flush()
            await set_tenant(session, tenant.id)

            vendor = Vendor(
                tenant_id=tenant.id,
                legal_name="Precision Spares Corp",
                gstin="27AAPCS1234A1Z5",
                pan="AAPCS1234A",
            )
            session.add(vendor)
            await session.flush()

            po = PurchaseOrder(
                tenant_id=tenant.id,
                vendor_id=vendor.id,
                po_number="PO-RUN-100",
                po_date=datetime.date(2026, 11, 1),
                total_amount=Decimal("11800.00"),
            )
            session.add(po)
            await session.flush()

            po_line = PurchaseOrderLine(
                tenant_id=tenant.id,
                po_id=po.id,
                line_number=1,
                item_code="SPARE-P10",
                item_description="Precision Bearings",
                hsn_code="84821011",
                quantity=Decimal("100.0000"),
                unit_price=Decimal("100.0000"),
                taxable_amount=Decimal("10000.00"),
                tax_rate=Decimal("18.00"),
                total_amount=Decimal("11800.00"),
            )
            session.add(po_line)

            grn = GoodsReceipt(
                tenant_id=tenant.id,
                po_id=po.id,
                vendor_id=vendor.id,
                grn_number="GRN-RUN-100",
                receipt_date=datetime.date(2026, 11, 2),
            )
            session.add(grn)
            await session.flush()

            grn_line = GoodsReceiptLine(
                tenant_id=tenant.id,
                grn_id=grn.id,
                po_line_id=po_line.id,
                line_number=1,
                item_code="SPARE-P10",
                item_description="Precision Bearings",
                quantity_received=Decimal("100.0000"),
                quantity_accepted=Decimal("100.0000"),
            )
            session.add(grn_line)

            invoice = Invoice(
                tenant_id=tenant.id,
                vendor_id=vendor.id,
                invoice_number="INV-RUN-100",
                invoice_date=datetime.date(2026, 11, 3),
                status="compliance_passed",
                taxable_amount=Decimal("10000.00"),
                total_amount=Decimal("11800.00"),
                raw_metadata={"po_number": "PO-RUN-100"},
            )
            session.add(invoice)
            await session.flush()

            inv_line = InvoiceLine(
                tenant_id=tenant.id,
                invoice_id=invoice.id,
                line_number=1,
                item_description="Precision Bearings",
                hsn_code="84821011",
                quantity=Decimal("100.0000"),
                unit_price=Decimal("100.0000"),
                taxable_amount=Decimal("10000.00"),
                tax_rate=Decimal("18.00"),
                total_amount=Decimal("11800.00"),
            )
            session.add(inv_line)
            await session.flush()

            t_id = tenant.id
            inv_id = invoice.id

    # Run matching pipeline
    async with SessionLocal() as session:
        async with session.begin():
            await set_tenant(session, t_id)
            match_rec = await run_matching_pipeline(
                session=session,
                invoice_id=inv_id,
                tenant_id=t_id,
                match_type="3_WAY",
            )
            assert match_rec is not None
            assert match_rec.status == "MATCHED"
            assert match_rec.match_type == "3_WAY"

            # Check invoice status updated to "matched"
            inv = await session.get(Invoice, inv_id)
            assert inv is not None
            assert inv.status == "matched"


async def test_matching_runner_flags_unreceived_goods(test_database):
    async with SessionLocal() as session:
        async with session.begin():
            tenant = Tenant(name="RunnerFailCo")
            session.add(tenant)
            await session.flush()
            await set_tenant(session, tenant.id)

            vendor = Vendor(
                tenant_id=tenant.id,
                legal_name="Precision Spares Corp",
                gstin="27AAPCS1234A1Z5",
                pan="AAPCS1234A",
            )
            session.add(vendor)
            await session.flush()

            po = PurchaseOrder(
                tenant_id=tenant.id,
                vendor_id=vendor.id,
                po_number="PO-RUN-200",
                po_date=datetime.date(2026, 11, 1),
                total_amount=Decimal("11800.00"),
            )
            session.add(po)
            await session.flush()

            po_line = PurchaseOrderLine(
                tenant_id=tenant.id,
                po_id=po.id,
                line_number=1,
                item_code="SPARE-P10",
                item_description="Precision Bearings",
                quantity=Decimal("100.0000"),
                unit_price=Decimal("100.0000"),
                taxable_amount=Decimal("10000.00"),
                total_amount=Decimal("11800.00"),
            )
            session.add(po_line)

            # GRN only accepted 40 items
            grn = GoodsReceipt(
                tenant_id=tenant.id,
                po_id=po.id,
                vendor_id=vendor.id,
                grn_number="GRN-RUN-200",
                receipt_date=datetime.date(2026, 11, 2),
            )
            session.add(grn)
            await session.flush()

            grn_line = GoodsReceiptLine(
                tenant_id=tenant.id,
                grn_id=grn.id,
                po_line_id=po_line.id,
                line_number=1,
                item_code="SPARE-P10",
                item_description="Precision Bearings",
                quantity_received=Decimal("40.0000"),
                quantity_accepted=Decimal("40.0000"),
            )
            session.add(grn_line)

            # Invoice billed full 100 items
            invoice = Invoice(
                tenant_id=tenant.id,
                vendor_id=vendor.id,
                invoice_number="INV-RUN-200",
                invoice_date=datetime.date(2026, 11, 3),
                status="compliance_passed",
                taxable_amount=Decimal("10000.00"),
                total_amount=Decimal("11800.00"),
                raw_metadata={"po_number": "PO-RUN-200"},
            )
            session.add(invoice)
            await session.flush()

            inv_line = InvoiceLine(
                tenant_id=tenant.id,
                invoice_id=invoice.id,
                line_number=1,
                item_description="Precision Bearings",
                quantity=Decimal("100.0000"),
                unit_price=Decimal("100.0000"),
                taxable_amount=Decimal("10000.00"),
                total_amount=Decimal("11800.00"),
            )
            session.add(inv_line)
            await session.flush()

            t_id = tenant.id
            inv_id = invoice.id

    async with SessionLocal() as session:
        async with session.begin():
            await set_tenant(session, t_id)
            match_rec = await run_matching_pipeline(
                session=session,
                invoice_id=inv_id,
                tenant_id=t_id,
                match_type="3_WAY",
            )
            assert match_rec.status == "VARIANCE"
            assert match_rec.quantity_variance == Decimal("60.0000")

            inv = await session.get(Invoice, inv_id)
            assert inv.status == "matching_failed"
