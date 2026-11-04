from app.config import settings
from app.services.llm.base import BaseLLMClient
from app.services.llm.gemini import GeminiLLMClient
from app.services.llm.mock import MockLLMClient
from app.services.llm.openai import OpenAILLMClient


def get_llm_client() -> BaseLLMClient:
    provider = settings.llm_provider.lower()
    if provider == "mock":
        return MockLLMClient()
    if provider == "gemini":
        return GeminiLLMClient()
    if provider == "openai":
        return OpenAILLMClient()
    raise ValueError(f"Unknown LLM provider: {settings.llm_provider}")
