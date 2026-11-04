import datetime
from collections.abc import Sequence
from decimal import Decimal

from pydantic import BaseModel, ConfigDict

from app.models.compliance import ComplianceResult
from app.models.invoice import Invoice
from app.models.vendor import Vendor


class JournalEntry(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    ledger_name: str
    entry_type: str  # "DEBIT" or "CREDIT"
    amount: Decimal


class JournalVoucher(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    voucher_date: datetime.date
    reference_number: str
    vendor_name: str
    total_debit: Decimal
    total_credit: Decimal
    is_balanced: bool
    entries: list[JournalEntry]


def generate_journal_voucher(
    invoice: Invoice,
    vendor: Vendor,
    compliance_results: Sequence[ComplianceResult] | None = None,
    default_expense_ledger: str = "Purchase Expense",
) -> JournalVoucher:
    """
    Generates balanced double-entry accounting journal entries for Indian AP invoice.
    Debits:
      - Purchase / Expense (Taxable amount)
      - Input CGST / SGST / IGST (Tax amounts)
    Credits:
      - TDS Payable (if TDS applicable)
      - Vendor Accounts Payable (Net payable = Total - TDS)
    """
    entries: list[JournalEntry] = []
    vch_date = invoice.invoice_date or datetime.date.today()
    ref_num = invoice.invoice_number or "UNREFERENCED"
    vendor_name = vendor.legal_name if vendor else "Sundry Creditor"

    taxable_amt = invoice.taxable_amount or Decimal("0.00")
    total_amt = invoice.total_amount or Decimal("0.00")

    # 1. Expense Debit
    if taxable_amt > Decimal("0.00"):
        entries.append(
            JournalEntry(
                ledger_name=default_expense_ledger,
                entry_type="DEBIT",
                amount=taxable_amt,
            )
        )

    # 2. GST Input Tax Credits Debits
    tot_cgst = sum((l.cgst_amount or Decimal("0.00")) for l in invoice.lines)
    tot_sgst = sum((l.sgst_amount or Decimal("0.00")) for l in invoice.lines)
    tot_igst = sum((l.igst_amount or Decimal("0.00")) for l in invoice.lines)

    # Fallback to total tax_amount if lines not detailed
    if tot_cgst == 0 and tot_sgst == 0 and tot_igst == 0 and invoice.tax_amount:
        entries.append(
            JournalEntry(
                ledger_name="Input GST",
                entry_type="DEBIT",
                amount=invoice.tax_amount,
            )
        )
    else:
        if tot_cgst > Decimal("0.00"):
            entries.append(JournalEntry(ledger_name="Input CGST", entry_type="DEBIT", amount=tot_cgst))
        if tot_sgst > Decimal("0.00"):
            entries.append(JournalEntry(ledger_name="Input SGST", entry_type="DEBIT", amount=tot_sgst))
        if tot_igst > Decimal("0.00"):
            entries.append(JournalEntry(ledger_name="Input IGST", entry_type="DEBIT", amount=tot_igst))

    # 3. TDS Withholding Credit
    tds_amount = Decimal("0.00")
    tds_section = "194C"
    if compliance_results:
        tds_check = next((c for c in compliance_results if c.check_code == "TDS_APPLICABILITY"), None)
        if tds_check and tds_check.evidence and "tds_amount" in tds_check.evidence:
            tds_amount = Decimal(str(tds_check.evidence["tds_amount"]))
            tds_section = tds_check.evidence.get("section_code", "194C")

    if tds_amount > Decimal("0.00"):
        entries.append(
            JournalEntry(
                ledger_name=f"TDS Payable - Sec {tds_section}",
                entry_type="CREDIT",
                amount=tds_amount,
            )
        )

    # 4. Vendor Net Accounts Payable Credit
    net_payable = total_amt - tds_amount
    entries.append(
        JournalEntry(
            ledger_name=vendor_name,
            entry_type="CREDIT",
            amount=net_payable,
        )
    )

    tot_debit = sum((e.amount for e in entries if e.entry_type == "DEBIT"), Decimal("0.00"))
    tot_credit = sum((e.amount for e in entries if e.entry_type == "CREDIT"), Decimal("0.00"))

    # Apply Round Off ledger entry for minor statutory/rounding drift (<= ₹1.00)
    diff = tot_credit - tot_debit
    if diff != Decimal("0.00") and abs(diff) <= Decimal("1.00"):
        if diff > Decimal("0.00"):
            entries.append(JournalEntry(ledger_name="Round Off", entry_type="DEBIT", amount=diff))
        else:
            entries.append(JournalEntry(ledger_name="Round Off", entry_type="CREDIT", amount=-diff))
        tot_debit = sum((e.amount for e in entries if e.entry_type == "DEBIT"), Decimal("0.00"))
        tot_credit = sum((e.amount for e in entries if e.entry_type == "CREDIT"), Decimal("0.00"))

    is_balanced = abs(tot_debit - tot_credit) < Decimal("0.01")

    return JournalVoucher(
        voucher_date=vch_date,
        reference_number=ref_num,
        vendor_name=vendor_name,
        total_debit=tot_debit,
        total_credit=tot_credit,
        is_balanced=is_balanced,
        entries=entries,
    )
