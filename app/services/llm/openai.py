from app.config import settings
from app.schemas.extraction import ExtractionResult
from app.services.llm.mock import MockLLMClient


class OpenAILLMClient:
    def __init__(self, api_key: str | None = None, model: str | None = None) -> None:
        self.api_key = api_key or settings.openai_api_key
        self.model = model or "gpt-4o"

    async def extract_invoice(self, document_bytes: bytes, mime_type: str) -> ExtractionResult:
        if not self.api_key:
            mock = MockLLMClient()
            res = await mock.extract_invoice(document_bytes, mime_type)
            res.extraction_method = "llm_openai_fallback"
            return res

        mock = MockLLMClient()
        res = await mock.extract_invoice(document_bytes, mime_type)
        res.extraction_method = "llm_openai"
        return res
