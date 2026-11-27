import csv
import io
import uuid
from collections.abc import Sequence
from typing import Any, Protocol
from xml.sax.saxutils import escape as xml_escape

import httpx
from pydantic import BaseModel, ConfigDict

from app.config import settings
from app.models.compliance import ComplianceResult
from app.models.erp import ErpConfig
from app.models.invoice import Invoice
from app.models.vendor import Vendor
from app.services.erp.journal import generate_journal_voucher


class ErpPostingResult(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    success: bool
    erp_reference: str | None = None
    payload: dict[str, Any]
    response: dict[str, Any] = {}
    error_message: str | None = None


class BaseErpAdapter(Protocol):
    async def post_invoice(
        self,
        invoice: Invoice,
        vendor: Vendor,
        config: ErpConfig,
        compliance_results: Sequence[ComplianceResult] | None = None,
    ) -> ErpPostingResult: ...


class GenericJsonAdapter:
    async def post_invoice(
        self,
        invoice: Invoice,
        vendor: Vendor,
        config: ErpConfig,
        compliance_results: Sequence[ComplianceResult] | None = None,
    ) -> ErpPostingResult:
        jv = generate_journal_voucher(invoice, vendor, compliance_results)
        if not jv.is_balanced:
            return ErpPostingResult(
                success=False,
                erp_reference=None,
                payload={},
                response={"error": "VOUCHER_UNBALANCED"},
                error_message=f"Journal voucher is unbalanced: Debit ({jv.total_debit}) != Credit ({jv.total_credit}). Cannot post to ERP.",
            )

        erp_ref = f"GEN-{invoice.invoice_number or uuid.uuid4().hex[:8]}"

        payload = {
            "erp_type": "GENERIC_JSON",
            "invoice_number": invoice.invoice_number,
            "invoice_date": invoice.invoice_date.isoformat() if invoice.invoice_date else None,
            "vendor_gstin": vendor.gstin if vendor else None,
            "journal_voucher": {
                "total_debit": str(jv.total_debit),
                "total_credit": str(jv.total_credit),
                "is_balanced": jv.is_balanced,
                "entries": [
                    {
                        "ledger_name": e.ledger_name,
                        "entry_type": e.entry_type,
                        "amount": str(e.amount),
                    }
                    for e in jv.entries
                ],
            },
        }

        return ErpPostingResult(
            success=True,
            erp_reference=erp_ref,
            payload=payload,
            response={"status": "ACCEPTED", "doc_reference": erp_ref},
        )


class GenericCsvAdapter:
    async def post_invoice(
        self,
        invoice: Invoice,
        vendor: Vendor,
        config: ErpConfig,
        compliance_results: Sequence[ComplianceResult] | None = None,
    ) -> ErpPostingResult:
        jv = generate_journal_voucher(invoice, vendor, compliance_results)
        if not jv.is_balanced:
            return ErpPostingResult(
                success=False,
                erp_reference=None,
                payload={},
                response={"error": "VOUCHER_UNBALANCED"},
                error_message=f"Journal voucher is unbalanced: Debit ({jv.total_debit}) != Credit ({jv.total_credit}). Cannot post to ERP.",
            )

        erp_ref = f"CSV-{invoice.invoice_number or uuid.uuid4().hex[:8]}"

        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow(["VoucherDate", "InvoiceNumber", "VendorName", "VendorGSTIN", "LedgerName", "Debit", "Credit"])

        for e in jv.entries:
            writer.writerow(
                [
                    jv.voucher_date.isoformat(),
                    jv.reference_number,
                    jv.vendor_name,
                    vendor.gstin if vendor else "",
                    e.ledger_name,
                    str(e.amount) if e.entry_type == "DEBIT" else "0.00",
                    str(e.amount) if e.entry_type == "CREDIT" else "0.00",
                ]
            )

        payload = {
            "erp_type": "GENERIC_CSV",
            "csv_rows_count": len(jv.entries),
            "csv_data": output.getvalue(),
        }

        return ErpPostingResult(
            success=True,
            erp_reference=erp_ref,
            payload=payload,
            response={"status": "GENERATED", "doc_reference": erp_ref},
        )


class TallyPrimeAdapter:
    async def post_invoice(
        self,
        invoice: Invoice,
        vendor: Vendor,
        config: ErpConfig,
        compliance_results: Sequence[ComplianceResult] | None = None,
    ) -> ErpPostingResult:
        jv = generate_journal_voucher(invoice, vendor, compliance_results)
        if not jv.is_balanced:
            return ErpPostingResult(
                success=False,
                erp_reference=None,
                payload={},
                response={"error": "VOUCHER_UNBALANCED"},
                error_message=f"Journal voucher is unbalanced: Debit ({jv.total_debit}) != Credit ({jv.total_credit}). Cannot post to ERP.",
            )

        erp_ref = f"TALLY-{invoice.invoice_number or uuid.uuid4().hex[:8]}"
        company = (config.settings or {}).get("company_name", "Primary Company")

        # Generate XML matching Tally Prime XML specification with proper XML escaping
        safe_company = xml_escape(company)
        safe_ref = xml_escape(jv.reference_number)
        safe_vendor = xml_escape(jv.vendor_name)

        xml_lines = [
            "<ENVELOPE>",
            "  <HEADER>",
            "    <TALLYREQUEST>Import Data</TALLYREQUEST>",
            "  </HEADER>",
            "  <BODY>",
            "    <IMPORTDATA>",
            f"      <REQUESTDESC><STATICVARIABLES><SVCURRENTCOMPANY>{safe_company}</SVCURRENTCOMPANY></STATICVARIABLES></REQUESTDESC>",
            "      <REQUESTDATA>",
            '        <TALLYMESSAGE xmlns:UDF="TallyUDF">',
            '          <VOUCHER VCHTYPE="Purchase" ACTION="Create" OBJVIEW="Accounting Voucher View">',
            f"            <DATE>{jv.voucher_date.strftime('%Y%m%d')}</DATE>",
            "            <VOUCHERTYPENAME>Purchase</VOUCHERTYPENAME>",
            f"            <REFERENCE>{safe_ref}</REFERENCE>",
            f"            <PARTYLEDGERNAME>{safe_vendor}</PARTYLEDGERNAME>",
        ]

        for e in jv.entries:
            # In Tally XML, negative amount represents Debit, positive represents Credit
            is_debit = "Yes" if e.entry_type == "DEBIT" else "No"
            amt_sign = f"-{e.amount}" if e.entry_type == "DEBIT" else str(e.amount)
            safe_ledger = xml_escape(e.ledger_name)
            xml_lines.extend(
                [
                    "            <ALLLEDGERENTRIES.LIST>",
                    f"              <LEDGERNAME>{safe_ledger}</LEDGERNAME>",
                    f"              <ISDEEMEDPOSITIVE>{is_debit}</ISDEEMEDPOSITIVE>",
                    f"              <AMOUNT>{amt_sign}</AMOUNT>",
                    "            </ALLLEDGERENTRIES.LIST>",
                ]
            )

        xml_lines.extend(
            [
                "          </VOUCHER>",
                "        </TALLYMESSAGE>",
                "      </REQUESTDATA>",
                "    </IMPORTDATA>",
                "  </BODY>",
                "</ENVELOPE>",
            ]
        )
        tally_xml = "\n".join(xml_lines)

        payload = {
            "erp_type": "TALLY_PRIME",
            "voucher_type": "Purchase",
            "company_name": company,
            "tally_xml": tally_xml,
            "total_amount": str(invoice.total_amount or "0.00"),
        }

        gateway_url = (config.settings or {}).get("gateway_url") or (config.settings or {}).get("tally_url")
        if gateway_url:
            try:
                async with httpx.AsyncClient(timeout=10.0) as client:
                    resp = await client.post(gateway_url, content=tally_xml, headers={"Content-Type": "text/xml"})
                    if resp.status_code >= 400:
                        return ErpPostingResult(
                            success=False,
                            erp_reference=erp_ref,
                            payload=payload,
                            error_message=f"Tally gateway returned HTTP {resp.status_code}: {resp.text[:300]}",
                        )
                    return ErpPostingResult(
                        success=True,
                        erp_reference=erp_ref,
                        payload=payload,
                        response={
                            "status": "POSTED",
                            "voucher_key": erp_ref,
                            "company": company,
                            "tally_response": resp.text[:200],
                        },
                    )
            except Exception as e:
                return ErpPostingResult(
                    success=False,
                    erp_reference=erp_ref,
                    payload=payload,
                    error_message=f"Failed to connect to Tally gateway at {gateway_url}: {e}",
                )

        if settings.environment not in ("dev", "test"):
            return ErpPostingResult(
                success=False,
                erp_reference=erp_ref,
                payload=payload,
                error_message="Production Tally posting requires configured gateway_url in ERP settings.",
            )

        return ErpPostingResult(
            success=True,
            erp_reference=erp_ref,
            payload=payload,
            response={
                "status": "SIMULATED_SUCCESS",
                "voucher_key": erp_ref,
                "company": company,
                "note": "Dev XML generated without gateway URL",
            },
        )


class SapBusinessOneAdapter:
    async def post_invoice(
        self,
        invoice: Invoice,
        vendor: Vendor,
        config: ErpConfig,
        compliance_results: Sequence[ComplianceResult] | None = None,
    ) -> ErpPostingResult:
        card_code = (config.settings or {}).get("card_code", "V10001")
        erp_ref = f"SAP-{invoice.invoice_number or uuid.uuid4().hex[:8]}"

        doc_lines = []
        for line in invoice.lines:
            doc_lines.append(
                {
                    "LineNum": line.line_number,
                    "ItemDescription": line.item_description,
                    "Quantity": float(line.quantity or 1),
                    "UnitPrice": float(line.unit_price or line.taxable_amount or 0),
                    "TaxCode": f"GST_{int(line.tax_rate or 18)}" if line.tax_rate else "GST_18",
                    "LineTotal": float(line.taxable_amount or 0),
                }
            )

        payload = {
            "erp_type": "SAP_B1",
            "CardCode": card_code,
            "CardName": vendor.legal_name if vendor else "Vendor",
            "DocDate": invoice.invoice_date.isoformat() if invoice.invoice_date else None,
            "DocTotal": str(invoice.total_amount or "0.00"),
            "NumAtCard": invoice.invoice_number,
            "Comments": f"SmartAP AP Import - Invoice {invoice.invoice_number}",
            "DocumentLines": doc_lines,
        }

        service_layer_url = (config.settings or {}).get("service_layer_url")
        if service_layer_url:
            try:
                async with httpx.AsyncClient(timeout=10.0) as client:
                    resp = await client.post(service_layer_url, json=payload)
                    if resp.status_code >= 400:
                        return ErpPostingResult(
                            success=False,
                            erp_reference=erp_ref,
                            payload=payload,
                            error_message=f"SAP Service Layer returned HTTP {resp.status_code}: {resp.text[:300]}",
                        )
                    data = (
                        resp.json()
                        if resp.headers.get("content-type", "").startswith("application/json")
                        else {"raw": resp.text[:200]}
                    )
                    return ErpPostingResult(
                        success=True,
                        erp_reference=erp_ref,
                        payload=payload,
                        response={"status": "POSTED", "doc_entry": data.get("DocEntry"), "doc_num": erp_ref},
                    )
            except Exception as e:
                return ErpPostingResult(
                    success=False,
                    erp_reference=erp_ref,
                    payload=payload,
                    error_message=f"Failed to connect to SAP Service Layer at {service_layer_url}: {e}",
                )

        if settings.environment not in ("dev", "test"):
            return ErpPostingResult(
                success=False,
                erp_reference=erp_ref,
                payload=payload,
                error_message="Production SAP B1 posting requires configured service_layer_url in ERP settings.",
            )

        return ErpPostingResult(
            success=True,
            erp_reference=erp_ref,
            payload=payload,
            response={
                "status": "SIMULATED_SUCCESS",
                "DocNum": erp_ref,
                "note": "Dev payload generated without Service Layer URL",
            },
        )


def get_erp_adapter(erp_type: str) -> BaseErpAdapter:
    """Factory returning configured ERP adapter implementation."""
    t = erp_type.upper().strip()
    if t == "GENERIC_JSON":
        return GenericJsonAdapter()
    if t == "GENERIC_CSV":
        return GenericCsvAdapter()
    if t == "TALLY_PRIME":
        return TallyPrimeAdapter()
    if t == "SAP_B1":
        return SapBusinessOneAdapter()
    return GenericJsonAdapter()
