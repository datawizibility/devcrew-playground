from decimal import Decimal
import pytest

from app.models.invoice import InvoiceLine
from app.models.matching import PurchaseOrderLine, GoodsReceiptLine
from app.services.matching.engine import (
    ToleranceRule,
    perform_2way_match,
    perform_3way_match,
)


def test_2way_match_exact_pass():
    inv_lines = [
        InvoiceLine(
            line_number=1,
            item_description="Industrial Steel Bolts",
            hsn_code="73181500",
            quantity=Decimal("100.0000"),
            unit_price=Decimal("50.0000"),
            taxable_amount=Decimal("5000.00"),
            tax_rate=Decimal("18.00"),
            total_amount=Decimal("5900.00"),
        )
    ]
    po_lines = [
        PurchaseOrderLine(
            line_number=1,
            item_code="BOLT-M10",
            item_description="Industrial Steel Bolts",
            hsn_code="73181500",
            quantity=Decimal("100.0000"),
            unit_price=Decimal("50.0000"),
            taxable_amount=Decimal("5000.00"),
            tax_rate=Decimal("18.00"),
            total_amount=Decimal("5900.00"),
        )
    ]

    result = perform_2way_match(inv_lines, po_lines, ToleranceRule())
    assert result.is_matched is True
    assert result.status == "MATCHED"
    assert result.total_variance_amount == Decimal("0.00")
    assert len(result.line_results) == 1
    assert result.line_results[0].status == "MATCHED"


def test_2way_match_price_variance_exceeding_tolerance():
    inv_lines = [
        InvoiceLine(
            line_number=1,
            item_description="Industrial Steel Bolts",
            quantity=Decimal("100.0000"),
            unit_price=Decimal("60.0000"),  # 20% higher than PO 50.00
            taxable_amount=Decimal("6000.00"),
            total_amount=Decimal("7080.00"),
        )
    ]
    po_lines = [
        PurchaseOrderLine(
            line_number=1,
            item_description="Industrial Steel Bolts",
            quantity=Decimal("100.0000"),
            unit_price=Decimal("50.0000"),
            taxable_amount=Decimal("5000.00"),
            total_amount=Decimal("5900.00"),
        )
    ]

    # Tolerance is 2% price, ₹50 abs
    result = perform_2way_match(inv_lines, po_lines, ToleranceRule(price_tolerance_pct=Decimal("2.00")))
    assert result.is_matched is False
    assert result.status == "VARIANCE"
    assert "PRICE_VARIANCE" in result.line_results[0].variance_types
    assert result.line_results[0].price_variance == Decimal("10.0000")


def test_2way_match_within_tolerance():
    inv_lines = [
        InvoiceLine(
            line_number=1,
            item_description="Industrial Steel Bolts",
            quantity=Decimal("100.0000"),
            unit_price=Decimal("50.5000"),  # 1% higher
            taxable_amount=Decimal("5050.00"),
            total_amount=Decimal("5959.00"),
        )
    ]
    po_lines = [
        PurchaseOrderLine(
            line_number=1,
            item_description="Industrial Steel Bolts",
            quantity=Decimal("100.0000"),
            unit_price=Decimal("50.0000"),
            taxable_amount=Decimal("5000.00"),
            total_amount=Decimal("5900.00"),
        )
    ]

    # Tolerance is 2% price, ₹100 abs
    result = perform_2way_match(
        inv_lines, po_lines, ToleranceRule(price_tolerance_pct=Decimal("2.00"), amount_tolerance_abs=Decimal("100.00"))
    )
    assert result.is_matched is True
    assert result.status == "MATCHED"


def test_3way_match_with_grn_accepted_quantity():
    inv_lines = [
        InvoiceLine(
            line_number=1,
            item_description="Hydraulic Valves",
            quantity=Decimal("50.0000"),
            unit_price=Decimal("200.0000"),
            taxable_amount=Decimal("10000.00"),
            total_amount=Decimal("11800.00"),
        )
    ]
    po_lines = [
        PurchaseOrderLine(
            line_number=1,
            item_description="Hydraulic Valves",
            quantity=Decimal("50.0000"),
            unit_price=Decimal("200.0000"),
            taxable_amount=Decimal("10000.00"),
            total_amount=Decimal("11800.00"),
        )
    ]
    # GRN received 50, accepted 50
    grn_lines = [
        GoodsReceiptLine(
            line_number=1,
            item_description="Hydraulic Valves",
            quantity_received=Decimal("50.0000"),
            quantity_accepted=Decimal("50.0000"),
            quantity_rejected=Decimal("0.0000"),
        )
    ]

    result = perform_3way_match(inv_lines, po_lines, grn_lines, ToleranceRule())
    assert result.is_matched is True
    assert result.status == "MATCHED"
    assert result.line_results[0].accepted_qty == Decimal("50.0000")


def test_3way_match_fails_when_unreceived():
    inv_lines = [
        InvoiceLine(
            line_number=1,
            item_description="Hydraulic Valves",
            quantity=Decimal("50.0000"),
            unit_price=Decimal("200.0000"),
            taxable_amount=Decimal("10000.00"),
            total_amount=Decimal("11800.00"),
        )
    ]
    po_lines = [
        PurchaseOrderLine(
            line_number=1,
            item_description="Hydraulic Valves",
            quantity=Decimal("50.0000"),
            unit_price=Decimal("200.0000"),
            taxable_amount=Decimal("10000.00"),
            total_amount=Decimal("11800.00"),
        )
    ]
    # GRN only accepted 30 (20 short / not received)
    grn_lines = [
        GoodsReceiptLine(
            line_number=1,
            item_description="Hydraulic Valves",
            quantity_received=Decimal("30.0000"),
            quantity_accepted=Decimal("30.0000"),
            quantity_rejected=Decimal("0.0000"),
        )
    ]

    result = perform_3way_match(inv_lines, po_lines, grn_lines, ToleranceRule())
    assert result.is_matched is False
    assert result.status == "VARIANCE"
    assert "UNRECEIVED_GOODS" in result.line_results[0].variance_types
    assert result.line_results[0].quantity_variance == Decimal("20.0000")
