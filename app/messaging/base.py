"""Lapisan pesan. Logika inti hanya memakai IncomingMessage dan send_text,
sehingga kanal (Telegram sekarang, WhatsApp mungkin nanti) bisa diganti."""

from abc import ABC, abstractmethod
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class IncomingMessage:
    channel: str
    msg_id: str  # kunci idempotensi per kanal
    sender_id: str
    text: str | None  # None = bukan pesan teks (stiker, foto, dll.)
    chat_id: str = ""  # tujuan balasan; di chat private sama dengan sender_id
    is_private: bool = True


class MessagingAdapter(ABC):
    channel: str

    @abstractmethod
    def verify_request(self, headers: Mapping[str, str], raw_body: bytes) -> bool:
        """True jika permintaan webhook benar-benar dari penyedia kanal."""

    @abstractmethod
    def parse_incoming(self, payload: dict[str, Any]) -> list[IncomingMessage]:
        """Ubah payload webhook menjadi daftar pesan. Payload lain -> []."""

    @abstractmethod
    def send_text(self, recipient_id: str, text: str) -> list[str]:
        """Kirim teks (dipecah bila perlu). Mengembalikan id pesan terkirim."""
