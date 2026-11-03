import json
from decimal import Decimal

import pytest
from app.services.e_invoice import is_irp_einvoice, parse_irp_einvoice

SAMPLE_IRP_JSON = {
    "Version": "1.1",
    "DocDtls": {
        "Typ": "INV",
        "No": "INV-2026-001",
        "Dt": "15/10/2026"
    },
    "SellerDtls": {
        "Gstin": "27AAPCS1234A1Z5",
        "LglNm": "Sharma Steel Traders",
        "Loc": "Pune"
    },
    "BuyerDtls": {
        "Gstin": "29BBBBB1234B1Z2",
        "LglNm": "Acme Manufacturing India Pvt Ltd",
        "Loc": "Bengaluru"
    },
    "ItemList": [
        {
            "SlNo": "1",
            "PrdDesc": "Hot Rolled Steel Coil 2.5mm",
            "HsnCd": "7208",
            "Qty": 10.5,
            "UnitPrice": 45000.0,
            "AssAmt": 472500.0,
            "GstRt": 18.0,
            "IgstAmt": 85050.0,
            "CgstAmt": 0.0,
            "SgstAmt": 0.0,
            "TotItemVal": 557550.0
        }
    ],
    "ValDtls": {
        "AssVal": 472500.0,
        "CgstVal": 0.0,
        "SgstVal": 0.0,
        "IgstVal": 85050.0,
        "TotInvVal": 557550.0
    },
    "Irn": "f9b8c7e6d5c4b3a2109876543210abcdef1234567890abcdef1234567890abcd",
    "AckNo": 122345678901,
    "AckDt": "2026-10-15 14:32:00"
}


def test_is_irp_einvoice_detection():
    assert is_irp_einvoice(SAMPLE_IRP_JSON) is True
    assert is_irp_einvoice(json.dumps(SAMPLE_IRP_JSON).encode()) is True
    assert is_irp_einvoice({"random": "payload"}) is False
    assert is_irp_einvoice(b"not json") is False


def test_parse_irp_einvoice():
    parsed = parse_irp_einvoice(SAMPLE_IRP_JSON)
    assert parsed.invoice_number == "INV-2026-001"
    assert str(parsed.invoice_date) == "2026-10-15"
    assert parsed.seller_gstin == "27AAPCS1234A1Z5"
    assert parsed.seller_legal_name == "Sharma Steel Traders"
    assert parsed.buyer_gstin == "29BBBBB1234B1Z2"
    assert parsed.irn == "f9b8c7e6d5c4b3a2109876543210abcdef1234567890abcdef1234567890abcd"
    assert parsed.total_amount == Decimal("557550.0")
    assert parsed.taxable_amount == Decimal("472500.0")
    assert parsed.tax_amount == Decimal("85050.0")
    
    assert len(parsed.lines) == 1
    line = parsed.lines[0]
    assert line.line_number == 1
    assert line.item_description == "Hot Rolled Steel Coil 2.5mm"
    assert line.hsn_code == "7208"
    assert line.quantity == Decimal("10.5")
    assert line.unit_price == Decimal("45000.0")
    assert line.total_amount == Decimal("557550.0")
