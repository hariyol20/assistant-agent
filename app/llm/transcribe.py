"""Transkripsi voice note lewat Groq Whisper (endpoint berformat OpenAI).

Cek 9 Des 2026 (console.groq.com/docs/speech-to-text): format ogg didukung, maks. 25 MB di tier
gratis, model produksi whisper-large-v3-turbo. Data: lihat catatan di openai_compat.py.
Audio hanya diteruskan, tidak disimpan di database maupun disk.
"""

import httpx

from app.llm.base import LLMError
from app.llm.openai_compat import GROQ_BASE_URL

DEFAULT_MODEL = "whisper-large-v3-turbo"
# Contoh gaya tulisan: mendorong angka ditulis sebagai digit dan istilah lokal dieja benar.
STYLE_PROMPT = "Makan siang 25.000, kopi 18rb, parkir 2.000, bayar kos 1.550.000. Besok jam 9 meeting."


class GroqTranscriber:
    def __init__(self, api_key: str, model: str = DEFAULT_MODEL, client: httpx.Client | None = None,
                 timeout: float = 20.0) -> None:
        self._key = api_key
        self._model = model
        self._url = GROQ_BASE_URL + "/audio/transcriptions"
        self._client = client or httpx.Client(timeout=timeout)
        self._timeout = timeout

    def transcribe(self, audio: bytes, filename: str = "voice.ogg", mime: str = "audio/ogg") -> str:
        try:
            r = self._client.post(
                self._url,
                headers={"Authorization": f"Bearer {self._key}"},
                data={"model": self._model, "language": "id", "prompt": STYLE_PROMPT,
                      "temperature": "0", "response_format": "json"},
                files={"file": (filename, audio, mime)},
                timeout=self._timeout,
            )
        except httpx.HTTPError as exc:
            raise LLMError(f"transkripsi: {type(exc).__name__}") from None
        if r.status_code != 200:
            raise LLMError(f"transkripsi: HTTP {r.status_code}")
        try:
            text = r.json()["text"]
        except (ValueError, KeyError, TypeError):
            raise LLMError("transkripsi: respons tidak dikenali") from None
        return str(text).strip()
