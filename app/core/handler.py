"""Logika inti pesan masuk. Sprint 0: echo.

Hanya memakai IncomingMessage dan MessagingAdapter.send_text (tanpa detail kanal).
"""

from app.config import Settings
from app.db import SessionFactory, insert_ignore
from app.messaging.base import IncomingMessage, MessagingAdapter
from app.models import MessageLog

REPLY_UNSUPPORTED = "Maaf, jenis pesan ini belum didukung. Kirim teks aja ya."


def handle_incoming(
    session_factory: SessionFactory,
    adapter: MessagingAdapter,
    settings: Settings,
    msg: IncomingMessage,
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
                "body": msg.text if is_owner else None,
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

    # 5. Sprint 0: echo.
    if msg.text is None:
        intent, reply = "unsupported", REPLY_UNSUPPORTED
    else:
        intent, reply = "echo", f"echo: {msg.text}"
    sent_ids = adapter.send_text(msg.chat_id, reply)

    with session_factory() as session:
        insert_ignore(
            session,
            MessageLog.__table__,
            {
                "channel": msg.channel,
                "msg_id": f"out:{sent_ids[0] if sent_ids else msg.msg_id}",
                "direction": "out",
                "body": reply,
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
