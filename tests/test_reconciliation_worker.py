import datetime
from decimal import Decimal
import uuid
import pytest

from app.db import SessionLocal, set_tenant
from app.models import Invoice, Tenant, Vendor
from app.services.reconciliation.worker import (
    run_nightly_ops_batch,
    scan_msme_escalations,
)


@pytest.mark.asyncio
async def test_scan_msme_escalations(test_database):
    async with SessionLocal() as session:
        async with session.begin():
            tenant = Tenant(name="Worker MSME Corp")
            session.add(tenant)
            await session.flush()
            await set_tenant(session, tenant.id)

            as_of_date = datetime.date(2026, 11, 1)

            vendor_msme = Vendor(
                tenant_id=tenant.id,
                legal_name="Micro Precision Gears",
                gstin="27AAPCS1111A1Z0",
                is_msme=True,
            )
            session.add(vendor_msme)
            await session.flush()

            # 1. Breached invoice (50 days old, max 45 days)
            inv_breached = Invoice(
                tenant_id=tenant.id,
                vendor_id=vendor_msme.id,
                invoice_number="INV-MSME-B1",
                invoice_date=as_of_date - datetime.timedelta(days=50),
                status="approved",
                total_amount=Decimal("50000.00"),
            )
            # 2. Warning invoice (40 days old, 5 days remaining)
            inv_warning = Invoice(
                tenant_id=tenant.id,
                vendor_id=vendor_msme.id,
                invoice_number="INV-MSME-W1",
                invoice_date=as_of_date - datetime.timedelta(days=40),
                status="pending_approval",
                total_amount=Decimal("30000.00"),
            )
            # 3. Safe invoice (10 days old, 35 days remaining)
            inv_safe = Invoice(
                tenant_id=tenant.id,
                vendor_id=vendor_msme.id,
                invoice_number="INV-MSME-S1",
                invoice_date=as_of_date - datetime.timedelta(days=10),
                status="extracted",
                total_amount=Decimal("20000.00"),
            )
            session.add_all([inv_breached, inv_warning, inv_safe])
            await session.flush()

            report = await scan_msme_escalations(session, tenant.id, as_of_date=as_of_date)

            assert report.total_scanned == 3
            assert report.breached_count == 1
            assert report.warning_count == 1
            assert len(report.alerts) == 2

            alert_types = {a.status: a for a in report.alerts}
            assert "BREACHED" in alert_types
            assert alert_types["BREACHED"].invoice_number == "INV-MSME-B1"
            assert alert_types["BREACHED"].days_remaining < 0

            assert "WARNING" in alert_types
            assert alert_types["WARNING"].invoice_number == "INV-MSME-W1"
            assert 0 <= alert_types["WARNING"].days_remaining <= 7


@pytest.mark.asyncio
async def test_run_nightly_ops_batch(test_database):
    async with SessionLocal() as session:
        async with session.begin():
            tenant = Tenant(name="Nightly Batch Corp")
            session.add(tenant)
            await session.flush()
            await set_tenant(session, tenant.id)

            vendor = Vendor(
                tenant_id=tenant.id,
                legal_name="Nightly Supplies",
                gstin="27AAPCS2222A1Z9",
                is_msme=True,
            )
            session.add(vendor)
            await session.flush()

            inv = Invoice(
                tenant_id=tenant.id,
                vendor_id=vendor.id,
                invoice_number="INV-NIGHT-01",
                invoice_date=datetime.date.today(),
                status="approved",
                total_amount=Decimal("11800.00"),
                tax_amount=Decimal("1800.00"),
            )
            session.add(inv)
            await session.flush()

            batch_res = await run_nightly_ops_batch(session, tenant.id)
            assert "reconciliation" in batch_res
            assert "msme_escalation" in batch_res
            assert batch_res["reconciliation"]["total_reconciled"] == 1
            assert batch_res["msme_escalation"]["total_scanned"] == 1
