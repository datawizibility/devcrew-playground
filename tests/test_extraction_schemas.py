import datetime
from decimal import Decimal
import pytest

from app.schemas.extraction import (
    FieldConfidence,
    ExtractedHeader,
    ExtractedLineItem,
    ExtractionResult,
)


def test_field_confidence_creation():
    fc = FieldConfidence[str](value="INV-2026-99", confidence=0.98)
    assert fc.value == "INV-2026-99"
    assert fc.confidence == 0.98

    # Confidence must be between 0.0 and 1.0
    with pytest.raises(ValueError):
        FieldConfidence[str](value="INV", confidence=1.5)


def test_extraction_result_confidence_aggregation():
    header = ExtractedHeader(
        invoice_number=FieldConfidence(value="INV-001", confidence=0.95),
        invoice_date=FieldConfidence(value=datetime.date(2026, 11, 1), confidence=0.90),
        vendor_name=FieldConfidence(value="Tata Steel", confidence=0.88),
        vendor_gstin=FieldConfidence(value="27AAACT2727Q1ZW", confidence=0.92),
        total_amount=FieldConfidence(value=Decimal("11800.00"), confidence=0.96),
        taxable_amount=FieldConfidence(value=Decimal("10000.00"), confidence=0.96),
        tax_amount=FieldConfidence(value=Decimal("1800.00"), confidence=0.94),
    )
    line = ExtractedLineItem(
        line_number=1,
        description=FieldConfidence(value="Steel Rod", confidence=0.90),
        quantity=FieldConfidence(value=Decimal("10"), confidence=0.95),
        unit_price=FieldConfidence(value=Decimal("1000"), confidence=0.95),
        total_amount=FieldConfidence(value=Decimal("10000.00"), confidence=0.95),
    )
    res = ExtractionResult(
        header=header,
        lines=[line],
        overall_confidence=0.93,
        extraction_method="llm_mock",
    )
    assert res.is_low_confidence(threshold=0.85) is False

    # If any crucial field has low confidence (< threshold)
    header_low = header.model_copy(
        update={"total_amount": FieldConfidence(value=Decimal("11800.00"), confidence=0.60)}
    )
    res_low = ExtractionResult(
        header=header_low,
        lines=[line],
        overall_confidence=0.75,
        extraction_method="llm_mock",
    )
    assert res_low.is_low_confidence(threshold=0.85) is True
