import json

import httpx
import pytest

from app.config import Settings
from app.llm import build_llm
from app.llm.base import LLMError, ToolSpec
from app.llm.gemini import GeminiProvider
from app.llm.openai_compat import OpenAICompatProvider

TOOLS = [ToolSpec("undo_last", "Batalkan", {"type": "object", "properties": {}})]
KEY = "gsk_RAHASIA_123"


def _client(handler) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_groq_tool_call_dan_permintaan():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["auth"] = request.headers["authorization"]
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json={"choices": [{"message": {
            "content": None,
            "tool_calls": [{"id": "1", "type": "function",
                            "function": {"name": "undo_last", "arguments": "{}"}}],
        }}]})

    llm = OpenAICompatProvider(KEY, "openai/gpt-oss-20b", client=_client(handler))
    result = llm.complete("sys", "undo", TOOLS)
    assert [c.name for c in result.tool_calls] == ["undo_last"]
    assert seen["url"] == "https://api.groq.com/openai/v1/chat/completions"
    assert seen["auth"] == f"Bearer {KEY}"
    assert seen["body"]["tools"][0]["function"]["name"] == "undo_last"
    assert seen["body"]["reasoning_effort"] == "low"
    assert seen["body"]["messages"][1] == {"role": "user", "content": "undo"}


def test_groq_teks_saja():
    def handler(request):
        return httpx.Response(200, json={"choices": [{"message": {"content": " Halo! "}}]})

    result = OpenAICompatProvider(KEY, "m", client=_client(handler)).complete("s", "halo", TOOLS)
    assert result.tool_calls == [] and result.text == "Halo!"


@pytest.mark.parametrize("status", [400, 429, 500])
def test_groq_error_jadi_llmerror_tanpa_key(status):
    def handler(request):
        return httpx.Response(status, json={"error": {"code": "rate_limit_exceeded", "message": KEY}})

    with pytest.raises(LLMError) as info:
        OpenAICompatProvider(KEY, "m", client=_client(handler)).complete("s", "x", TOOLS)
    assert KEY not in str(info.value)


def test_groq_error_jaringan():
    def handler(request):
        raise httpx.ConnectTimeout("timeout")

    with pytest.raises(LLMError):
        OpenAICompatProvider(KEY, "m", client=_client(handler)).complete("s", "x", TOOLS)


def test_gemini_function_call():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["key"] = request.headers["x-goog-api-key"]
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [
            {"functionCall": {"name": "undo_last", "args": {}}}]}}]})

    result = GeminiProvider(KEY, "gemini-x", client=_client(handler)).complete("s", "undo", TOOLS)
    assert [c.name for c in result.tool_calls] == ["undo_last"]
    assert KEY not in seen["url"] and seen["key"] == KEY


def test_build_llm_tanpa_key_none():
    assert build_llm(Settings(_env_file=None, llm_provider="groq", groq_api_key="")) is None
    assert build_llm(Settings(_env_file=None, llm_provider="none", groq_api_key="x")) is None
    llm = build_llm(Settings(_env_file=None, llm_provider="groq", groq_api_key="x"))
    assert llm is not None and llm.name == "groq"


def test_api_key_ikut_disensor():
    s = Settings(_env_file=None, groq_api_key=KEY)
    assert KEY in s.secret_values()


def test_parameter_opsional_tanpa_enum():
    """Groq menolak panggilan (400 tool_use_failed) bila model mengisi "" di luar enum."""
    from app.core.agent import TOOLS as AGENT_TOOLS

    def walk(schema, required=True, path=""):
        if "enum" in schema:
            assert required, f"enum di parameter opsional: {path}"
        for name, sub in (schema.get("properties") or {}).items():
            walk(sub, name in (schema.get("required") or []), f"{path}.{name}")
        if "items" in schema:
            walk(schema["items"], required, path + "[]")

    for tool in AGENT_TOOLS:
        walk(tool.parameters, True, tool.name)


def test_groq_tool_use_failed_dicoba_sekali_lagi():
    calls = []

    def handler(request):
        calls.append(1)
        if len(calls) == 1:
            return httpx.Response(400, json={"error": {"code": "tool_use_failed", "message": "Failed to parse"}})
        return httpx.Response(200, json={"choices": [{"message": {"content": None, "tool_calls": [
            {"id": "1", "type": "function", "function": {"name": "undo_last", "arguments": "{}"}}]}}]})

    result = OpenAICompatProvider(KEY, "m", client=_client(handler)).complete("s", "undo", TOOLS)
    assert [c.name for c in result.tool_calls] == ["undo_last"] and len(calls) == 2


def test_groq_tool_use_failed_dua_kali_jadi_error():
    calls = []

    def handler(request):
        calls.append(1)
        return httpx.Response(400, json={"error": {"code": "tool_use_failed", "message": "x"}})

    with pytest.raises(LLMError):
        OpenAICompatProvider(KEY, "m", client=_client(handler)).complete("s", "x", TOOLS)
    assert len(calls) == 2
