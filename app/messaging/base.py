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
    # Dokumen (Sprint 5: CV PDF). file_id hanya berarti bagi adapter kanalnya (download_file).
    file_id: str | None = None
    file_name: str | None = None
    file_mime: str | None = None
    file_size: int | None = None
    # Voice note: file_id menunjuk rekaman; duration dalam detik.
    is_voice: bool = False
    duration: int | None = None
    # Foto (struk): file_id menunjuk gambar; caption = keterangan yang diketik pengguna.
    is_photo: bool = False
    caption: str | None = None
    file_kind: str | None = None  # photo | document (untuk lampiran tugas); None = tanpa berkas/voice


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

    def download_file(self, file_id: str, max_bytes: int) -> bytes | None:
        """Isi dokumen dari pesan masuk. None bila lebih besar dari max_bytes."""
        raise NotImplementedError

    def send_stored_file(self, recipient_id: str, kind: str, file_id: str, caption: str = "") -> str:
        """Kirim ulang foto/berkas yang sudah ada di server kanal (tanpa mengunduh). Id pesan terkirim."""
        raise NotImplementedError

    def send_document(self, recipient_id: str, filename: str, data: bytes, caption: str = "") -> str:
        """Kirim berkas (mis. ekspor CSV). Mengembalikan id pesan terkirim."""
        raise NotImplementedError
