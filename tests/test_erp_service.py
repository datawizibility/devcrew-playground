import datetime
from decimal import Decimal
import uuid
import pytest

from app.db import SessionLocal, set_tenant
from app.models import Tenant, Vendor, Invoice, InvoiceLine
from app.models.erp import ErpConfig, ErpPosting
from app.services.erp.service import post_invoice_to_erp


async def test_erp_posting_success(test_database):
    async with SessionLocal() as session:
        async with session.begin():
            tenant = Tenant(name="ErpServicePassCo")
            session.add(tenant)
            await session.flush()
            await set_tenant(session, tenant.id)

            vendor = Vendor(
                tenant_id=tenant.id,
                legal_name="Precision Spares Corp",
                gstin="27AAPCS1234A1Z5",
            )
            session.add(vendor)
            await session.flush()

            invoice = Invoice(
                tenant_id=tenant.id,
                vendor_id=vendor.id,
                invoice_number="INV-ERP-PASS-01",
                invoice_date=datetime.date.today(),
                status="approved",  # Must be approved
                taxable_amount=Decimal("50000.00"),
                tax_amount=Decimal("9000.00"),
                total_amount=Decimal("59000.00"),
            )
            session.add(invoice)
            await session.flush()

            line = InvoiceLine(
                tenant_id=tenant.id,
                invoice_id=invoice.id,
                line_number=1,
                item_description="Precision Bearings",
                taxable_amount=Decimal("50000.00"),
                tax_rate=Decimal("18.00"),
                cgst_amount=Decimal("4500.00"),
                sgst_amount=Decimal("4500.00"),
                total_amount=Decimal("59000.00"),
            )
            session.add(line)

            config = ErpConfig(
                tenant_id=tenant.id,
                erp_type="TALLY_PRIME",
                adapter_name="Tally Production",
                is_active=True,
                settings={"company_name": "ErpServicePassCo"},
            )
            session.add(config)
            await session.flush()

            t_id = tenant.id
            inv_id = invoice.id
            cfg_id = config.id

    async with SessionLocal() as session:
        async with session.begin():
            await set_tenant(session, t_id)
            posting = await post_invoice_to_erp(
                session=session,
                invoice_id=inv_id,
                tenant_id=t_id,
                erp_config_id=cfg_id,
            )
            assert posting is not None
            assert posting.status == "SUCCESS"
            assert posting.erp_reference is not None

            # Check invoice status updated to "posted"
            inv = await session.get(Invoice, inv_id)
            assert inv is not None
            assert inv.status == "posted"


async def test_erp_posting_rejected_if_not_approved(test_database):
    async with SessionLocal() as session:
        async with session.begin():
            tenant = Tenant(name="ErpServiceBlockCo")
            session.add(tenant)
            await session.flush()
            await set_tenant(session, tenant.id)

            invoice = Invoice(
                tenant_id=tenant.id,
                invoice_number="INV-UNAPPROVED",
                status="pending_approval",  # Not approved yet
                total_amount=Decimal("10000.00"),
            )
            session.add(invoice)
            await session.flush()

            t_id = tenant.id
            inv_id = invoice.id

    async with SessionLocal() as session:
        async with session.begin():
            await set_tenant(session, t_id)
            with pytest.raises(ValueError, match="must be in 'approved' status"):
                await post_invoice_to_erp(
                    session=session,
                    invoice_id=inv_id,
                    tenant_id=t_id,
                )
