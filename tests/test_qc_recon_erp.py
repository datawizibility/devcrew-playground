import datetime
from decimal import Decimal

import pytest
from httpx import ASGITransport, AsyncClient

from app.db import SessionLocal, set_tenant
from app.main import app
from app.models import Invoice, Tenant, User, Vendor
from app.models.reconciliation import Gstr2bEntry
from app.security import create_access_token, hash_password
from app.services.erp.journal import generate_journal_voucher
from app.services.erp.service import post_invoice_to_erp
from app.services.reconciliation.engine import run_gstr2b_reconciliation


@pytest.fixture
async def recon_erp_setup(test_database):
    async with SessionLocal() as session:
        async with session.begin():
            tenant = Tenant(name="Ledger Recon Corp")
            session.add(tenant)
            await session.flush()
            await set_tenant(session, tenant.id)

            user = User(
                tenant_id=tenant.id,
                email="finance@ledgerrecon.test",
                password_hash=hash_password("Pass1234!"),
                role="admin",
            )
            vendor = Vendor(
                tenant_id=tenant.id,
                legal_name="Apex Spares & Tools Ltd",
                gstin="27AAPCA1234A1Z5",
                pan="AAPCA1234A",
            )
            session.add_all([user, vendor])
            await session.flush()

            token = create_access_token(tenant_id=tenant.id, user_id=user.id, role="admin")

    return {
        "tenant_id": tenant.id,
        "user_id": user.id,
        "vendor_id": vendor.id,
        "token": token,
    }


@pytest.mark.asyncio
async def test_c4_reconciliation_period_isolation(recon_erp_setup):
    """C4: Running reconciliation for March must NOT wipe April reconciliation records."""
    setup = recon_erp_setup
    tenant_id = setup["tenant_id"]
    headers = {"Authorization": f"Bearer {setup['token']}"}

    async with SessionLocal() as session:
        async with session.begin():
            await set_tenant(session, tenant_id)

            # Invoices for March and April
            inv_mar = Invoice(
                tenant_id=tenant_id,
                vendor_id=setup["vendor_id"],
                invoice_number="INV-MAR-01",
                invoice_date=datetime.date(2026, 3, 15),
                taxable_amount=Decimal("10000.00"),
                tax_amount=Decimal("1800.00"),
                total_amount=Decimal("11800.00"),
                status="matched",
            )
            inv_apr = Invoice(
                tenant_id=tenant_id,
                vendor_id=setup["vendor_id"],
                invoice_number="INV-APR-01",
                invoice_date=datetime.date(2026, 4, 15),
                taxable_amount=Decimal("20000.00"),
                tax_amount=Decimal("3600.00"),
                total_amount=Decimal("23600.00"),
                status="matched",
            )
            session.add_all([inv_mar, inv_apr])

            # GSTR-2B entries for March and April
            gstr_mar = Gstr2bEntry(
                tenant_id=tenant_id,
                supplier_gstin="27AAPCA1234A1Z5",
                invoice_number="INV-MAR-01",
                invoice_date=datetime.date(2026, 3, 15),
                filing_period="032026",
                total_amount=Decimal("11800.00"),
                taxable_amount=Decimal("10000.00"),
                cgst_amount=Decimal("900.00"),
                sgst_amount=Decimal("900.00"),
                igst_amount=Decimal("0.00"),
            )
            gstr_apr = Gstr2bEntry(
                tenant_id=tenant_id,
                supplier_gstin="27AAPCA1234A1Z5",
                invoice_number="INV-APR-01",
                invoice_date=datetime.date(2026, 4, 15),
                filing_period="042026",
                total_amount=Decimal("23600.00"),
                taxable_amount=Decimal("20000.00"),
                cgst_amount=Decimal("1800.00"),
                sgst_amount=Decimal("1800.00"),
                igst_amount=Decimal("0.00"),
            )
            session.add_all([gstr_mar, gstr_apr])

    # 1. Run reconciliation for April first
    async with SessionLocal() as session:
        async with session.begin():
            await set_tenant(session, tenant_id)
            recs_apr = await run_gstr2b_reconciliation(
                session=session,
                tenant_id=tenant_id,
                filing_period="042026",
            )
            assert len(recs_apr) > 0

    # 2. Now run reconciliation for March
    async with SessionLocal() as session:
        async with session.begin():
            await set_tenant(session, tenant_id)
            recs_mar = await run_gstr2b_reconciliation(
                session=session,
                tenant_id=tenant_id,
                filing_period="032026",
            )
            assert len(recs_mar) > 0

    # 3. Verify via API summary scoped to period
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        # Check March summary
        resp_mar = await client.get("/reconciliation/summary?filing_period=032026", headers=headers)
        assert resp_mar.status_code == 200
        data_mar = resp_mar.json()
        assert data_mar["filing_period"] == "032026"
        assert data_mar["exact_matches"] >= 1

        # Check April summary: April records MUST STILL EXIST and remain EXACT_MATCH!
        resp_apr = await client.get("/reconciliation/summary?filing_period=042026", headers=headers)
        assert resp_apr.status_code == 200
        data_apr = resp_apr.json()
        assert data_apr["filing_period"] == "042026"
        apr_invoice_recs = [r for r in data_apr["records"] if r["invoice_id"] == str(inv_apr.id)]
        assert len(apr_invoice_recs) == 1
        assert apr_invoice_recs[0]["match_status"] == "EXACT_MATCH", (
            f"April invoice should still be EXACT_MATCH, but got {apr_invoice_recs[0]['match_status']}"
        )


@pytest.mark.asyncio
async def test_c5_erp_posting_idempotency_and_double_posting_prevention(recon_erp_setup):
    """C5: Invoice in 'posted' status or already successfully posted cannot be re-posted."""
    setup = recon_erp_setup
    tenant_id = setup["tenant_id"]

    async with SessionLocal() as session:
        async with session.begin():
            await set_tenant(session, tenant_id)
            invoice = Invoice(
                tenant_id=tenant_id,
                vendor_id=setup["vendor_id"],
                invoice_number="INV-ERP-POST-01",
                invoice_date=datetime.date.today(),
                taxable_amount=Decimal("50000.00"),
                tax_amount=Decimal("9000.00"),
                total_amount=Decimal("59000.00"),
                status="approved",
            )
            session.add(invoice)
            await session.flush()
            inv_id = invoice.id

    # First posting: should succeed and transition invoice to 'posted'
    async with SessionLocal() as session:
        async with session.begin():
            await set_tenant(session, tenant_id)
            posting = await post_invoice_to_erp(session=session, invoice_id=inv_id, tenant_id=tenant_id)
            assert posting.status == "SUCCESS"

    # Second posting attempt: must raise ValueError and NOT double post
    async with SessionLocal() as session:
        async with session.begin():
            await set_tenant(session, tenant_id)
            with pytest.raises(ValueError, match="already|approved"):
                await post_invoice_to_erp(session=session, invoice_id=inv_id, tenant_id=tenant_id)


@pytest.mark.asyncio
async def test_c5_journal_voucher_round_off_and_unbalanced_guard(recon_erp_setup):
    """C5: ₹0.05 drift uses Round Off ledger; >₹1.00 unbalanced voucher is rejected."""
    setup = recon_erp_setup

    async with SessionLocal() as session:
        async with session.begin():
            vendor = await session.get(Vendor, setup["vendor_id"])

            # 1. Invoice with ₹0.05 rounding difference (Taxable 100.00 + GST 18.00 = 118.00, but Total is 118.05)
            inv_round = Invoice(
                tenant_id=setup["tenant_id"],
                invoice_number="INV-RND-01",
                taxable_amount=Decimal("100.00"),
                tax_amount=Decimal("18.00"),
                total_amount=Decimal("118.05"),
                lines=[],
            )
            jv_rnd = generate_journal_voucher(inv_round, vendor)
            assert jv_rnd.is_balanced is True
            # Must have a "Round Off" entry for the 0.05 difference
            round_off_entries = [e for e in jv_rnd.entries if "round off" in e.ledger_name.lower()]
            assert len(round_off_entries) == 1
            assert round_off_entries[0].amount == Decimal("0.05")

            # 2. Invoice with massive unbalance (>₹1.00 drift)
            inv_bad = Invoice(
                tenant_id=setup["tenant_id"],
                invoice_number="INV-BAD-01",
                taxable_amount=Decimal("100.00"),
                tax_amount=Decimal("18.00"),
                total_amount=Decimal("500.00"),  # Huge drift: ₹382.00 difference!
                lines=[],
            )
            jv_bad = generate_journal_voucher(inv_bad, vendor)
            assert jv_bad.is_balanced is False, "Massively unbalanced voucher must NOT be marked is_balanced=True"
