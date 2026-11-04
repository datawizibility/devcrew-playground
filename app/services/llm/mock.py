import datetime
from decimal import Decimal

from app.schemas.extraction import (
    ExtractedHeader,
    ExtractedLineItem,
    ExtractionResult,
    FieldConfidence,
)


class MockLLMClient:
    def __init__(self, default_confidence: float = 0.95) -> None:
        self.default_confidence = default_confidence

    async def extract_invoice(self, document_bytes: bytes, mime_type: str) -> ExtractionResult:
        header = ExtractedHeader(
            invoice_number=FieldConfidence(value="INV-2026-MOCK-001", confidence=self.default_confidence),
            invoice_date=FieldConfidence(value=datetime.date(2026, 11, 4), confidence=self.default_confidence),
            vendor_name=FieldConfidence(value="Apex Industrial Supplies", confidence=self.default_confidence),
            vendor_gstin=FieldConfidence(value="27AAPCS1234A1Z5", confidence=self.default_confidence),
            buyer_gstin=FieldConfidence(value="29BBBBB1234B1Z2", confidence=self.default_confidence),
            taxable_amount=FieldConfidence(value=Decimal("25000.00"), confidence=self.default_confidence),
            cgst_amount=FieldConfidence(value=Decimal("2250.00"), confidence=self.default_confidence),
            sgst_amount=FieldConfidence(value=Decimal("2250.00"), confidence=self.default_confidence),
            igst_amount=FieldConfidence(value=Decimal("0.00"), confidence=self.default_confidence),
            tax_amount=FieldConfidence(value=Decimal("4500.00"), confidence=self.default_confidence),
            total_amount=FieldConfidence(value=Decimal("29500.00"), confidence=self.default_confidence),
            currency=FieldConfidence(value="INR", confidence=1.0),
        )

        lines = [
            ExtractedLineItem(
                line_number=1,
                description=FieldConfidence(value="Industrial Safety Gloves", confidence=self.default_confidence),
                hsn_code=FieldConfidence(value="3926", confidence=self.default_confidence),
                quantity=FieldConfidence(value=Decimal("100"), confidence=self.default_confidence),
                unit_price=FieldConfidence(value=Decimal("150.00"), confidence=self.default_confidence),
                taxable_amount=FieldConfidence(value=Decimal("15000.00"), confidence=self.default_confidence),
                tax_rate=FieldConfidence(value=Decimal("18.0"), confidence=self.default_confidence),
                cgst_amount=FieldConfidence(value=Decimal("1350.00"), confidence=self.default_confidence),
                sgst_amount=FieldConfidence(value=Decimal("1350.00"), confidence=self.default_confidence),
                igst_amount=FieldConfidence(value=Decimal("0.00"), confidence=self.default_confidence),
                total_amount=FieldConfidence(value=Decimal("17700.00"), confidence=self.default_confidence),
            ),
            ExtractedLineItem(
                line_number=2,
                description=FieldConfidence(value="Safety Helmets Class C", confidence=self.default_confidence),
                hsn_code=FieldConfidence(value="6506", confidence=self.default_confidence),
                quantity=FieldConfidence(value=Decimal("20"), confidence=self.default_confidence),
                unit_price=FieldConfidence(value=Decimal("500.00"), confidence=self.default_confidence),
                taxable_amount=FieldConfidence(value=Decimal("10000.00"), confidence=self.default_confidence),
                tax_rate=FieldConfidence(value=Decimal("18.0"), confidence=self.default_confidence),
                cgst_amount=FieldConfidence(value=Decimal("900.00"), confidence=self.default_confidence),
                sgst_amount=FieldConfidence(value=Decimal("900.00"), confidence=self.default_confidence),
                igst_amount=FieldConfidence(value=Decimal("0.00"), confidence=self.default_confidence),
                total_amount=FieldConfidence(value=Decimal("11800.00"), confidence=self.default_confidence),
            ),
        ]

        return ExtractionResult(
            header=header,
            lines=lines,
            overall_confidence=self.default_confidence,
            extraction_method="llm_mock",
            raw_response={"mock": True, "size": len(document_bytes), "mime_type": mime_type},
        )
