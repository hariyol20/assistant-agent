"""Antarmuka provider LLM yang bisa diganti (Groq sekarang, Gemini/lainnya nanti).

LLM hanya memilih tool dan mengisi parameter. Eksekusi, angka, dan tanggal
selalu dari kode + database (lihat app/core/agent.py).
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any


class LLMError(Exception):
    """Kegagalan panggilan LLM (jaringan, kuota, respons rusak). Pesannya tanpa API key."""


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    parameters: dict[str, Any]  # JSON Schema (subset yang didukung OpenAI dan Gemini)


@dataclass(frozen=True)
class ToolCall:
    name: str
    args: dict[str, Any]


@dataclass
class LLMResult:
    tool_calls: list[ToolCall] = field(default_factory=list)
    text: str | None = None


class LLMProvider(ABC):
    name: str

    @abstractmethod
    def complete(self, system: str, user_text: str, tools: list[ToolSpec],
                 max_tokens: int = 1024, force_tool: bool = False) -> LLMResult:
        """Satu giliran: prompt sistem + pesan pengguna -> panggilan tool dan/atau teks.
        force_tool: model WAJIB memanggil salah satu tool (ekstraksi/penilaian lowongan)."""
