import datetime
from decimal import Decimal
import pytest

from app.models.invoice import Invoice, InvoiceLine
from app.models.vendor import Vendor
from app.models.compliance import ComplianceResult
from app.models.erp import ErpConfig
from app.services.erp.journal import generate_journal_voucher
from app.services.erp.adapters import (
    GenericJsonAdapter,
    GenericCsvAdapter,
    TallyPrimeAdapter,
    SapBusinessOneAdapter,
    get_erp_adapter,
)


@pytest.fixture
def sample_invoice_and_vendor():
    vendor = Vendor(
        legal_name="Apex Machinery Pvt Ltd",
        gstin="27AAPCS1234A1Z5",
        pan="AAPCS1234A",
    )
    invoice = Invoice(
        invoice_number="INV-2026-0099",
        invoice_date=datetime.date(2026, 11, 4),
        total_amount=Decimal("118000.00"),
        taxable_amount=Decimal("100000.00"),
        tax_amount=Decimal("18000.00"),
        status="approved",
    )
    line = InvoiceLine(
        line_number=1,
        item_description="CNC Machine Tooling",
        taxable_amount=Decimal("100000.00"),
        cgst_amount=Decimal("9000.00"),
        sgst_amount=Decimal("9000.00"),
        igst_amount=Decimal("0.00"),
        total_amount=Decimal("118000.00"),
    )
    invoice.lines = [line]
    return invoice, vendor


def test_generate_journal_voucher_balances_cleanly(sample_invoice_and_vendor):
    invoice, vendor = sample_invoice_and_vendor
    
    # 2% TDS under 194C on 100k = ₹2,000 TDS, ₹1,16,000 Net to Vendor
    comp_results = [
        ComplianceResult(
            check_code="TDS_APPLICABILITY",
            status="PASS",
            message="TDS calculated",
            evidence={"tds_amount": "2000.00", "section_code": "194C"},
        )
    ]

    jv = generate_journal_voucher(invoice, vendor, comp_results)

    assert jv.is_balanced is True
    assert jv.total_debit == Decimal("118000.00")
    assert jv.total_credit == Decimal("118000.00")

    # Verify debit ledger entries
    debits = {e.ledger_name: e.amount for e in jv.entries if e.entry_type == "DEBIT"}
    assert debits["Purchase Expense"] == Decimal("100000.00")
    assert debits["Input CGST"] == Decimal("9000.00")
    assert debits["Input SGST"] == Decimal("9000.00")

    # Verify credit ledger entries
    credits = {e.ledger_name: e.amount for e in jv.entries if e.entry_type == "CREDIT"}
    assert credits["TDS Payable - Sec 194C"] == Decimal("2000.00")
    assert credits["Apex Machinery Pvt Ltd"] == Decimal("116000.00")


@pytest.mark.asyncio
async def test_generic_json_adapter(sample_invoice_and_vendor):
    invoice, vendor = sample_invoice_and_vendor
    config = ErpConfig(erp_type="GENERIC_JSON", settings={})
    adapter = GenericJsonAdapter()

    res = await adapter.post_invoice(invoice, vendor, config)
    assert res.success is True
    assert res.erp_reference.startswith("GEN-")
    assert "journal_voucher" in res.payload
    assert res.payload["journal_voucher"]["total_debit"] == "118000.00"


@pytest.mark.asyncio
async def test_tally_prime_adapter(sample_invoice_and_vendor):
    invoice, vendor = sample_invoice_and_vendor
    config = ErpConfig(erp_type="TALLY_PRIME", settings={"company_name": "Acme Manufacturing"})
    adapter = TallyPrimeAdapter()

    res = await adapter.post_invoice(invoice, vendor, config)
    assert res.success is True
    assert res.erp_reference.startswith("TALLY-")
    assert res.payload["voucher_type"] == "Purchase"
    assert "tally_xml" in res.payload
    assert "<VOUCHER" in res.payload["tally_xml"]


@pytest.mark.asyncio
async def test_sap_b1_adapter(sample_invoice_and_vendor):
    invoice, vendor = sample_invoice_and_vendor
    config = ErpConfig(erp_type="SAP_B1", settings={"card_code": "V10001"})
    adapter = SapBusinessOneAdapter()

    res = await adapter.post_invoice(invoice, vendor, config)
    assert res.success is True
    assert res.erp_reference.startswith("SAP-")
    assert "DocumentLines" in res.payload
    assert res.payload["CardCode"] == "V10001"
    assert res.payload["DocTotal"] == "118000.00"


def test_get_erp_adapter_factory():
    assert isinstance(get_erp_adapter("GENERIC_JSON"), GenericJsonAdapter)
    assert isinstance(get_erp_adapter("GENERIC_CSV"), GenericCsvAdapter)
    assert isinstance(get_erp_adapter("TALLY_PRIME"), TallyPrimeAdapter)
    assert isinstance(get_erp_adapter("SAP_B1"), SapBusinessOneAdapter)
