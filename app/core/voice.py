"""Voice note -> teks. Hasilnya diproses persis seperti pesan ketikan (handler.py)."""

from collections.abc import Callable

from app.config import Settings
from app.db import SessionFactory
from app.errors import log_error
from app.llm.base import LLMError
from app.llm.transcribe import GroqTranscriber
from app.messaging.base import IncomingMessage, MessagingAdapter
from app.spoken import normalize_transcript

MAX_SECONDS = 120
MAX_BYTES = 5 * 1024 * 1024

REPLY_OFF = "Voice note belum aktif (GROQ_API_KEY kosong). Ketik aja dulu ya."
REPLY_TOO_LONG = f"Rekamannya kepanjangan. Maksimal {MAX_SECONDS // 60} menit ya."
REPLY_FAILED = "Voice note-nya belum bisa kubaca sekarang. Coba kirim lagi atau ketik aja ya."
REPLY_SILENT = "Aku nggak dengar apa-apa di rekaman itu. Coba ulangi ya."


def voice_to_text(
    session_factory: SessionFactory,
    adapter: MessagingAdapter,
    settings: Settings,
    msg: IncomingMessage,
    transcriber: GroqTranscriber | None,
) -> tuple[str | None, str]:
    """(teks, "") bila berhasil; (None, balasan) bila rekaman tidak bisa dipakai."""
    if transcriber is None:
        return None, REPLY_OFF
    if (msg.duration or 0) > MAX_SECONDS or (msg.file_size or 0) > MAX_BYTES:
        return None, REPLY_TOO_LONG
    download: Callable[[], bytes | None] = lambda: adapter.download_file(msg.file_id or "", MAX_BYTES)
    try:
        audio = download()
        if audio is None:
            return None, REPLY_TOO_LONG
        text = normalize_transcript(transcriber.transcribe(audio))
    except LLMError as exc:
        log_error(session_factory, settings, "llm:voice", exc, {"msg_id": msg.msg_id})
        return None, REPLY_FAILED
    except Exception as exc:  # gagal unduh dari Telegram, dll.
        log_error(session_factory, settings, "agent:voice", exc, {"msg_id": msg.msg_id})
        return None, REPLY_FAILED
    return (text, "") if text else (None, REPLY_SILENT)
