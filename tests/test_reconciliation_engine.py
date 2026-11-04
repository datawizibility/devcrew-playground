import datetime
from decimal import Decimal
import uuid
import pytest

from app.db import SessionLocal, set_tenant
from app.models import Invoice, Tenant, Vendor
from app.models.reconciliation import Gstr2bEntry, ReconciliationRecord
from app.services.reconciliation.engine import (
    normalize_invoice_number,
    parse_gstr2b_json,
    run_gstr2b_reconciliation,
)


def test_normalize_invoice_number():
    assert normalize_invoice_number("INV/2026/001") == "INV2026001"
    assert normalize_invoice_number("inv-2026-001") == "INV2026001"
    assert normalize_invoice_number("  INV 2026 001  ") == "INV2026001"
    assert normalize_invoice_number("BILL#99") == "BILL99"


def test_parse_gstr2b_json_native():
    payload = {
        "data": {
            "b2b": [
                {
                    "ctin": "27AAPCS1234A1Z5",
                    "cname": "Precision Tools Ltd",
                    "inv": [
                        {
                            "inum": "INV/2026/101",
                            "idt": "01-11-2026",
                            "val": 11800.0,
                            "inv_typ": "R",
                            "itcavl": "Y",
                            "items": [
                                {
                                    "num": 1,
                                    "txval": 10000.0,
                                    "camt": 900.0,
                                    "samt": 900.0,
                                    "iamt": 0.0,
                                }
                            ],
                        }
                    ],
                }
            ]
        }
    }
    parsed = parse_gstr2b_json(payload)
    assert len(parsed) == 1
    item = parsed[0]
    assert item["supplier_gstin"] == "27AAPCS1234A1Z5"
    assert item["supplier_name"] == "Precision Tools Ltd"
    assert item["invoice_number"] == "INV/2026/101"
    assert item["invoice_date"] == datetime.date(2026, 11, 1)
    assert item["total_amount"] == Decimal("11800.00")
    assert item["taxable_amount"] == Decimal("10000.00")
    assert item["cgst_amount"] == Decimal("900.00")
    assert item["sgst_amount"] == Decimal("900.00")
    assert item["igst_amount"] == Decimal("0.00")
    assert item["itc_available"] is True


@pytest.mark.asyncio
async def test_run_gstr2b_reconciliation_pipeline(test_database):
    async with SessionLocal() as session:
        async with session.begin():
            tenant = Tenant(name="Reconcile Engine Corp")
            session.add(tenant)
            await session.flush()
            await set_tenant(session, tenant.id)

            vendor = Vendor(
                tenant_id=tenant.id,
                legal_name="Apex Spares Ltd",
                gstin="27AAPCS9876B1Z3",
            )
            session.add(vendor)
            await session.flush()

            # 1. Invoice 1: Exact match with GSTR-2B
            inv_exact = Invoice(
                tenant_id=tenant.id,
                vendor_id=vendor.id,
                invoice_number="INV/2026/001",
                invoice_date=datetime.date(2026, 11, 1),
                status="approved",
                total_amount=Decimal("11800.00"),
                taxable_amount=Decimal("10000.00"),
                tax_amount=Decimal("1800.00"),
            )
            # 2. Invoice 2: Amount mismatch with GSTR-2B (tax in books is 1800, portal is 1000)
            inv_mismatch = Invoice(
                tenant_id=tenant.id,
                vendor_id=vendor.id,
                invoice_number="INV/2026/002",
                invoice_date=datetime.date(2026, 11, 2),
                status="approved",
                total_amount=Decimal("11800.00"),
                taxable_amount=Decimal("10000.00"),
                tax_amount=Decimal("1800.00"),
            )
            # 3. Invoice 3: Missing in GSTR-2B (vendor failed to file)
            inv_missing_2b = Invoice(
                tenant_id=tenant.id,
                vendor_id=vendor.id,
                invoice_number="INV/2026/003",
                invoice_date=datetime.date(2026, 11, 3),
                status="approved",
                total_amount=Decimal("5900.00"),
                taxable_amount=Decimal("5000.00"),
                tax_amount=Decimal("900.00"),
            )
            session.add_all([inv_exact, inv_mismatch, inv_missing_2b])
            await session.flush()

            # GSTR-2B Entry 1: Matches inv_exact
            gstr_entry1 = Gstr2bEntry(
                tenant_id=tenant.id,
                supplier_gstin="27AAPCS9876B1Z3",
                supplier_name="Apex Spares Ltd",
                invoice_number="INV-2026-001",  # Slight hyphen variation to test fuzzy normalization
                invoice_date=datetime.date(2026, 11, 1),
                total_amount=Decimal("11800.00"),
                taxable_amount=Decimal("10000.00"),
                cgst_amount=Decimal("900.00"),
                sgst_amount=Decimal("900.00"),
                igst_amount=Decimal("0.00"),
                itc_available=True,
                filing_period="11-2026",
            )
            # GSTR-2B Entry 2: Matches inv_mismatch by number, but tax is different
            gstr_entry2 = Gstr2bEntry(
                tenant_id=tenant.id,
                supplier_gstin="27AAPCS9876B1Z3",
                supplier_name="Apex Spares Ltd",
                invoice_number="INV/2026/002",
                invoice_date=datetime.date(2026, 11, 2),
                total_amount=Decimal("11000.00"),
                taxable_amount=Decimal("10000.00"),
                cgst_amount=Decimal("500.00"),
                sgst_amount=Decimal("500.00"),
                igst_amount=Decimal("0.00"),
                itc_available=True,
                filing_period="11-2026",
            )
            # GSTR-2B Entry 3: In portal but missing in AP books
            gstr_entry3 = Gstr2bEntry(
                tenant_id=tenant.id,
                supplier_gstin="27AAPCS9876B1Z3",
                supplier_name="Apex Spares Ltd",
                invoice_number="INV/2026/999",
                invoice_date=datetime.date(2026, 11, 5),
                total_amount=Decimal("23600.00"),
                taxable_amount=Decimal("20000.00"),
                cgst_amount=Decimal("1800.00"),
                sgst_amount=Decimal("1800.00"),
                igst_amount=Decimal("0.00"),
                itc_available=True,
                filing_period="11-2026",
            )
            session.add_all([gstr_entry1, gstr_entry2, gstr_entry3])
            await session.flush()

            records = await run_gstr2b_reconciliation(session, tenant.id, filing_period="11-2026")

            # We should have 4 records:
            # 1 EXACT_MATCH, 1 AMOUNT_MISMATCH, 1 MISSING_IN_GSTR2B, 1 MISSING_IN_BOOKS
            assert len(records) == 4

            status_map = {r.match_status: r for r in records}
            assert "EXACT_MATCH" in status_map
            assert status_map["EXACT_MATCH"].invoice_id == inv_exact.id
            assert status_map["EXACT_MATCH"].gstr2b_entry_id == gstr_entry1.id
            assert status_map["EXACT_MATCH"].itc_eligible is True

            assert "AMOUNT_MISMATCH" in status_map
            assert status_map["AMOUNT_MISMATCH"].invoice_id == inv_mismatch.id
            assert status_map["AMOUNT_MISMATCH"].gstr2b_entry_id == gstr_entry2.id
            assert status_map["AMOUNT_MISMATCH"].tax_difference == Decimal("800.00")
            assert status_map["AMOUNT_MISMATCH"].itc_eligible is False

            assert "MISSING_IN_GSTR2B" in status_map
            assert status_map["MISSING_IN_GSTR2B"].invoice_id == inv_missing_2b.id
            assert status_map["MISSING_IN_GSTR2B"].gstr2b_entry_id is None
            assert status_map["MISSING_IN_GSTR2B"].itc_eligible is False

            assert "MISSING_IN_BOOKS" in status_map
            assert status_map["MISSING_IN_BOOKS"].invoice_id is None
            assert status_map["MISSING_IN_BOOKS"].gstr2b_entry_id == gstr_entry3.id
