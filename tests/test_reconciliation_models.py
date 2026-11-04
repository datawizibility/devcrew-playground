import datetime
from decimal import Decimal
import uuid
import pytest
from sqlalchemy import select

from app.db import SessionLocal, set_tenant
from app.models import Invoice, Tenant
from app.models.reconciliation import Gstr2bEntry, ReconciliationRecord


@pytest.mark.asyncio
async def test_reconciliation_models_and_rls(test_database):
    async with SessionLocal() as session:
        async with session.begin():
            # Tenant A
            tenant_a = Tenant(name="Tenant Reconcile A")
            tenant_b = Tenant(name="Tenant Reconcile B")
            session.add_all([tenant_a, tenant_b])
            await session.flush()

            # Set context to Tenant A
            await set_tenant(session, tenant_a.id)

            inv_a = Invoice(
                tenant_id=tenant_a.id,
                invoice_number="INV-REC-A-01",
                invoice_date=datetime.date(2026, 11, 1),
                total_amount=Decimal("11800.00"),
                taxable_amount=Decimal("10000.00"),
                tax_amount=Decimal("1800.00"),
            )
            session.add(inv_a)
            await session.flush()

            entry_a = Gstr2bEntry(
                tenant_id=tenant_a.id,
                supplier_gstin="27AAPCS1234A1Z5",
                supplier_name="Alpha Tech Pvt Ltd",
                invoice_number="INV-REC-A-01",
                invoice_date=datetime.date(2026, 11, 1),
                invoice_type="R",
                total_amount=Decimal("11800.00"),
                taxable_amount=Decimal("10000.00"),
                cgst_amount=Decimal("900.00"),
                sgst_amount=Decimal("900.00"),
                igst_amount=Decimal("0.00"),
                itc_available=True,
                filing_period="11-2026",
            )
            session.add(entry_a)
            await session.flush()

            rec_a = ReconciliationRecord(
                tenant_id=tenant_a.id,
                invoice_id=inv_a.id,
                gstr2b_entry_id=entry_a.id,
                match_status="EXACT_MATCH",
                tax_difference=Decimal("0.00"),
                itc_eligible=True,
                details={"verified": True},
            )
            session.add(rec_a)
            await session.flush()

            # Set context to Tenant B
            await set_tenant(session, tenant_b.id)

            entry_b = Gstr2bEntry(
                tenant_id=tenant_b.id,
                supplier_gstin="29XYZAB5678B2Z1",
                supplier_name="Beta Logistics Ltd",
                invoice_number="INV-REC-B-01",
                invoice_date=datetime.date(2026, 11, 2),
                total_amount=Decimal("5900.00"),
                taxable_amount=Decimal("5000.00"),
                cgst_amount=Decimal("0.00"),
                sgst_amount=Decimal("0.00"),
                igst_amount=Decimal("900.00"),
                filing_period="11-2026",
            )
            session.add(entry_b)
            await session.flush()

            # When querying as Tenant B, only entry_b should be visible
            b_entries = (await session.execute(select(Gstr2bEntry))).scalars().all()
            assert len(b_entries) == 1
            assert b_entries[0].invoice_number == "INV-REC-B-01"

            b_recs = (await session.execute(select(ReconciliationRecord))).scalars().all()
            assert len(b_recs) == 0

            # Switch back to Tenant A
            await set_tenant(session, tenant_a.id)
            a_entries = (await session.execute(select(Gstr2bEntry))).scalars().all()
            assert len(a_entries) == 1
            assert a_entries[0].invoice_number == "INV-REC-A-01"

            a_recs = (await session.execute(select(ReconciliationRecord))).scalars().all()
            assert len(a_recs) == 1
            assert a_recs[0].match_status == "EXACT_MATCH"
            assert a_recs[0].invoice_id == inv_a.id
