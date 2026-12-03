"""Adapter WhatsApp Cloud API: HANYA KERANGKA.

Kanal ditunda (lihat docs/HANDOFF.md bagian 7: akun bisnis Meta dibatasi,
WABA diblokir). Jangan dipakai sampai diputuskan untuk dilanjutkan.
"""

from collections.abc import Mapping
from typing import Any

from app.messaging.base import IncomingMessage, MessagingAdapter


class WhatsAppAdapter(MessagingAdapter):
    channel = "whatsapp"

    def verify_request(self, headers: Mapping[str, str], raw_body: bytes) -> bool:
        # TODO: verifikasi X-Hub-Signature-256 (HMAC-SHA256 raw_body dengan App Secret).
        raise NotImplementedError("Kanal WhatsApp ditunda")

    def parse_incoming(self, payload: dict[str, Any]) -> list[IncomingMessage]:
        # TODO: entry[].changes[].value.messages[] -> IncomingMessage(msg_id=wamid).
        raise NotImplementedError("Kanal WhatsApp ditunda")

    def send_text(self, recipient_id: str, text: str) -> list[str]:
        # TODO: POST /{phone_number_id}/messages; perhatikan jendela 24 jam dan biaya per pesan.
        raise NotImplementedError("Kanal WhatsApp ditunda")
