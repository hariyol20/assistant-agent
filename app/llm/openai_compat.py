"""Provider berformat OpenAI Chat Completions (Groq: https://api.groq.com/openai/v1).

Groq (cek 3 Des 2026, Groq Services Agreement 4.2 + console.groq.com/docs/your-data):
input/output tidak dipakai untuk training; default tidak disimpan, kecuali log
reliabilitas/abuse sampai 30 hari (bisa opt-out di Data Controls).
"""

import json

import httpx

from app.llm.base import LLMError, LLMProvider, LLMResult, ToolCall, ToolSpec

GROQ_BASE_URL = "https://api.groq.com/openai/v1"
RETRY_TOOL_USE_FAILED = 1


class OpenAICompatProvider(LLMProvider):
    def __init__(
        self,
        api_key: str,
        model: str,
        base_url: str = GROQ_BASE_URL,
        client: httpx.Client | None = None,
        timeout: float = 15.0,
        name: str = "groq",
    ) -> None:
        self.name = name
        self._key = api_key
        self._model = model
        self._url = base_url.rstrip("/") + "/chat/completions"
        self._client = client or httpx.Client(timeout=timeout)

    def complete(self, system: str, user_text: str, tools: list[ToolSpec],
                 max_tokens: int = 1024, force_tool: bool = False) -> LLMResult:
        if not self._key:
            raise LLMError(f"{self.name}: API key belum diisi")
        body: dict = {
            "model": self._model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user_text},
            ],
            "temperature": 0,
            "max_completion_tokens": max_tokens,
        }
        if tools:
            body["tools"] = [
                {"type": "function", "function": {"name": t.name, "description": t.description,
                                                  "parameters": t.parameters}}
                for t in tools
            ]
            body["tool_choice"] = "required" if force_tool else "auto"
        if self._model.startswith("openai/gpt-oss"):
            body["reasoning_effort"] = "low"  # model penalaran: hemat token dan waktu
        for attempt in range(1 + RETRY_TOOL_USE_FAILED):
            try:
                r = self._client.post(self._url, json=body, headers={"Authorization": f"Bearer {self._key}"})
            except httpx.HTTPError as exc:
                raise LLMError(f"{self.name}: {type(exc).__name__}") from None
            try:
                data = r.json()
            except ValueError:
                data = {}
            if r.status_code == 200:
                break
            err = (data.get("error") or {}) if isinstance(data, dict) else {}
            code = err.get("code") or err.get("type") or ""
            # gpt-oss sesekali menulis JSON argumen yang rusak (400 tool_use_failed): coba sekali lagi.
            if code == "tool_use_failed" and attempt < RETRY_TOOL_USE_FAILED:
                continue
            raise LLMError(f"{self.name}: HTTP {r.status_code} {code}".strip())
        try:
            message = data["choices"][0]["message"]
        except (KeyError, IndexError, TypeError):
            raise LLMError(f"{self.name}: respons tanpa choices") from None
        calls = []
        for tc in message.get("tool_calls") or []:
            fn = tc.get("function") or {}
            try:
                args = json.loads(fn.get("arguments") or "{}")
            except ValueError:
                raise LLMError(f"{self.name}: argumen tool bukan JSON") from None
            if fn.get("name"):
                calls.append(ToolCall(fn["name"], args if isinstance(args, dict) else {}))
        text = message.get("content")
        return LLMResult(tool_calls=calls, text=text.strip() if isinstance(text, str) and text.strip() else None)
