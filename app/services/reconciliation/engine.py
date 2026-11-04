import calendar
import datetime
import re
import uuid
from decimal import Decimal
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Invoice, Vendor
from app.models.reconciliation import Gstr2bEntry, ReconciliationRecord
from app.services.audit import record_audit


def parse_filing_period(period_str: str | None) -> tuple[int, int] | None:
    """Parses filing period into (year, month). Supports MMYYYY, MM-YYYY, YYYY-MM."""
    if not period_str:
        return None
    s = period_str.strip()
    if "-" in s:
        parts = s.split("-")
        if len(parts) == 2 and parts[0].isdigit() and parts[1].isdigit():
            if len(parts[0]) == 4:
                return int(parts[0]), int(parts[1])
            return int(parts[1]), int(parts[0])
    elif len(s) == 6 and s.isdigit():
        return int(s[2:]), int(s[:2])
    return None


def normalize_invoice_number(num: str | None) -> str:
    """Strips punctuation and spacing for robust cross-system invoice matching."""
    if not num:
        return ""
    return re.sub(r"[^A-Za-z0-9]", "", num).upper()


def _parse_date(date_str: str) -> datetime.date:
    """Parses GST portal date format (DD-MM-YYYY) or ISO (YYYY-MM-DD)."""
    date_str = date_str.strip()
    if "-" in date_str:
        parts = date_str.split("-")
        if len(parts) == 3:
            if len(parts[0]) == 4:
                return datetime.date(int(parts[0]), int(parts[1]), int(parts[2]))
            return datetime.date(int(parts[2]), int(parts[1]), int(parts[0]))
    return datetime.date.today()


def parse_gstr2b_json(data: dict[str, Any]) -> list[dict[str, Any]]:
    """
    Parses native GSTN GSTR-2B JSON or flat entry structure into normalized records.
    """
    # 1. Native GSTN structure: {"data": {"b2b": [...]}} or {"b2b": [...]}
    b2b_list = data.get("data", {}).get("b2b") if isinstance(data.get("data"), dict) else data.get("b2b", [])

    results: list[dict[str, Any]] = []

    if isinstance(b2b_list, list) and b2b_list:
        for supplier in b2b_list:
            ctin = supplier.get("ctin", "")
            cname = supplier.get("cname")
            invoices = supplier.get("inv", [])

            for inv in invoices:
                inum = inv.get("inum", "")
                idt_raw = inv.get("idt", "")
                inv_date = _parse_date(idt_raw) if idt_raw else datetime.date.today()
                val = Decimal(str(inv.get("val", 0)))
                inv_typ = inv.get("inv_typ", "R")
                itcavl = inv.get("itcavl", "Y") == "Y"

                items = inv.get("items", [])
                txval = Decimal("0.00")
                camt = Decimal("0.00")
                samt = Decimal("0.00")
                iamt = Decimal("0.00")

                for it in items:
                    txval += Decimal(str(it.get("txval", 0)))
                    camt += Decimal(str(it.get("camt", 0)))
                    samt += Decimal(str(it.get("samt", 0)))
                    iamt += Decimal(str(it.get("iamt", 0)))

                results.append(
                    {
                        "supplier_gstin": ctin,
                        "supplier_name": cname,
                        "invoice_number": inum,
                        "invoice_date": inv_date,
                        "invoice_type": inv_typ,
                        "total_amount": val,
                        "taxable_amount": txval,
                        "cgst_amount": camt,
                        "sgst_amount": samt,
                        "igst_amount": iamt,
                        "itc_available": itcavl,
                        "raw_data": inv,
                    }
                )

    # 2. Flat structure fallback
    entries = data.get("entries")
    if isinstance(entries, list) and entries:
        for e in entries:
            results.append(
                {
                    "supplier_gstin": e.get("supplier_gstin", ""),
                    "supplier_name": e.get("supplier_name"),
                    "invoice_number": e.get("invoice_number", ""),
                    "invoice_date": _parse_date(str(e.get("invoice_date", ""))),
                    "invoice_type": e.get("invoice_type", "R"),
                    "total_amount": Decimal(str(e.get("total_amount", 0))),
                    "taxable_amount": Decimal(str(e.get("taxable_amount", 0))),
                    "cgst_amount": Decimal(str(e.get("cgst_amount", 0))),
                    "sgst_amount": Decimal(str(e.get("sgst_amount", 0))),
                    "igst_amount": Decimal(str(e.get("igst_amount", 0))),
                    "itc_available": e.get("itc_available", True),
                    "raw_data": e,
                }
            )

    return results


async def run_gstr2b_reconciliation(
    session: AsyncSession,
    tenant_id: uuid.UUID,
    filing_period: str | None = None,
    actor_user_id: uuid.UUID | None = None,
) -> list[ReconciliationRecord]:
    """
    Executes automated 4-way matching between internal purchase register and GSTR-2B.
    Classifies results into EXACT_MATCH, AMOUNT_MISMATCH, MISSING_IN_GSTR2B, MISSING_IN_BOOKS.
    """
    # 1. Fetch internal purchase invoices with vendors
    inv_stmt = (
        select(Invoice, Vendor)
        .outerjoin(Vendor, Invoice.vendor_id == Vendor.id)
        .where(Invoice.tenant_id == tenant_id, Invoice.status != "rejected")
    )
    period_ym = parse_filing_period(filing_period)
    if period_ym:
        year, month = period_ym
        last_day = calendar.monthrange(year, month)[1]
        end_date = datetime.date(year, month, last_day)
        inv_stmt = inv_stmt.where(Invoice.invoice_date <= end_date)
    inv_rows = (await session.execute(inv_stmt)).all()

    # 2. Fetch GSTR-2B entries
    gstr_stmt = select(Gstr2bEntry).where(Gstr2bEntry.tenant_id == tenant_id)
    if filing_period:
        gstr_stmt = gstr_stmt.where(Gstr2bEntry.filing_period == filing_period)
    gstr_entries = (await session.execute(gstr_stmt)).scalars().all()

    # 3. Clean existing reconciliation records for this specific tenant/period
    del_stmt = delete(ReconciliationRecord).where(ReconciliationRecord.tenant_id == tenant_id)
    if filing_period:
        del_stmt = del_stmt.where(ReconciliationRecord.filing_period == filing_period)
    await session.execute(del_stmt)

    # Index GSTR-2B entries by (gstin, normalized_invoice_number)
    gstr_map: dict[tuple[str, str], Gstr2bEntry] = {}
    for entry in gstr_entries:
        key = (entry.supplier_gstin.upper(), normalize_invoice_number(entry.invoice_number))
        gstr_map[key] = entry

    reconciled_records: list[ReconciliationRecord] = []

    # 4. Match internal invoices against GSTR-2B
    for inv, vendor in inv_rows:
        vendor_gstin = vendor.gstin.upper() if vendor and vendor.gstin else ""
        norm_inv_num = normalize_invoice_number(inv.invoice_number)
        key = (vendor_gstin, norm_inv_num)

        if key in gstr_map:
            entry = gstr_map.pop(key)
            book_tax = inv.tax_amount or Decimal("0.00")
            portal_tax = entry.cgst_amount + entry.sgst_amount + entry.igst_amount
            tax_diff = abs(book_tax - portal_tax)

            if tax_diff <= Decimal("1.00"):  # ₹1.00 rounding tolerance
                rec = ReconciliationRecord(
                    tenant_id=tenant_id,
                    invoice_id=inv.id,
                    gstr2b_entry_id=entry.id,
                    match_status="EXACT_MATCH",
                    tax_difference=tax_diff,
                    itc_eligible=entry.itc_available,
                    filing_period=filing_period,
                    details={
                        "message": "Clean match with GSTR-2B statement",
                        "tax_amount": str(book_tax),
                    },
                )
            else:
                rec = ReconciliationRecord(
                    tenant_id=tenant_id,
                    invoice_id=inv.id,
                    gstr2b_entry_id=entry.id,
                    match_status="AMOUNT_MISMATCH",
                    tax_difference=tax_diff,
                    itc_eligible=False,
                    filing_period=filing_period,
                    details={
                        "message": f"Tax discrepancy between books (₹{book_tax}) and portal (₹{portal_tax})",
                        "book_tax": str(book_tax),
                        "portal_tax": str(portal_tax),
                        "tax_amount": str(book_tax),
                    },
                )
        else:
            rec = ReconciliationRecord(
                tenant_id=tenant_id,
                invoice_id=inv.id,
                gstr2b_entry_id=None,
                match_status="MISSING_IN_GSTR2B",
                tax_difference=inv.tax_amount or Decimal("0.00"),
                itc_eligible=False,
                filing_period=filing_period,
                details={
                    "message": "Invoice not found in GSTR-2B. Supplier GSTR-1 unfiled or pending.",
                    "tax_amount": str(inv.tax_amount or Decimal("0.00")),
                },
            )

        reconciled_records.append(rec)

    # 5. Process remaining GSTR-2B entries not present in books
    for entry in gstr_map.values():
        entry_tax = entry.cgst_amount + entry.sgst_amount + entry.igst_amount
        rec = ReconciliationRecord(
            tenant_id=tenant_id,
            invoice_id=None,
            gstr2b_entry_id=entry.id,
            match_status="MISSING_IN_BOOKS",
            tax_difference=entry_tax,
            itc_eligible=False,
            filing_period=filing_period,
            details={
                "message": "Invoice present in GSTR-2B portal but unrecorded in internal AP books.",
                "tax_amount": str(entry_tax),
            },
        )
        reconciled_records.append(rec)

    session.add_all(reconciled_records)
    await session.flush()

    # Record audit trail
    await record_audit(
        session=session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        action="reconciliation.completed",
        entity_type="reconciliation",
        entity_id=None,
        payload={
            "filing_period": filing_period,
            "total_records": len(reconciled_records),
            "exact_matches": sum(1 for r in reconciled_records if r.match_status == "EXACT_MATCH"),
            "amount_mismatches": sum(1 for r in reconciled_records if r.match_status == "AMOUNT_MISMATCH"),
            "missing_in_gstr2b": sum(1 for r in reconciled_records if r.match_status == "MISSING_IN_GSTR2B"),
            "missing_in_books": sum(1 for r in reconciled_records if r.match_status == "MISSING_IN_BOOKS"),
        },
    )

    return reconciled_records
