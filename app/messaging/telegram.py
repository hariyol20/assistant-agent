"""Adapter Telegram Bot API.

Token bot ada di URL API (https://api.telegram.org/bot<token>/...), jadi semua
error httpx diganti TelegramError tanpa URL agar token tidak bocor ke log.
"""

import hmac
import re
import time
from collections.abc import Callable, Mapping
from typing import Any

import httpx

from app.messaging.base import IncomingMessage, MessagingAdapter

API_BASE = "https://api.telegram.org"
MAX_MESSAGE_LEN = 4096
MAX_CAPTION_LEN = 1024
MAX_RETRY_WAIT_SECONDS = 5.0  # 429 dengan retry_after lebih lama: menyerah, jangan habiskan durasi fungsi
CONNECT_ATTEMPTS, CONNECT_RETRY_SECONDS = 3, 1.0  # gagal tersambung: balasan jangan langsung hilang
SECRET_HEADER = "x-telegram-bot-api-secret-token"
SECRET_TOKEN_RE = re.compile(r"[A-Za-z0-9_-]{1,256}")


class TelegramError(Exception):
    """Kegagalan panggilan Bot API. Pesannya tidak pernah memuat token."""


def split_text(text: str, limit: int = MAX_MESSAGE_LEN) -> list[str]:
    """Pecah teks menjadi potongan <= limit karakter, utamakan memotong di baris baru."""
    if len(text) <= limit:
        return [text]
    chunks: list[str] = []
    rest = text
    while len(rest) > limit:
        cut = rest.rfind("\n", 0, limit + 1)
        if cut <= 0:
            chunks.append(rest[:limit])
            rest = rest[limit:]
        else:
            chunks.append(rest[:cut])
            rest = rest[cut + 1 :]  # buang baris baru di titik potong
    if rest:
        chunks.append(rest)
    return chunks


IMAGE_MIMES = ("image/jpeg", "image/png", "image/webp")
PHOTO_MAX_BYTES = 3 * 1024 * 1024


def _largest_photo(sizes: Any) -> dict[str, Any] | None:
    """Telegram mengirim satu foto dalam beberapa ukuran: ambil yang terbesar yang masih wajar."""
    if not isinstance(sizes, list):
        return None
    found = [p for p in sizes if isinstance(p, dict) and p.get("file_id")]
    if not found:
        return None
    fits = [p for p in found if (p.get("file_size") or 0) <= PHOTO_MAX_BYTES]
    return max(fits or found, key=lambda p: (p.get("width") or 0) * (p.get("height") or 0))


class TelegramAdapter(MessagingAdapter):
    channel = "telegram"

    def __init__(
        self,
        bot_token: str,
        webhook_secret: str,
        client: httpx.Client | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._token = bot_token
        self._secret = webhook_secret
        self._client = client or httpx.Client(timeout=10.0)
        self._sleep = sleep

    def verify_request(self, headers: Mapping[str, str], raw_body: bytes) -> bool:
        if not self._secret:
            return False  # gagal tertutup bila rahasia belum disetel
        received = next((v for k, v in headers.items() if k.lower() == SECRET_HEADER), None)
        if received is None:
            return False
        return hmac.compare_digest(received.encode("utf-8"), self._secret.encode("utf-8"))

    def parse_incoming(self, payload: dict[str, Any]) -> list[IncomingMessage]:
        update_id = payload.get("update_id")
        message = payload.get("message")
        if update_id is None or not isinstance(message, dict):
            return []
        chat = message.get("chat") or {}
        sender = message.get("from") or {}
        text = message.get("text")
        voice = message.get("voice") if isinstance(message.get("voice"), dict) else None
        photo = _largest_photo(message.get("photo"))
        doc = voice or photo or (message.get("document") if isinstance(message.get("document"), dict) else {})
        mime = "image/jpeg" if photo else str(doc.get("mime_type") or "")[:100] or None
        is_photo = voice is None and mime in IMAGE_MIMES  # foto biasa, atau gambar dikirim sebagai file
        caption = message.get("caption")
        return [
            IncomingMessage(
                channel=self.channel,
                msg_id=str(update_id),
                sender_id=str(sender.get("id", "")),
                text=text if isinstance(text, str) else None,
                chat_id=str(chat.get("id", "")),
                is_private=chat.get("type") == "private",
                file_id=str(doc["file_id"]) if doc.get("file_id") else None,
                file_name=str(doc.get("file_name") or "")[:200] or None,
                file_mime=mime,
                file_size=int(doc["file_size"]) if isinstance(doc.get("file_size"), int) else None,
                is_voice=voice is not None,
                duration=voice["duration"] if voice and isinstance(voice.get("duration"), int) else None,
                is_photo=is_photo,
                caption=caption[:200] if isinstance(caption, str) else None,
                file_kind=None if voice is not None else "photo" if photo else "document" if doc.get("file_id") else None,
            )
        ]

    def _post(self, method: str, url: str, params: dict[str, Any], files: dict[str, Any] | None) -> httpx.Response:
        """Hanya gagal TERSAMBUNG (permintaan belum sampai ke Telegram) yang dicoba lagi; gagal setelah
        terkirim tidak, supaya pesan tidak dobel."""
        for attempt in range(CONNECT_ATTEMPTS):
            try:
                if files:
                    return self._client.post(url, data=params, files=files, timeout=30.0)
                return self._client.post(url, json=params)
            except (httpx.ConnectError, httpx.ConnectTimeout) as exc:
                if attempt == CONNECT_ATTEMPTS - 1:
                    raise TelegramError(f"{method}: {type(exc).__name__}") from None
                self._sleep(CONNECT_RETRY_SECONDS)
            except httpx.HTTPError as exc:
                raise TelegramError(f"{method}: {type(exc).__name__}") from None
        raise TelegramError(f"{method}: gagal tersambung")  # pragma: no cover

    def call(self, method: str, params: dict[str, Any], files: dict[str, Any] | None = None) -> Any:
        """Panggil Bot API. Hormati 429 (retry_after) dengan satu kali coba ulang singkat.
        `files` (httpx): kirim multipart/form-data, `params` menjadi field form."""
        if not self._token:
            raise TelegramError("TELEGRAM_BOT_TOKEN belum diisi")
        url = f"{API_BASE}/bot{self._token}/{method}"
        for attempt in range(2):
            response = self._post(method, url, params, files)
            try:
                data = response.json()
            except ValueError:
                data = {}
            if response.status_code == 429 and attempt == 0:
                wait = float((data.get("parameters") or {}).get("retry_after", 1))
                if wait <= MAX_RETRY_WAIT_SECONDS:
                    self._sleep(wait)
                    continue
            if not data.get("ok"):
                description = str(data.get("description", ""))[:200]
                raise TelegramError(f"{method}: HTTP {response.status_code} {description}".strip())
            return data.get("result")
        raise TelegramError(f"{method}: gagal setelah coba ulang")  # pragma: no cover

    def download_file(self, file_id: str, max_bytes: int) -> bytes | None:
        """getFile lalu unduh (Bot API: maks. 20 MB). URL unduhan memuat token: error tanpa URL."""
        info = self.call("getFile", {"file_id": file_id}) or {}
        path = info.get("file_path")
        if not path:
            raise TelegramError("getFile: tanpa file_path")
        if isinstance(info.get("file_size"), int) and info["file_size"] > max_bytes:
            return None
        try:
            response = self._client.get(f"{API_BASE}/file/bot{self._token}/{path}")
        except httpx.HTTPError as exc:
            raise TelegramError(f"download: {type(exc).__name__}") from None
        if response.status_code != 200:
            raise TelegramError(f"download: HTTP {response.status_code}")
        return response.content if len(response.content) <= max_bytes else None

    def send_stored_file(self, recipient_id: str, kind: str, file_id: str, caption: str = "") -> str:
        """Kirim ulang dengan file_id (sendPhoto/sendDocument): tanpa unduh-ulang, tanpa batas 20 MB."""
        method, field = ("sendPhoto", "photo") if kind == "photo" else ("sendDocument", "document")
        params: dict[str, Any] = {"chat_id": recipient_id, field: file_id}
        if caption:
            params["caption"] = caption[:MAX_CAPTION_LEN]
        result = self.call(method, params)
        return str((result or {}).get("message_id", ""))

    def send_document(self, recipient_id: str, filename: str, data: bytes, caption: str = "") -> str:
        """sendDocument (multipart). Bot boleh mengirim berkas sampai 50 MB; caption maks. 1024 karakter."""
        params: dict[str, Any] = {"chat_id": recipient_id}
        if caption:
            params["caption"] = caption[:MAX_CAPTION_LEN]
        result = self.call("sendDocument", params, files={"document": (filename, data, "text/csv")})
        return str((result or {}).get("message_id", ""))

    def send_text(self, recipient_id: str, text: str) -> list[str]:
        sent: list[str] = []
        for chunk in split_text(text):
            result = self.call("sendMessage", {"chat_id": recipient_id, "text": chunk})
            sent.append(str((result or {}).get("message_id", "")))
        return sent
