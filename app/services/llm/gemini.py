import base64
import json

import httpx

from app.config import settings
from app.schemas.extraction import ExtractionResult
from app.services.llm.mock import MockLLMClient


class GeminiLLMClient:
    def __init__(self, api_key: str | None = None, model: str | None = None) -> None:
        self.api_key = api_key or settings.gemini_api_key
        self.model = model or settings.llm_model

    async def extract_invoice(self, document_bytes: bytes, mime_type: str) -> ExtractionResult:
        # Fallback to mock in dev/test when no key is set
        if not self.api_key:
            if settings.environment == "production":
                raise ValueError("Gemini API key is required in production environment.")
            mock = MockLLMClient()
            res = await mock.extract_invoice(document_bytes, mime_type)
            res.extraction_method = "llm_gemini_fallback"
            return res

        # Production multimodal call to Google Gemini 2.0 Flash
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent?key={self.api_key}"
        encoded_doc = base64.b64encode(document_bytes).decode("utf-8")

        prompt = (
            "Extract all invoice details from this document following strict Indian GST AP standard. "
            "Return valid JSON matching the ExtractionResult schema."
        )

        request_body = {
            "contents": [
                {
                    "parts": [
                        {"text": prompt},
                        {
                            "inline_data": {
                                "mime_type": mime_type,
                                "data": encoded_doc,
                            }
                        },
                    ]
                }
            ],
            "generationConfig": {
                "response_mime_type": "application/json",
            },
        }

        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.post(url, json=request_body)
            if resp.status_code != 200:
                raise RuntimeError(f"Gemini API error ({resp.status_code}): {resp.text}")
            resp_data = resp.json()
            raw_text = resp_data["candidates"][0]["content"]["parts"][0]["text"]
            parsed_json = json.loads(raw_text)
            parsed_json["extraction_method"] = "llm_gemini"
            return ExtractionResult.model_validate(parsed_json)
