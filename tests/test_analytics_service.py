import datetime
from decimal import Decimal
import uuid
import pytest

from app.db import SessionLocal, set_tenant
from app.models import Invoice, InvoiceLine, Tenant, Vendor
from app.models.compliance import ComplianceResult
from app.services.analytics import (
    get_ap_aging_summary,
    get_ap_queue_overview,
    get_statutory_compliance_analytics,
)


@pytest.mark.asyncio
async def test_get_ap_queue_overview(test_database):
    async with SessionLocal() as session:
        async with session.begin():
            tenant = Tenant(name="Analytics Corp 1")
            session.add(tenant)
            await session.flush()
            await set_tenant(session, tenant.id)

            # Invoices in different lifecycle states
            inv1 = Invoice(
                tenant_id=tenant.id,
                invoice_number="INV-Q-01",
                invoice_date=datetime.date(2026, 11, 1),
                status="extracted",
                is_e_invoice=True,  # touchless
                total_amount=Decimal("10000.00"),
                raw_metadata={},
            )
            inv2 = Invoice(
                tenant_id=tenant.id,
                invoice_number="INV-Q-02",
                invoice_date=datetime.date(2026, 11, 2),
                status="compliance_passed",
                is_e_invoice=False,
                total_amount=Decimal("20000.00"),
                raw_metadata={"template_matched": True},  # touchless
            )
            inv3 = Invoice(
                tenant_id=tenant.id,
                invoice_number="INV-Q-03",
                invoice_date=datetime.date(2026, 11, 3),
                status="approved",
                is_e_invoice=False,
                total_amount=Decimal("30000.00"),
                raw_metadata={},
            )
            inv4 = Invoice(
                tenant_id=tenant.id,
                invoice_number="INV-Q-04",
                invoice_date=datetime.date(2026, 11, 4),
                status="rejected",
                is_e_invoice=False,
                total_amount=Decimal("5000.00"),
                raw_metadata={},
            )
            session.add_all([inv1, inv2, inv3, inv4])
            await session.flush()

            overview = await get_ap_queue_overview(session, tenant.id)

            assert overview.total_invoices == 4
            assert overview.total_payable_amount == Decimal("60000.00")  # excludes rejected
            assert overview.by_status["extracted"].count == 1
            assert overview.by_status["extracted"].total_amount == Decimal("10000.00")
            assert overview.by_status["compliance_passed"].count == 1
            assert overview.by_status["approved"].count == 1
            assert overview.by_status["rejected"].count == 1

            # Touchless rate: 2 out of 4 invoices = 50.00%
            assert overview.touchless.total_invoices == 4
            assert overview.touchless.touchless_invoices == 2
            assert overview.touchless.touchless_rate_pct == Decimal("50.00")


@pytest.mark.asyncio
async def test_get_ap_aging_summary(test_database):
    async with SessionLocal() as session:
        async with session.begin():
            tenant = Tenant(name="Aging Corp")
            session.add(tenant)
            await session.flush()
            await set_tenant(session, tenant.id)

            as_of_date = datetime.date(2026, 11, 1)

            # Bucket 0-15 days: 5 days old
            inv1 = Invoice(
                tenant_id=tenant.id,
                invoice_number="INV-AGE-1",
                invoice_date=as_of_date - datetime.timedelta(days=5),
                status="matched",
                total_amount=Decimal("15000.00"),
            )
            # Bucket 16-30 days: 20 days old
            inv2 = Invoice(
                tenant_id=tenant.id,
                invoice_number="INV-AGE-2",
                invoice_date=as_of_date - datetime.timedelta(days=20),
                status="pending_approval",
                total_amount=Decimal("25000.00"),
            )
            # Bucket 31-45 days: 35 days old
            inv3 = Invoice(
                tenant_id=tenant.id,
                invoice_number="INV-AGE-3",
                invoice_date=as_of_date - datetime.timedelta(days=35),
                status="compliance_passed",
                total_amount=Decimal("35000.00"),
            )
            # Bucket 46-60 days: 50 days old
            inv4 = Invoice(
                tenant_id=tenant.id,
                invoice_number="INV-AGE-4",
                invoice_date=as_of_date - datetime.timedelta(days=50),
                status="extracted",
                total_amount=Decimal("45000.00"),
            )
            # Bucket over 60 days: 80 days old
            inv5 = Invoice(
                tenant_id=tenant.id,
                invoice_number="INV-AGE-5",
                invoice_date=as_of_date - datetime.timedelta(days=80),
                status="approved",
                total_amount=Decimal("55000.00"),
            )
            # Rejected invoice should be excluded
            inv_rej = Invoice(
                tenant_id=tenant.id,
                invoice_number="INV-AGE-REJ",
                invoice_date=as_of_date - datetime.timedelta(days=10),
                status="rejected",
                total_amount=Decimal("99999.00"),
            )

            session.add_all([inv1, inv2, inv3, inv4, inv5, inv_rej])
            await session.flush()

            aging = await get_ap_aging_summary(session, tenant.id, as_of_date=as_of_date)

            assert aging.total_count == 5
            assert aging.total_amount == Decimal("175000.00")
            assert aging.buckets["0_15_days"].count == 1
            assert aging.buckets["0_15_days"].total_amount == Decimal("15000.00")
            assert aging.buckets["16_30_days"].count == 1
            assert aging.buckets["16_30_days"].total_amount == Decimal("25000.00")
            assert aging.buckets["31_45_days"].count == 1
            assert aging.buckets["31_45_days"].total_amount == Decimal("35000.00")
            assert aging.buckets["46_60_days"].count == 1
            assert aging.buckets["46_60_days"].total_amount == Decimal("45000.00")
            assert aging.buckets["over_60_days"].count == 1
            assert aging.buckets["over_60_days"].total_amount == Decimal("55000.00")


@pytest.mark.asyncio
async def test_get_statutory_compliance_analytics(test_database):
    async with SessionLocal() as session:
        async with session.begin():
            tenant = Tenant(name="Statutory Corp")
            session.add(tenant)
            await session.flush()
            await set_tenant(session, tenant.id)

            as_of_date = datetime.date(2026, 11, 1)

            # Vendor 1: MSME Vendor
            vendor_msme = Vendor(
                tenant_id=tenant.id,
                legal_name="Micro Enterprises Ltd",
                gstin="27ABCDE1234F1Z5",
                pan="ABCDE1234F",
                is_msme=True,
                udyam_number="UDYAM-MH-01-0012345",
            )
            # Vendor 2: Regular Non-MSME Vendor
            vendor_reg = Vendor(
                tenant_id=tenant.id,
                legal_name="Mega Corp Ltd",
                gstin="27XYZAB9876C1Z2",
                pan="XYZAB9876C",
                is_msme=False,
            )
            session.add_all([vendor_msme, vendor_reg])
            await session.flush()

            # MSME Invoice 1: Safe (> 7 days remaining, e.g. 10 days old with 45 day limit = 35 days remaining)
            inv_msme_safe = Invoice(
                tenant_id=tenant.id,
                vendor_id=vendor_msme.id,
                invoice_number="INV-MSME-SAFE",
                invoice_date=as_of_date - datetime.timedelta(days=10),
                status="extracted",
                total_amount=Decimal("10000.00"),
                taxable_amount=Decimal("8474.58"),
                tax_amount=Decimal("1525.42"),
            )
            # MSME Invoice 2: Warning (<= 7 days remaining, e.g. 40 days old with 45 day limit = 5 days remaining)
            inv_msme_warn = Invoice(
                tenant_id=tenant.id,
                vendor_id=vendor_msme.id,
                invoice_number="INV-MSME-WARN",
                invoice_date=as_of_date - datetime.timedelta(days=40),
                status="pending_approval",
                total_amount=Decimal("20000.00"),
                taxable_amount=Decimal("16949.15"),
                tax_amount=Decimal("3050.85"),
            )
            # MSME Invoice 3: Breached (< 0 days remaining, e.g. 50 days old with 45 day limit = -5 days remaining)
            inv_msme_breach = Invoice(
                tenant_id=tenant.id,
                vendor_id=vendor_msme.id,
                invoice_number="INV-MSME-BREACH",
                invoice_date=as_of_date - datetime.timedelta(days=50),
                status="approved",
                total_amount=Decimal("30000.00"),
                taxable_amount=Decimal("25423.73"),
                tax_amount=Decimal("4576.27"),
            )

            # Invoice 4: Compliance Failed -> ITC at Risk
            inv_fail = Invoice(
                tenant_id=tenant.id,
                vendor_id=vendor_reg.id,
                invoice_number="INV-ITC-RISK",
                invoice_date=as_of_date - datetime.timedelta(days=5),
                status="compliance_failed",
                total_amount=Decimal("11800.00"),
                taxable_amount=Decimal("10000.00"),
                tax_amount=Decimal("1800.00"),
            )
            session.add_all([inv_msme_safe, inv_msme_warn, inv_msme_breach, inv_fail])
            await session.flush()

            line_fail = InvoiceLine(
                tenant_id=tenant.id,
                invoice_id=inv_fail.id,
                line_number=1,
                item_description="Consulting Service",
                taxable_amount=Decimal("10000.00"),
                cgst_amount=Decimal("900.00"),
                sgst_amount=Decimal("900.00"),
                igst_amount=Decimal("0.00"),
                total_amount=Decimal("11800.00"),
            )
            session.add(line_fail)

            # TDS compliance results on invoices
            res_tds1 = ComplianceResult(
                tenant_id=tenant.id,
                invoice_id=inv_msme_safe.id,
                check_code="TDS_APPLICABILITY",
                status="PASS",
                severity="WARN",
                message="TDS calculated",
                evidence={"section_code": "194C", "tds_amount": "169.49"},
            )
            res_tds2 = ComplianceResult(
                tenant_id=tenant.id,
                invoice_id=inv_msme_warn.id,
                check_code="TDS_APPLICABILITY",
                status="PASS",
                severity="WARN",
                message="TDS calculated",
                evidence={"section_code": "194J", "tds_amount": "1694.92"},
            )
            session.add_all([res_tds1, res_tds2])
            await session.flush()

            stat = await get_statutory_compliance_analytics(session, tenant.id, as_of_date=as_of_date)

            # MSME breakdown
            assert stat.msme_countdown.safe_count == 1
            assert stat.msme_countdown.safe_amount == Decimal("10000.00")
            assert stat.msme_countdown.warning_count == 1
            assert stat.msme_countdown.warning_amount == Decimal("20000.00")
            assert stat.msme_countdown.breached_count == 1
            assert stat.msme_countdown.breached_amount == Decimal("30000.00")
            assert stat.msme_countdown.total_msme_liability == Decimal("60000.00")

            # ITC at Risk
            assert stat.itc_at_risk.at_risk_invoices_count == 1
            assert stat.itc_at_risk.cgst_at_risk == Decimal("900.00")
            assert stat.itc_at_risk.sgst_at_risk == Decimal("900.00")
            assert stat.itc_at_risk.igst_at_risk == Decimal("0.00")
            assert stat.itc_at_risk.total_itc_at_risk == Decimal("1800.00")

            # TDS Quarterly breakdown
            tds_map = {item.section_code: item for item in stat.tds_quarterly}
            assert "194C" in tds_map
            assert tds_map["194C"].total_withheld == Decimal("169.49")
            assert tds_map["194C"].invoices_count == 1
            assert "194J" in tds_map
            assert tds_map["194J"].total_withheld == Decimal("1694.92")
            assert tds_map["194J"].invoices_count == 1
