import datetime
from decimal import Decimal
from typing import Any, Generic, TypeVar

from pydantic import BaseModel, Field

T = TypeVar("T")


class FieldConfidence(BaseModel, Generic[T]):
    value: T
    confidence: float = Field(ge=0.0, le=1.0)


class ExtractedHeader(BaseModel):
    invoice_number: FieldConfidence[str | None] = Field(
        default_factory=lambda: FieldConfidence(value=None, confidence=0.0)
    )
    invoice_date: FieldConfidence[datetime.date | None] = Field(
        default_factory=lambda: FieldConfidence(value=None, confidence=0.0)
    )
    vendor_name: FieldConfidence[str | None] = Field(
        default_factory=lambda: FieldConfidence(value=None, confidence=0.0)
    )
    vendor_gstin: FieldConfidence[str | None] = Field(
        default_factory=lambda: FieldConfidence(value=None, confidence=0.0)
    )
    buyer_gstin: FieldConfidence[str | None] = Field(
        default_factory=lambda: FieldConfidence(value=None, confidence=0.0)
    )
    total_amount: FieldConfidence[Decimal | None] = Field(
        default_factory=lambda: FieldConfidence(value=None, confidence=0.0)
    )
    taxable_amount: FieldConfidence[Decimal | None] = Field(
        default_factory=lambda: FieldConfidence(value=None, confidence=0.0)
    )
    cgst_amount: FieldConfidence[Decimal | None] = Field(
        default_factory=lambda: FieldConfidence(value=None, confidence=0.0)
    )
    sgst_amount: FieldConfidence[Decimal | None] = Field(
        default_factory=lambda: FieldConfidence(value=None, confidence=0.0)
    )
    igst_amount: FieldConfidence[Decimal | None] = Field(
        default_factory=lambda: FieldConfidence(value=None, confidence=0.0)
    )
    tax_amount: FieldConfidence[Decimal | None] = Field(
        default_factory=lambda: FieldConfidence(value=None, confidence=0.0)
    )
    currency: FieldConfidence[str] = Field(default_factory=lambda: FieldConfidence(value="INR", confidence=1.0))


class ExtractedLineItem(BaseModel):
    line_number: int
    description: FieldConfidence[str]
    hsn_code: FieldConfidence[str | None] = Field(default_factory=lambda: FieldConfidence(value=None, confidence=0.0))
    quantity: FieldConfidence[Decimal | None] = Field(
        default_factory=lambda: FieldConfidence(value=None, confidence=0.0)
    )
    unit_price: FieldConfidence[Decimal | None] = Field(
        default_factory=lambda: FieldConfidence(value=None, confidence=0.0)
    )
    taxable_amount: FieldConfidence[Decimal | None] = Field(
        default_factory=lambda: FieldConfidence(value=None, confidence=0.0)
    )
    tax_rate: FieldConfidence[Decimal | None] = Field(
        default_factory=lambda: FieldConfidence(value=None, confidence=0.0)
    )
    cgst_amount: FieldConfidence[Decimal | None] = Field(
        default_factory=lambda: FieldConfidence(value=None, confidence=0.0)
    )
    sgst_amount: FieldConfidence[Decimal | None] = Field(
        default_factory=lambda: FieldConfidence(value=None, confidence=0.0)
    )
    igst_amount: FieldConfidence[Decimal | None] = Field(
        default_factory=lambda: FieldConfidence(value=None, confidence=0.0)
    )
    total_amount: FieldConfidence[Decimal | None] = Field(
        default_factory=lambda: FieldConfidence(value=None, confidence=0.0)
    )


class ExtractionResult(BaseModel):
    header: ExtractedHeader
    lines: list[ExtractedLineItem] = []
    overall_confidence: float = Field(ge=0.0, le=1.0)
    extraction_method: str = "llm"
    raw_response: dict[str, Any] = Field(default_factory=dict)

    def is_low_confidence(self, threshold: float = 0.85) -> bool:
        if self.overall_confidence < threshold:
            return True
        # Check crucial fields
        crucial = [
            self.header.invoice_number,
            self.header.invoice_date,
            self.header.total_amount,
        ]
        for field in crucial:
            if field.value is None or field.confidence < threshold:
                return True
        return False
