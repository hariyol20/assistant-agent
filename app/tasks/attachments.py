"""Lampiran tugas: link/catatan (di tasks.notes) dan foto/berkas Telegram (tabel task_attachments).

Isi berkas tidak pernah disimpan di sini: hanya `file_id` Telegram. Bot mengirim ulang berkas dengan
file_id itu; dashboard mengambilnya lewat getFile. Modul ini hanya berisi fungsi murni dan kueri baca.
"""

import re
from collections.abc import Iterable
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import date
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import TaskAttachment

URL_RE = re.compile(r"https?://[^\s<>\"']+", re.IGNORECASE)
MAX_NOTE_LINES = 4  # baris catatan per tugas di jawaban bot
MAX_LINE = 300
MAX_SEND = 5  # berkas yang dikirim ulang bersama daftar tugas
MAX_SEND_EXPLICIT = 10  # ... bersama perintah "lampiran <tugas>"


def urls_in(text: str) -> list[str]:
    """Alamat http/https di teks (tanpa tanda baca penutup kalimat). Skema lain (javascript:, file:) diabaikan."""
    return [u.rstrip(".,;:!?)]}") for u in URL_RE.findall(text or "")]


def note_lines(notes: str | None) -> list[tuple[str, str]]:
    """Catatan tugas -> [(jenis, teks)], jenis 'link' bila barisnya memuat alamat, selain itu 'note'."""
    out: list[tuple[str, str]] = []
    for raw in (notes or "").splitlines():
        line = raw.strip()
        if line:
            out.append(("link" if urls_in(line) else "note", line[:MAX_LINE]))
    return out[:MAX_NOTE_LINES]


def size_text(size: int | None) -> str:
    if not size:
        return ""
    if size < 1024 * 1024:
        return f"{max(round(size / 1024), 1)} KB"
    return f"{size / (1024 * 1024):.1f} MB".replace(".", ",")


def attachments_for(s: Session, task_ids: Iterable[int]) -> dict[int, list[TaskAttachment]]:
    ids = list(task_ids)
    found: dict[int, list[TaskAttachment]] = {}
    if ids:
        for a in s.scalars(select(TaskAttachment).where(TaskAttachment.task_id.in_(ids))
                           .order_by(TaskAttachment.id)):
            found.setdefault(a.task_id, []).append(a)
    return found


def bot_details(notes: str | None, atts: list[TaskAttachment] | None) -> list[str]:
    """Baris tambahan di bawah satu tugas pada jawaban bot: link/catatan dan nama berkas."""
    lines = [f"   {'🔗' if kind == 'link' else '📝'} {text}" for kind, text in note_lines(notes)]
    for a in atts or []:
        size = f" ({size_text(a.size)})" if a.size else ""
        lines.append(f"   📎 {a.file_name}{size}")
    return lines


def attachment_from_message(msg: Any, today: date) -> dict[str, Any] | None:
    """Foto/berkas pada pesan masuk -> data lampiran (voice note bukan lampiran)."""
    if not msg.file_id or msg.is_voice or msg.file_kind not in ("photo", "document"):
        return None
    name = msg.file_name or (f"foto-{today:%Y%m%d}.jpg" if msg.file_kind == "photo" else "berkas")
    return {"kind": msg.file_kind, "file_id": msg.file_id, "name": name[:200], "mime": msg.file_mime,
            "size": msg.file_size}


# --- berkas yang dikirim ulang setelah jawaban teks ---------------------------------


@dataclass(frozen=True)
class SendFile:
    kind: str
    file_id: str
    name: str
    caption: str


_QUEUE: ContextVar[list[SendFile]] = ContextVar("task_files_to_send", default=[])


def reset_files() -> None:
    _QUEUE.set([])


def queue_files(files: list[SendFile]) -> None:
    _QUEUE.set([*_QUEUE.get(), *files])


def take_files() -> list[SendFile]:
    files = _QUEUE.get()
    _QUEUE.set([])
    return list(files)
