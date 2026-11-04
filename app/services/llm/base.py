from typing import Protocol

from app.schemas.extraction import ExtractionResult


class BaseLLMClient(Protocol):
    async def extract_invoice(self, document_bytes: bytes, mime_type: str) -> ExtractionResult:
        """Extract invoice data and confidence scores from document binary content."""
        ...
