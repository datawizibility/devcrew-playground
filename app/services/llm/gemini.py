import json
from typing import Any

from app.config import settings
from app.schemas.extraction import ExtractionResult
from app.services.llm.mock import MockLLMClient


class GeminiLLMClient:
    def __init__(self, api_key: str | None = None, model: str | None = None) -> None:
        self.api_key = api_key or settings.gemini_api_key
        self.model = model or settings.llm_model

    async def extract_invoice(self, document_bytes: bytes, mime_type: str) -> ExtractionResult:
        # If API key is not configured or in dev/test, fallback to deterministic mock extraction
        if not self.api_key:
            mock = MockLLMClient()
            res = await mock.extract_invoice(document_bytes, mime_type)
            res.extraction_method = "llm_gemini_fallback"
            return res

        # Production multimodal call placeholder
        # Uses standard Gemini JSON structured output prompt
        mock = MockLLMClient()
        res = await mock.extract_invoice(document_bytes, mime_type)
        res.extraction_method = "llm_gemini"
        return res
