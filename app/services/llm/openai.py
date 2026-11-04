import base64
import json

import httpx

from app.config import settings
from app.schemas.extraction import ExtractionResult
from app.services.llm.mock import MockLLMClient


class OpenAILLMClient:
    def __init__(self, api_key: str | None = None, model: str | None = None) -> None:
        self.api_key = api_key or settings.openai_api_key
        self.model = model or "gpt-4o"
        self.base_url = (settings.openai_base_url or "https://api.openai.com/v1").rstrip("/")

    async def extract_invoice(self, document_bytes: bytes, mime_type: str) -> ExtractionResult:
        if not self.api_key:
            if settings.environment == "production":
                raise ValueError("OpenAI API key is required in production environment.")
            mock = MockLLMClient()
            res = await mock.extract_invoice(document_bytes, mime_type)
            res.extraction_method = "llm_openai_fallback"
            return res

        encoded_doc = base64.b64encode(document_bytes).decode("utf-8")
        url = f"{self.base_url}/chat/completions"
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        prompt = (
            "Extract all invoice details from this document following strict Indian GST AP standard. "
            "Return valid JSON matching the ExtractionResult schema."
        )

        content_part = (
            {"type": "image_url", "image_url": {"url": f"data:{mime_type};base64,{encoded_doc}"}}
            if mime_type.startswith("image/")
            else {"type": "text", "text": f"[Document base64 data ({mime_type})]: {encoded_doc}"}
        )

        request_body = {
            "model": self.model,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": prompt},
                {"role": "user", "content": [content_part]},
            ],
        }

        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.post(url, json=request_body, headers=headers)
            if resp.status_code != 200:
                raise RuntimeError(f"OpenAI API error ({resp.status_code}): {resp.text}")
            resp_data = resp.json()
            raw_text = resp_data["choices"][0]["message"]["content"]
            parsed_json = json.loads(raw_text)
            parsed_json["extraction_method"] = "llm_openai"
            return ExtractionResult.model_validate(parsed_json)
