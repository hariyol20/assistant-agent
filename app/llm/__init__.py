"""Pemilihan provider LLM dari env (LLM_PROVIDER: groq | gemini | none)."""

import httpx

from app.config import Settings
from app.llm.base import LLMError, LLMProvider, LLMResult, ToolCall, ToolSpec

__all__ = ["LLMError", "LLMProvider", "LLMResult", "ToolCall", "ToolSpec", "build_llm"]

DEFAULT_MODELS = {
    "groq": "openai/gpt-oss-20b",
    # Belum diverifikasi kuota/tool calling tier gratisnya; cek AI Studio bila dipakai.
    "gemini": "gemini-3.1-flash-lite",
}


def build_llm(settings: Settings, client: httpx.Client | None = None) -> LLMProvider | None:
    """None = tanpa LLM (bot tetap jalan dengan pengenal pola kode)."""
    provider = settings.llm_provider.strip().lower()
    model = settings.llm_model.strip() or DEFAULT_MODELS.get(provider, "")
    if provider == "groq":
        key = settings.groq_api_key.get_secret_value()
        if not key:
            return None
        from app.llm.openai_compat import OpenAICompatProvider

        return OpenAICompatProvider(key, model, client=client, timeout=settings.llm_timeout_seconds)
    if provider == "gemini":
        key = settings.gemini_api_key.get_secret_value()
        if not key:
            return None
        from app.llm.gemini import GeminiProvider

        return GeminiProvider(key, model, client=client, timeout=settings.llm_timeout_seconds)
    return None
