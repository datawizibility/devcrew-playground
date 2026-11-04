import datetime
from decimal import Decimal

import pytest

from app.db import SessionLocal, set_tenant
from app.models import Invoice, InvoiceLine, Tenant, Vendor
from app.models.compliance import TdsRateTable
from app.services.compliance.runner import run_compliance_gate


@pytest.fixture
async def compliance_qc_setup(test_database):
    async with SessionLocal() as session:
        async with session.begin():
            tenant = Tenant(name="Statutory Precision Corp")
            session.add(tenant)
            await session.flush()
            await set_tenant(session, tenant.id)

            # Gujarat Vendor (State code 24)
            vendor_gujarat = Vendor(
                tenant_id=tenant.id,
                legal_name="Gujarat Tech Works Pvt Ltd",
                gstin="24AAACG1234A1Z5",
                pan="AAACG1234A",  # Company PAN (4th char C)
            )
            # Maharashtra Vendor (State code 27)
            vendor_mh = Vendor(
                tenant_id=tenant.id,
                legal_name="Mumbai Advisory Services",
                gstin="27AAACM1234A1Z8",
                pan="AAACM1234A",  # Company PAN
            )
            session.add_all([vendor_gujarat, vendor_mh])
            await session.flush()

            # Seed tenant TdsRateTable for 194J (Professional fees: 10% company, threshold 30,000)
            tds_194j = TdsRateTable(
                tenant_id=tenant.id,
                section_code="194J",
                nature_of_payment="Professional Services",
                rate_individual=Decimal("10.00"),
                rate_company=Decimal("10.00"),
                threshold_amount=Decimal("30000.00"),
                effective_from=datetime.date(2025, 4, 1),
            )
            session.add(tds_194j)
            await session.flush()

            t_id = tenant.id
            v_guj_id = vendor_gujarat.id
            v_mh_id = vendor_mh.id

    return {
        "tenant_id": t_id,
        "vendor_gujarat_id": v_guj_id,
        "vendor_mh_id": v_mh_id,
    }


@pytest.mark.asyncio
async def test_c6_pos_tax_type_check_fires_from_extraction_metadata(compliance_qc_setup):
    """C6: POS check must resolve recipient GSTIN from header.buyer_gstin.value and flag mismatch."""
    setup = compliance_qc_setup
    tenant_id = setup["tenant_id"]

    async with SessionLocal() as session:
        async with session.begin():
            await set_tenant(session, tenant_id)

            # Recipient is in Maharashtra (27), Supplier is Gujarat (24) -> Interstate (IGST required)
            # But invoice incorrectly charged CGST + SGST (Intrastate tax)
            inv = Invoice(
                tenant_id=tenant_id,
                vendor_id=setup["vendor_gujarat_id"],
                invoice_number="INV-POS-EXT-01",
                invoice_date=datetime.date.today(),
                status="extracted",
                taxable_amount=Decimal("100000.00"),
                tax_amount=Decimal("18000.00"),
                total_amount=Decimal("118000.00"),
                raw_metadata={
                    "header": {
                        "buyer_gstin": {
                            "value": "27AAACB9999A1Z1",  # Maharashtra recipient
                            "confidence": 0.98,
                        }
                    }
                },
            )
            session.add(inv)
            await session.flush()

            # Line with CGST + SGST (wrong tax type for interstate)
            line = InvoiceLine(
                tenant_id=tenant_id,
                invoice_id=inv.id,
                line_number=1,
                item_description="Precision Casting",
                taxable_amount=Decimal("100000.00"),
                cgst_amount=Decimal("9000.00"),
                sgst_amount=Decimal("9000.00"),
                igst_amount=Decimal("0.00"),
                total_amount=Decimal("118000.00"),
            )
            session.add(line)
            await session.flush()
            inv_id = inv.id

    # Run compliance gate
    async with SessionLocal() as session:
        async with session.begin():
            await set_tenant(session, tenant_id)
            results = await run_compliance_gate(session=session, invoice_id=inv_id, tenant_id=tenant_id)

            pos_res = next((r for r in results if r.check_code == "POS_TAX_TYPE"), None)
            assert pos_res is not None, "POS_TAX_TYPE check must NOT be skipped!"
            assert pos_res.status == "FAIL", (
                f"Interstate supply with CGST/SGST must FAIL POS check, got {pos_res.status}"
            )
            assert "IGST" in pos_res.message


@pytest.mark.asyncio
async def test_c7_tds_threshold_exemption_enforced(compliance_qc_setup):
    """C7: Invoice below Section 194C statutory threshold (₹30,000) must have ₹0.00 TDS."""
    setup = compliance_qc_setup
    tenant_id = setup["tenant_id"]

    async with SessionLocal() as session:
        async with session.begin():
            await set_tenant(session, tenant_id)

            # Small invoice of ₹5,000 (well below 194C ₹30,000 threshold)
            inv = Invoice(
                tenant_id=tenant_id,
                vendor_id=setup["vendor_mh_id"],
                invoice_number="INV-SMALL-01",
                invoice_date=datetime.date.today(),
                status="extracted",
                taxable_amount=Decimal("5000.00"),
                tax_amount=Decimal("900.00"),
                total_amount=Decimal("5900.00"),
                raw_metadata={"recipient_gstin": "27AAACB9999A1Z1"},
            )
            session.add(inv)
            await session.flush()
            inv_id = inv.id

    # Run compliance gate
    async with SessionLocal() as session:
        async with session.begin():
            await set_tenant(session, tenant_id)
            results = await run_compliance_gate(session=session, invoice_id=inv_id, tenant_id=tenant_id)

            tds_res = next((r for r in results if r.check_code == "TDS_APPLICABILITY"), None)
            assert tds_res is not None
            evidence = tds_res.evidence
            tds_amount = Decimal(str(evidence["tds_amount"]))
            assert tds_amount == Decimal("0.00"), (
                f"TDS must be ₹0.00 for ₹5,000 invoice below threshold, got {tds_amount}"
            )
            assert "threshold" in tds_res.message.lower()


@pytest.mark.asyncio
async def test_c7_tds_dynamic_section_and_tenant_rate_table(compliance_qc_setup):
    """C7: Section 194J invoice must use 194J rate (10%) from tenant TdsRateTable, not hardcoded 194C (2%)."""
    setup = compliance_qc_setup
    tenant_id = setup["tenant_id"]

    async with SessionLocal() as session:
        async with session.begin():
            await set_tenant(session, tenant_id)

            # Professional service invoice of ₹50,000 with section_code="194J"
            inv = Invoice(
                tenant_id=tenant_id,
                vendor_id=setup["vendor_mh_id"],
                invoice_number="INV-PROF-01",
                invoice_date=datetime.date.today(),
                status="extracted",
                taxable_amount=Decimal("50000.00"),
                tax_amount=Decimal("9000.00"),
                total_amount=Decimal("59000.00"),
                raw_metadata={
                    "recipient_gstin": "27AAACB9999A1Z1",
                    "tds_section": "194J",
                },
            )
            session.add(inv)
            await session.flush()
            inv_id = inv.id

    # Run compliance gate
    async with SessionLocal() as session:
        async with session.begin():
            await set_tenant(session, tenant_id)
            results = await run_compliance_gate(session=session, invoice_id=inv_id, tenant_id=tenant_id)

            tds_res = next((r for r in results if r.check_code == "TDS_APPLICABILITY"), None)
            assert tds_res is not None
            evidence = tds_res.evidence
            assert evidence["section_code"] == "194J", f"Expected 194J, got {evidence['section_code']}"
            assert Decimal(str(evidence["applicable_rate"])) == Decimal("10.00")
            assert Decimal(str(evidence["tds_amount"])) == Decimal("5000.00")
