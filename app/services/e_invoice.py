import datetime
import json
from dataclasses import dataclass
from decimal import Decimal
from typing import Any


@dataclass
class ParsedEInvoiceLine:
    line_number: int
    item_description: str
    hsn_code: str | None
    quantity: Decimal | None
    unit_price: Decimal | None
    taxable_amount: Decimal | None
    tax_rate: Decimal | None
    cgst_amount: Decimal | None
    sgst_amount: Decimal | None
    igst_amount: Decimal | None
    total_amount: Decimal | None


@dataclass
class ParsedEInvoice:
    doc_type: str
    invoice_number: str
    invoice_date: datetime.date
    seller_gstin: str
    seller_legal_name: str
    buyer_gstin: str
    buyer_legal_name: str
    irn: str
    ack_no: str | None
    ack_date: datetime.datetime | None
    signed_qr_code: str | None
    taxable_amount: Decimal
    cgst_amount: Decimal
    sgst_amount: Decimal
    igst_amount: Decimal
    tax_amount: Decimal
    total_amount: Decimal
    lines: list[ParsedEInvoiceLine]
    raw_payload: dict[str, Any]


def _to_dict(payload: dict | str | bytes) -> dict[str, Any] | None:
    if isinstance(payload, dict):
        return payload
    if isinstance(payload, (str, bytes)):
        try:
            val = json.loads(payload)
            if isinstance(val, dict):
                return val
        except (json.JSONDecodeError, UnicodeDecodeError):
            return None
    return None


def is_irp_einvoice(payload: dict | str | bytes) -> bool:
    data = _to_dict(payload)
    if not data:
        return False
    # Check for direct IRP schema fields
    if "DocDtls" in data and "SellerDtls" in data and "ValDtls" in data:
        return True
    if "data" in data and isinstance(data["data"], dict):
        d = data["data"]
        if "DocDtls" in d and "SellerDtls" in d and "ValDtls" in d:
            return True
    return False


def _parse_date(dt_str: str) -> datetime.date:
    for fmt in ("%d/%m/%Y", "%Y-%m-%d", "%d-%m-%Y"):
        try:
            return datetime.datetime.strptime(dt_str.strip(), fmt).date()
        except ValueError:
            pass
    raise ValueError(f"Cannot parse date: {dt_str}")


def _parse_datetime(dt_str: str | None) -> datetime.datetime | None:
    if not dt_str:
        return None
    for fmt in ("%Y-%m-%d %H:%M:%S", "%d/%m/%Y %H:%M:%S", "%Y-%m-%dT%H:%M:%S"):
        try:
            return datetime.datetime.strptime(dt_str.strip(), fmt)
        except ValueError:
            pass
    return None


def _to_dec(val: Any) -> Decimal:
    if val is None or val == "":
        return Decimal("0.0")
    return Decimal(str(val))


def parse_irp_einvoice(payload: dict | str | bytes) -> ParsedEInvoice:
    raw = _to_dict(payload)
    if not raw:
        raise ValueError("Invalid JSON payload for e-invoice")

    data = raw.get("data", raw) if isinstance(raw.get("data"), dict) and "DocDtls" in raw["data"] else raw

    doc_dtls = data.get("DocDtls", {})
    seller_dtls = data.get("SellerDtls", {})
    buyer_dtls = data.get("BuyerDtls", {})
    val_dtls = data.get("ValDtls", {})
    items = data.get("ItemList", [])

    invoice_number = doc_dtls.get("No", "")
    doc_type = doc_dtls.get("Typ", "INV")
    invoice_date = _parse_date(doc_dtls.get("Dt", ""))

    seller_gstin = seller_dtls.get("Gstin", "")
    seller_legal_name = seller_dtls.get("LglNm", "")

    buyer_gstin = buyer_dtls.get("Gstin", "")
    buyer_legal_name = buyer_dtls.get("LglNm", "")

    irn = str(data.get("Irn", ""))
    ack_no = str(data.get("AckNo", "")) if data.get("AckNo") else None
    ack_date = _parse_datetime(str(data.get("AckDt", ""))) if data.get("AckDt") else None
    signed_qr_code = data.get("SignedQRCode")

    taxable_amount = _to_dec(val_dtls.get("AssVal"))
    cgst_amount = _to_dec(val_dtls.get("CgstVal"))
    sgst_amount = _to_dec(val_dtls.get("SgstVal"))
    igst_amount = _to_dec(val_dtls.get("IgstVal"))
    total_amount = _to_dec(val_dtls.get("TotInvVal"))
    tax_amount = cgst_amount + sgst_amount + igst_amount

    parsed_lines: list[ParsedEInvoiceLine] = []
    for idx, item in enumerate(items, start=1):
        parsed_lines.append(
            ParsedEInvoiceLine(
                line_number=int(item.get("SlNo", idx)),
                item_description=item.get("PrdDesc", ""),
                hsn_code=str(item.get("HsnCd", "")),
                quantity=_to_dec(item.get("Qty")),
                unit_price=_to_dec(item.get("UnitPrice")),
                taxable_amount=_to_dec(item.get("AssAmt")),
                tax_rate=_to_dec(item.get("GstRt")),
                cgst_amount=_to_dec(item.get("CgstAmt")),
                sgst_amount=_to_dec(item.get("SgstAmt")),
                igst_amount=_to_dec(item.get("IgstAmt")),
                total_amount=_to_dec(item.get("TotItemVal")),
            )
        )

    return ParsedEInvoice(
        doc_type=doc_type,
        invoice_number=invoice_number,
        invoice_date=invoice_date,
        seller_gstin=seller_gstin,
        seller_legal_name=seller_legal_name,
        buyer_gstin=buyer_gstin,
        buyer_legal_name=buyer_legal_name,
        irn=irn,
        ack_no=ack_no,
        ack_date=ack_date,
        signed_qr_code=signed_qr_code,
        taxable_amount=taxable_amount,
        cgst_amount=cgst_amount,
        sgst_amount=sgst_amount,
        igst_amount=igst_amount,
        tax_amount=tax_amount,
        total_amount=total_amount,
        lines=parsed_lines,
        raw_payload=raw,
    )
