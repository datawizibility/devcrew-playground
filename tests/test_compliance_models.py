import datetime
from decimal import Decimal
import uuid
import pytest
from sqlalchemy import text

from app.db import SessionLocal, set_tenant
from app.models import Tenant, Vendor, Invoice
from app.models.compliance import ComplianceResult, TdsRateTable, ValidationRuleConfig


async def test_compliance_models_and_rls(test_database):
    async with SessionLocal() as session:
        async with session.begin():
            tenant = Tenant(name="ComplianceCorp")
            session.add(tenant)
            await session.flush()
            await set_tenant(session, tenant.id)

            vendor = Vendor(
                tenant_id=tenant.id,
                legal_name="Apex Logistics Ltd",
                gstin="27AAACA1234A1Z5",
                pan="AAACA1234A",
                is_msme=True,
                udyam_number="UDYAM-MH-01-0001234",
            )
            session.add(vendor)
            await session.flush()

            invoice = Invoice(
                tenant_id=tenant.id,
                vendor_id=vendor.id,
                invoice_number="INV-2026-001",
                invoice_date=datetime.date(2026, 11, 1),
                total_amount=Decimal("118000.00"),
                taxable_amount=Decimal("100000.00"),
                tax_amount=Decimal("18000.00"),
                status="extracted",
            )
            session.add(invoice)
            await session.flush()

            # 1. Create ComplianceResult
            comp_res = ComplianceResult(
                tenant_id=tenant.id,
                invoice_id=invoice.id,
                check_code="GSTIN_STATUS",
                status="PASS",
                severity="BLOCK",
                message="GSTIN 27AAACA1234A1Z5 is Active on GSTN.",
                evidence={"gstin": "27AAACA1234A1Z5", "gstn_status": "Active"},
            )
            session.add(comp_res)

            # 2. Create TdsRateTable
            tds_rate = TdsRateTable(
                tenant_id=tenant.id,
                section_code="194C",
                new_section_code_2025="393(1)(a)",
                nature_of_payment="Payment to Contractors",
                rate_individual=Decimal("1.00"),
                rate_company=Decimal("2.00"),
                threshold_amount=Decimal("30000.00"),
                effective_from=datetime.date(2025, 4, 1),
            )
            session.add(tds_rate)

            # 3. Create ValidationRuleConfig
            rule_cfg = ValidationRuleConfig(
                tenant_id=tenant.id,
                rule_code="MSME_43BH",
                rule_name="MSME 45-day payment deadline guard",
                is_enabled=True,
                severity="BLOCK",
                parameters={"max_payment_days": 45},
            )
            session.add(rule_cfg)
            await session.flush()

            inv_id = invoice.id
            res_id = comp_res.id
            tds_id = tds_rate.id
            rule_id = rule_cfg.id

    # Verify retrieval within tenant context
    async with SessionLocal() as session:
        async with session.begin():
            await set_tenant(session, tenant.id)
            cr = await session.get(ComplianceResult, res_id)
            assert cr is not None
            assert cr.check_code == "GSTIN_STATUS"
            assert cr.status == "PASS"
            assert cr.evidence["gstn_status"] == "Active"

            tr = await session.get(TdsRateTable, tds_id)
            assert tr is not None
            assert tr.section_code == "194C"
            assert tr.rate_individual == Decimal("1.00")

            rc = await session.get(ValidationRuleConfig, rule_id)
            assert rc is not None
            assert rc.rule_code == "MSME_43BH"
            assert rc.parameters["max_payment_days"] == 45

            # Verify relationship on Invoice
            inv = await session.get(Invoice, inv_id)
            assert inv is not None
            # Need to populate or verify relationship
            assert len(inv.compliance_results) >= 1
            assert inv.compliance_results[0].check_code == "GSTIN_STATUS"

    # Verify RLS prevents access without tenant context
    async with SessionLocal() as session:
        async with session.begin():
            cr_rows = (await session.execute(text("SELECT id FROM compliance_results"))).scalars().all()
            assert cr_rows == []

            tr_rows = (await session.execute(text("SELECT id FROM tds_rates"))).scalars().all()
            assert tr_rows == []

            rc_rows = (await session.execute(text("SELECT id FROM validation_rule_configs"))).scalars().all()
            assert rc_rows == []
