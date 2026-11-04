import datetime
from decimal import Decimal

import pytest
from sqlalchemy import select

from app.db import SessionLocal, set_tenant
from app.models import Invoice, InvoiceLine, Tenant, Vendor
from app.models.matching import (
    MatchingToleranceConfig,
    PurchaseOrder,
    PurchaseOrderLine,
)
from app.models.template import VendorTemplate
from app.services.matching.engine import (
    ToleranceRule,
    perform_2way_match,
)
from app.services.matching.runner import run_matching_pipeline


@pytest.fixture
async def matching_qc_setup(test_database):
    async with SessionLocal() as session:
        async with session.begin():
            tenant = Tenant(name="Precision Matching Corp")
            session.add(tenant)
            await session.flush()
            await set_tenant(session, tenant.id)

            vendor = Vendor(
                tenant_id=tenant.id,
                legal_name="Industrial Hydraulics Ltd",
                gstin="27AAACI1234A1Z1",
            )
            session.add(vendor)
            await session.flush()

            po = PurchaseOrder(
                tenant_id=tenant.id,
                vendor_id=vendor.id,
                po_number="PO-QC-001",
                po_date=datetime.date.today(),
                status="OPEN",
                currency="INR",
                total_amount=Decimal("118000.00"),
            )
            session.add(po)
            await session.flush()

            po_line1 = PurchaseOrderLine(
                tenant_id=tenant.id,
                po_id=po.id,
                line_number=1,
                item_code="HYD-VALVE-01",
                item_description="High Pressure Hydraulic Relief Valve",
                hsn_code="8481",
                quantity=Decimal("10.0000"),
                unit_price=Decimal("10000.00"),
                taxable_amount=Decimal("100000.00"),
                tax_rate=Decimal("18.00"),
                total_amount=Decimal("118000.00"),
            )
            session.add(po_line1)
            await session.flush()

            t_id = tenant.id
            v_id = vendor.id
            p_id = po.id

    return {
        "tenant_id": t_id,
        "vendor_id": v_id,
        "po_id": p_id,
    }


@pytest.mark.asyncio
async def test_c8_no_blind_po_line_fallback(matching_qc_setup):
    """C8: An unrelated invoice item must be UNMATCHED, never blindly matched to po_lines[0]."""
    po_lines = [
        PurchaseOrderLine(
            line_number=1,
            item_code="MACH-PART-99",
            item_description="CNC Lathe Chuck 10 Inch",
            hsn_code="8466",
            quantity=Decimal("5.0000"),
            unit_price=Decimal("20000.00"),
            taxable_amount=Decimal("100000.00"),
            total_amount=Decimal("118000.00"),
        )
    ]
    # Completely unrelated invoice line
    inv_lines = [
        InvoiceLine(
            line_number=1,
            item_description="Office Catering Diwali Sweets Box",
            hsn_code="2106",
            quantity=Decimal("50.0000"),
            unit_price=Decimal("500.00"),
            taxable_amount=Decimal("25000.00"),
            total_amount=Decimal("26250.00"),
        )
    ]

    res = perform_2way_match(inv_lines, po_lines, ToleranceRule())
    assert res.status == "UNMATCHED", f"Unrelated catering line must NOT match CNC Lathe, got {res.status}"
    assert res.line_results[0].status == "UNMATCHED"


@pytest.mark.asyncio
async def test_important_8_tolerance_query_handles_both_tenant_and_vendor_rows(matching_qc_setup):
    """Important 8: Tolerance resolution must not crash with MultipleResultsFound when both default and vendor rows exist."""
    setup = matching_qc_setup
    tenant_id = setup["tenant_id"]
    vendor_id = setup["vendor_id"]

    async with SessionLocal() as session:
        async with session.begin():
            await set_tenant(session, tenant_id)

            # 1. Tenant default tolerance (vendor_id is None)
            session.add(
                MatchingToleranceConfig(
                    tenant_id=tenant_id,
                    vendor_id=None,
                    price_tolerance_pct=Decimal("1.00"),
                    quantity_tolerance_pct=Decimal("0.00"),
                    amount_tolerance_abs=Decimal("50.00"),
                )
            )
            # 2. Vendor-specific tolerance
            session.add(
                MatchingToleranceConfig(
                    tenant_id=tenant_id,
                    vendor_id=vendor_id,
                    price_tolerance_pct=Decimal("5.00"),
                    quantity_tolerance_pct=Decimal("2.00"),
                    amount_tolerance_abs=Decimal("500.00"),
                )
            )
            await session.flush()

            # Invoice
            inv = Invoice(
                tenant_id=tenant_id,
                vendor_id=vendor_id,
                invoice_number="INV-TOL-01",
                invoice_date=datetime.date.today(),
                status="extracted",
                taxable_amount=Decimal("100000.00"),
                tax_amount=Decimal("18000.00"),
                total_amount=Decimal("118000.00"),
                raw_metadata={"po_number": "PO-QC-001"},
            )
            session.add(inv)
            await session.flush()

            session.add(
                InvoiceLine(
                    tenant_id=tenant_id,
                    invoice_id=inv.id,
                    line_number=1,
                    item_description="High Pressure Hydraulic Relief Valve",
                    hsn_code="8481",
                    quantity=Decimal("10.0000"),
                    unit_price=Decimal("10000.00"),
                    taxable_amount=Decimal("100000.00"),
                    tax_rate=Decimal("18.00"),
                    total_amount=Decimal("118000.00"),
                )
            )
            await session.flush()
            inv_id = inv.id

    # Running matching engine must NOT crash with MultipleResultsFound
    async with SessionLocal() as session:
        async with session.begin():
            await set_tenant(session, tenant_id)
            match_rec = await run_matching_pipeline(
                session=session,
                invoice_id=inv_id,
                tenant_id=tenant_id,
                match_type="2_WAY",
            )
            assert match_rec.status == "MATCHED"


@pytest.mark.asyncio
async def test_c9_template_learning_safety_on_overrides(matching_qc_setup):
    """C9: Manual overrides must NOT increase confirmation count or mark template trusted."""
    from httpx import ASGITransport, AsyncClient

    from app.main import app
    from app.models import User
    from app.security import create_access_token, hash_password

    setup = matching_qc_setup
    tenant_id = setup["tenant_id"]

    async with SessionLocal() as session:
        async with session.begin():
            await set_tenant(session, tenant_id)
            user = User(
                tenant_id=tenant_id,
                email="ap@prec.test",
                password_hash=hash_password("Pass123!"),
                role="ap_team",
            )
            session.add(user)
            await session.flush()

            # Pre-existing template with count 2
            tpl = VendorTemplate(
                tenant_id=tenant_id,
                vendor_id=setup["vendor_id"],
                template_name="Default Layout",
                layout_signature=f"sig_{setup['vendor_id']}",
                confirmation_count=2,
                is_trusted=False,
            )
            session.add(tpl)

            inv = Invoice(
                tenant_id=tenant_id,
                vendor_id=setup["vendor_id"],
                invoice_number="INV-OVR-01",
                invoice_date=datetime.date.today(),
                status="extracted",
                total_amount=Decimal("50000.00"),
            )
            session.add(inv)
            await session.flush()

            token = create_access_token(tenant_id=tenant_id, user_id=user.id, role="ap_team")
            inv_id = inv.id

    headers = {"Authorization": f"Bearer {token}"}
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        # Confirm with overrides (correcting total_amount from 50000 to 55000)
        resp = await client.post(
            f"/invoices/{inv_id}/confirm",
            json={"total_amount": 55000.00},
            headers=headers,
        )
        assert resp.status_code == 200

    # Verify template was NOT marked trusted because manual correction occurred
    async with SessionLocal() as session:
        async with session.begin():
            await set_tenant(session, tenant_id)
            reloaded_tpl = (
                await session.execute(select(VendorTemplate).where(VendorTemplate.vendor_id == setup["vendor_id"]))
            ).scalar_one()
            assert reloaded_tpl.is_trusted is False, (
                "Template must NOT be marked trusted when manual overrides were needed!"
            )
