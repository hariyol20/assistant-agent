"""Logika inti pesan masuk: agent to-do + keuangan (app/core/agent.py).

Hanya memakai IncomingMessage dan MessagingAdapter.send_text (tanpa detail kanal).
"""

from datetime import UTC, datetime

from app.config import Settings
from app.core.agent import respond, respond_file
from app.core.voice import voice_to_text
from app.db import SessionFactory, insert_ignore
from app.errors import log_error
from app.finance.export import parse_export_command, run_export
from app.finance.fmt import today_wib
from app.finance.receipt import MAX_IMAGE_BYTES, respond_receipt
from app.llm.base import LLMProvider
from app.llm.transcribe import GroqTranscriber
from app.llm.vision import GroqVision
from app.messaging.base import IncomingMessage, MessagingAdapter
from app.models import MessageLog
from app.tasks.attachments import attachment_from_message, reset_files, take_files
from app.tasks.parsing import match_attach_caption
from app.tasks.service import attach_to_task, offer_attach
from app.web.commands import LINK_INTENT, LOG_PLACEHOLDER

REPLY_UNSUPPORTED = "Maaf, jenis pesan ini belum didukung. Kirim teks, voice note, atau foto struk ya (atau CV dalam PDF)."
MAX_CV_BYTES = 5 * 1024 * 1024
REPLY_ERROR = "Waduh, ada error di sisiku. Nggak ada yang berubah; coba kirim lagi ya."


def _is_pdf(msg: IncomingMessage) -> bool:
    return msg.file_mime == "application/pdf" or (msg.file_name or "").lower().endswith(".pdf")


def _resend_files(
    session_factory: SessionFactory, adapter: MessagingAdapter, settings: Settings, msg: IncomingMessage
) -> None:
    """Kirim ulang lampiran tugas yang disebut jawaban tadi. Satu berkas gagal tidak menggagalkan yang lain."""
    for f in take_files():
        try:
            adapter.send_stored_file(msg.chat_id, f.kind, f.file_id, f.caption)
        except Exception as exc:
            log_error(session_factory, settings, "agent:lampiran", exc, {"msg_id": msg.msg_id})
            try:
                adapter.send_text(msg.chat_id, f"(Lampiran {f.name} gagal dikirim ulang.)")
            except Exception:  # sudah dicatat; jangan menjatuhkan sisa alur
                pass


def handle_incoming(
    session_factory: SessionFactory,
    adapter: MessagingAdapter,
    settings: Settings,
    msg: IncomingMessage,
    llm: LLMProvider | None = None,
    now: datetime | None = None,
    transcriber: GroqTranscriber | None = None,
    vision: GroqVision | None = None,
) -> str:
    """Proses satu pesan. Mengembalikan label hasil (untuk log dan tes)."""
    is_owner = not settings.setup_mode and msg.sender_id == settings.owner_telegram_id

    # 1. Idempotensi: klaim (channel, msg_id) dulu dan commit sebelum membalas.
    #    Isi pesan hanya disimpan untuk pemilik.
    with session_factory() as session:
        fresh = insert_ignore(
            session,
            MessageLog.__table__,
            {
                "channel": msg.channel,
                "msg_id": msg.msg_id,
                "direction": "in",
                "body": (msg.text or msg.caption) if is_owner else None,
            },
            ["channel", "msg_id"],
        )
        session.commit()
    if not fresh:
        return "duplicate"

    # 2. Hanya chat private.
    if not msg.is_private:
        return "ignored_non_private"

    # 3. Mode setup: OWNER_TELEGRAM_ID kosong -> hanya beri tahu ID pengirim.
    if settings.setup_mode:
        adapter.send_text(msg.chat_id, f"ID kamu: {msg.sender_id}")
        return "setup"

    # 4. Whitelist.
    if not is_owner:
        return "ignored_sender"

    # 5. Agent (to-do + keuangan). Diproses sebelum webhook membalas 200 (serverless).
    text = msg.text
    heard, voice_reply = "", ""
    if msg.is_voice and msg.file_id:
        spoken, voice_reply = voice_to_text(session_factory, adapter, settings, msg, transcriber)
        if spoken:
            text, heard = spoken, f"🎙️ Kedengarannya: \"{spoken}\"\n\n"
            with session_factory() as session:
                session.execute(
                    MessageLog.__table__.update()
                    .where(MessageLog.channel == msg.channel, MessageLog.msg_id == msg.msg_id)
                    .values(body=spoken)
                )
                session.commit()

    moment = now or datetime.now(UTC)
    reset_files()  # berkas lampiran yang akan dikirim ulang setelah jawaban teks (daftar tugas)
    attachment = attachment_from_message(msg, today_wib(moment))
    attach_target = match_attach_caption(msg.caption) if attachment else None

    if voice_reply:
        intent, reply = "voice_failed", voice_reply
    elif attachment and attach_target:  # "untuk tugas X": lampirkan ke tugas itu
        try:
            intent, reply = attach_to_task(session_factory, msg.msg_id, attachment, attach_target, moment)
        except Exception as exc:
            log_error(session_factory, settings, "agent:lampiran", exc, {"msg_id": msg.msg_id})
            intent, reply = "error", REPLY_ERROR
    elif msg.is_photo and msg.file_id:  # foto struk: tampilkan dulu, simpan setelah "ya"
        try:
            too_big = (msg.file_size or 0) > MAX_IMAGE_BYTES
            intent, reply = respond_receipt(
                session_factory, settings, msg.msg_id, msg.caption or "", msg.file_mime or "image/jpeg",
                (lambda: None) if too_big else (lambda: adapter.download_file(msg.file_id, MAX_IMAGE_BYTES)),
                vision, moment, attachment,
            )
        except Exception as exc:
            log_error(session_factory, settings, "agent:struk", exc, {"msg_id": msg.msg_id})
            intent, reply = "error", REPLY_ERROR
    elif (text is None or not text.strip()) and msg.file_id and not _is_pdf(msg) and attachment:
        # Berkas selain PDF/gambar (Word, Excel, dll.): bukan CV atau struk, tanya mau dilampirkan ke mana.
        try:
            intent, reply = offer_attach(session_factory, msg.msg_id, attachment, moment)
        except Exception as exc:
            log_error(session_factory, settings, "agent:lampiran", exc, {"msg_id": msg.msg_id})
            intent, reply = "error", REPLY_ERROR
    elif (text is None or not text.strip()) and msg.file_id:
        try:
            too_big = msg.file_size is not None and msg.file_size > MAX_CV_BYTES
            intent, reply = respond_file(
                session_factory, settings, msg.msg_id, msg.file_name or "", msg.file_mime or "",
                (lambda: None) if too_big else (lambda: adapter.download_file(msg.file_id, MAX_CV_BYTES)),
                llm, moment,
            )
        except Exception as exc:
            log_error(session_factory, settings, "agent:file", exc, {"msg_id": msg.msg_id})
            intent, reply = "error", REPLY_ERROR
    elif text is None or not text.strip():
        intent, reply = "unsupported", REPLY_UNSUPPORTED
    else:
        try:
            export_req = parse_export_command(text)
            if export_req is not None:  # K-09: ekspor CSV (baca saja, kirim berkas)
                intent, reply = run_export(
                    session_factory, adapter, msg.chat_id, export_req, now or datetime.now(UTC)
                )
            else:
                intent, reply = respond(
                    session_factory, settings, msg.msg_id, text, llm, now or datetime.now(UTC)
                )
        except Exception as exc:  # transaksi DB di agent di-rollback; tetap balas pengguna
            log_error(session_factory, settings, "agent", exc, {"msg_id": msg.msg_id})
            intent, reply = "error", REPLY_ERROR
    reply = heard + reply  # tampilkan yang terdengar agar salah dengar langsung ketahuan
    sent_ids = adapter.send_text(msg.chat_id, reply)
    _resend_files(session_factory, adapter, settings, msg)

    with session_factory() as session:
        insert_ignore(
            session,
            MessageLog.__table__,
            {
                "channel": msg.channel,
                "msg_id": f"out:{sent_ids[0] if sent_ids else msg.msg_id}",
                "direction": "out",
                "body": LOG_PLACEHOLDER if intent == LINK_INTENT else reply,
                "intent": intent,
            },
            ["channel", "msg_id"],
        )
        session.execute(
            MessageLog.__table__.update()
            .where(MessageLog.channel == msg.channel, MessageLog.msg_id == msg.msg_id)
            .values(intent=intent)
        )
        session.commit()
    return intent
