import pytest
from app.services.llm.base import BaseLLMClient
from app.services.llm.factory import get_llm_client
from app.services.llm.mock import MockLLMClient


async def test_mock_llm_client_extraction():
    client = MockLLMClient()
    pdf_bytes = b"%PDF-1.4 sample invoice bytes"
    result = await client.extract_invoice(pdf_bytes, "application/pdf")

    assert result.extraction_method == "llm_mock"
    assert result.overall_confidence > 0.8
    assert result.header.invoice_number.value is not None
    assert result.header.total_amount.value is not None
    assert len(result.lines) > 0


def test_get_llm_client_returns_configured_client(monkeypatch):
    monkeypatch.setattr("app.config.settings.llm_provider", "mock")
    client = get_llm_client()
    assert isinstance(client, MockLLMClient)
