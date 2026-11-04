import datetime
from decimal import Decimal
import uuid
import pytest

from app.db import SessionLocal, set_tenant
from app.models import Tenant, Vendor, Invoice, InvoiceLine
from app.models.compliance import ComplianceResult, ValidationRuleConfig
from app.services.compliance.runner import run_compliance_gate
from app.services.compliance.gstn import MockGSTNClient
from app.services.compliance.irp import MockIRPClient


async def test_compliance_runner_passes_clean_invoice(test_database):
    async with SessionLocal() as session:
        async with session.begin():
            tenant = Tenant(name="PassCorp")
            session.add(tenant)
            await session.flush()
            await set_tenant(session, tenant.id)

            vendor = Vendor(
                tenant_id=tenant.id,
                legal_name="Verified Supplier Ltd",
                gstin="27AAPFU0939F1ZV",
                pan="AAAPA1234F",
                is_msme=False,
            )
            session.add(vendor)
            await session.flush()

            # Intra-state invoice (Maharashtra to Maharashtra)
            invoice = Invoice(
                tenant_id=tenant.id,
                vendor_id=vendor.id,
                invoice_number="INV-PASS-001",
                invoice_date=datetime.date.today(),
                status="extracted",
                is_e_invoice=False,
                taxable_amount=Decimal("100000.00"),
                tax_amount=Decimal("18000.00"),
                total_amount=Decimal("118000.00"),
                raw_metadata={"recipient_gstin": "27AABCR1234A1Z1"},  # Both 27 MH
            )
            session.add(invoice)
            await session.flush()

            line = InvoiceLine(
                tenant_id=tenant.id,
                invoice_id=invoice.id,
                line_number=1,
                item_description="Engineering Services",
                hsn_code="998311",
                taxable_amount=Decimal("100000.00"),
                tax_rate=Decimal("18.00"),
                cgst_amount=Decimal("9000.00"),
                sgst_amount=Decimal("9000.00"),
                igst_amount=Decimal("0.00"),
                total_amount=Decimal("118000.00"),
            )
            session.add(line)
            await session.flush()
            inv_id = invoice.id
            tenant_id = tenant.id

    # Run compliance gate
    async with SessionLocal() as session:
        async with session.begin():
            await set_tenant(session, tenant_id)
            results = await run_compliance_gate(
                session=session,
                invoice_id=inv_id,
                tenant_id=tenant_id,
                gstn_client=MockGSTNClient(),
                irp_client=MockIRPClient(),
            )
            assert len(results) > 0
            # All block-level checks should pass
            assert all(r.status != "FAIL" for r in results if r.severity == "BLOCK")

            # Check invoice status updated to compliance_passed
            inv = await session.get(Invoice, inv_id)
            assert inv is not None
            assert inv.status == "compliance_passed"


async def test_compliance_runner_blocks_on_cancelled_gstin(test_database):
    async with SessionLocal() as session:
        async with session.begin():
            tenant = Tenant(name="FailCorp")
            session.add(tenant)
            await session.flush()
            await set_tenant(session, tenant.id)

            vendor = Vendor(
                tenant_id=tenant.id,
                legal_name="Defunct Supplier Ltd",
                gstin="27AAPFU0939F1ZV",
                pan="AAAPA1234F",
            )
            session.add(vendor)
            await session.flush()

            invoice = Invoice(
                tenant_id=tenant.id,
                vendor_id=vendor.id,
                invoice_number="INV-FAIL-001",
                invoice_date=datetime.date.today(),
                status="extracted",
                taxable_amount=Decimal("50000.00"),
                total_amount=Decimal("59000.00"),
                raw_metadata={"recipient_gstin": "27AABCR1234A1Z1"},
            )
            session.add(invoice)
            await session.flush()
            inv_id = invoice.id
            tenant_id = tenant.id

    # Configure mock GSTN client with cancelled GSTIN
    mock_gstn = MockGSTNClient()
    mock_gstn.set_status("27AAPFU0939F1ZV", status="CANCELLED", is_active=False)

    async with SessionLocal() as session:
        async with session.begin():
            await set_tenant(session, tenant_id)
            results = await run_compliance_gate(
                session=session,
                invoice_id=inv_id,
                tenant_id=tenant_id,
                gstn_client=mock_gstn,
                irp_client=MockIRPClient(),
            )

            # GSTIN status check should fail with BLOCK severity
            gstin_fail = next(r for r in results if r.check_code == "GSTIN_STATUS")
            assert gstin_fail.status == "FAIL"
            assert gstin_fail.severity == "BLOCK"

            # Invoice should be transitioned to compliance_failed
            inv = await session.get(Invoice, inv_id)
            assert inv is not None
            assert inv.status == "compliance_failed"


async def test_compliance_runner_blocks_on_msme_breach(test_database):
    async with SessionLocal() as session:
        async with session.begin():
            tenant = Tenant(name="MsmeCorp")
            session.add(tenant)
            await session.flush()
            await set_tenant(session, tenant.id)

            vendor = Vendor(
                tenant_id=tenant.id,
                legal_name="Small Tech Works",
                gstin="27AAPFU0939F1ZV",
                pan="AAAPA1234F",
                is_msme=True,
                udyam_number="UDYAM-MH-01-0011223",
            )
            session.add(vendor)
            await session.flush()

            # Invoice dated 60 days ago -> breached MSME 45-day cap
            old_date = datetime.date.today() - datetime.timedelta(days=60)
            invoice = Invoice(
                tenant_id=tenant.id,
                vendor_id=vendor.id,
                invoice_number="INV-MSME-001",
                invoice_date=old_date,
                status="extracted",
                taxable_amount=Decimal("20000.00"),
                total_amount=Decimal("23600.00"),
                raw_metadata={"recipient_gstin": "27AABCR1234A1Z1"},
            )
            session.add(invoice)
            await session.flush()
            inv_id = invoice.id
            tenant_id = tenant.id

    async with SessionLocal() as session:
        async with session.begin():
            await set_tenant(session, tenant_id)
            results = await run_compliance_gate(
                session=session,
                invoice_id=inv_id,
                tenant_id=tenant_id,
                gstn_client=MockGSTNClient(),
                irp_client=MockIRPClient(),
            )

            msme_res = next(r for r in results if r.check_code == "MSME_43BH")
            assert msme_res.status == "FAIL"
            assert msme_res.severity == "BLOCK"

            inv = await session.get(Invoice, inv_id)
            assert inv.status == "compliance_failed"
