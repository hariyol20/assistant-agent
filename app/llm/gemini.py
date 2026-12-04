"""Provider Gemini API (generateContent + functionDeclarations).

Cadangan bila suatu saat ganti provider. PERHATIAN (cek 3 Des 2026, Gemini API
Additional Terms, "Unpaid Services"): di tier gratis, prompt dan respons dipakai
Google untuk mengembangkan produk dan bisa dibaca reviewer manusia; Google
meminta tidak mengirim info pribadi/sensitif. Karena itu default proyek = Groq.
Belum diuji langsung ke API sungguhan (hanya tes dengan transport tiruan).
"""

import httpx

from app.llm.base import LLMError, LLMProvider, LLMResult, ToolCall, ToolSpec

GEMINI_BASE_URL = "https://generativelanguage.googleapis.com/v1beta"


class GeminiProvider(LLMProvider):
    name = "gemini"

    def __init__(self, api_key: str, model: str, client: httpx.Client | None = None, timeout: float = 15.0) -> None:
        self._key = api_key
        self._model = model
        self._client = client or httpx.Client(timeout=timeout)

    def complete(self, system: str, user_text: str, tools: list[ToolSpec],
                 max_tokens: int = 1024, force_tool: bool = False) -> LLMResult:
        if not self._key:
            raise LLMError("gemini: API key belum diisi")
        body: dict = {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": user_text}]}],
            "generationConfig": {"temperature": 0},  # max_tokens diabaikan (model thinking)
        }
        if tools:
            body["tools"] = [{"functionDeclarations": [
                {"name": t.name, "description": t.description, "parameters": t.parameters} for t in tools
            ]}]
            if force_tool:
                body["toolConfig"] = {"functionCallingConfig": {"mode": "ANY"}}
        url = f"{GEMINI_BASE_URL}/models/{self._model}:generateContent"
        try:
            # Key di header (bukan query string) agar tidak ikut tercatat bersama URL.
            r = self._client.post(url, json=body, headers={"x-goog-api-key": self._key})
        except httpx.HTTPError as exc:
            raise LLMError(f"gemini: {type(exc).__name__}") from None
        try:
            data = r.json()
        except ValueError:
            data = {}
        if r.status_code != 200:
            status = ((data.get("error") or {}).get("status") or "") if isinstance(data, dict) else ""
            raise LLMError(f"gemini: HTTP {r.status_code} {status}".strip())
        try:
            parts = data["candidates"][0]["content"]["parts"]
        except (KeyError, IndexError, TypeError):
            raise LLMError("gemini: respons tanpa candidates") from None
        calls, texts = [], []
        for p in parts:
            fc = p.get("functionCall")
            if fc and fc.get("name"):
                args = fc.get("args") or {}
                calls.append(ToolCall(fc["name"], args if isinstance(args, dict) else {}))
            elif isinstance(p.get("text"), str) and not p.get("thought"):
                texts.append(p["text"])
        text = "".join(texts).strip()
        return LLMResult(tool_calls=calls, text=text or None)
