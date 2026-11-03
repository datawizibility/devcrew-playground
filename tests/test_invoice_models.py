import uuid
from decimal import Decimal
import pytest
from sqlalchemy import text

from app.db import SessionLocal, set_tenant
from app.models import Tenant, Invoice, Document, InvoiceLine


async def test_invoice_models_and_rls(test_database):
    async with SessionLocal() as session:
        async with session.begin():
            tenant = Tenant(name="InvoiceCo")
            session.add(tenant)
            await session.flush()
            await set_tenant(session, tenant.id)

            invoice = Invoice(
                tenant_id=tenant.id,
                invoice_number="INV-100",
                status="intake",
                total_amount=Decimal("1180.00"),
            )
            session.add(invoice)
            await session.flush()

            doc = Document(
                tenant_id=tenant.id,
                invoice_id=invoice.id,
                file_name="inv100.pdf",
                file_type="application/pdf",
                file_size_bytes=1024,
                content_hash="hash123",
                storage_key="inv100.pdf",
            )
            session.add(doc)

            line = InvoiceLine(
                tenant_id=tenant.id,
                invoice_id=invoice.id,
                line_number=1,
                item_description="Widget A",
                total_amount=Decimal("1180.00"),
            )
            session.add(line)
            await session.flush()
            inv_id = invoice.id

    # Verify query with tenant set
    async with SessionLocal() as session:
        async with session.begin():
            await set_tenant(session, tenant.id)
            inv = await session.get(Invoice, inv_id)
            assert inv is not None
            assert inv.invoice_number == "INV-100"

    # Verify RLS blocks query when tenant is not set
    async with SessionLocal() as session:
        async with session.begin():
            rows = (await session.execute(text("SELECT id FROM invoices"))).scalars().all()
            assert rows == []
