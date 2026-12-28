"""Operasi to-do & jadwal di database (tool agent add_task / list_tasks / update_task).

Pola sama dengan app/finance/service.py: semua tanggal/jam dihitung kode, tiap
perubahan dicatat di action_log (entity 'task', grup = source_msg_id) sehingga
"undo" membatalkan satu pesan utuh, dan tanggal/jam selalu ditampilkan ulang.
Hapus = status 'cancelled' (soft delete). Tugas berulang = satu baris per kejadian
(series_id = id kejadian pertama), dibuat sampai horizon tertentu.
"""

import re
from datetime import UTC, date, datetime, time, timedelta
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.finance.fmt import WIB, rp, tgl
from app.finance.parsing import normalize, yes_no
from app.finance.service import UNDO_HINT, Ctx, PendingOutcome, _jsonable, log_action, set_pending
from app.models import ActionLog, Category, Task, TaskAttachment, Transaction
from app.tasks.attachments import (
    MAX_SEND,
    MAX_SEND_EXPLICIT,
    SendFile,
    attachments_for,
    bot_details,
    urls_in,
    queue_files,
    size_text,
)
from app.tasks.parsing import (
    MAX_NOTES,
    TaskDraft,
    default_date_for_time,
    match_attachment_query,
    match_task_note,
    match_task_relink,
)
from app.when import When, next_occurrence, parse_when, rule_label

# Berapa kejadian tugas berulang yang dibuat di depan. Perpanjangan otomatis: Sprint 4 (tick).
SERIES_COUNT = {"daily": 14, "weekly": 8, "monthly": 6}
CARRY_DAYS = 7  # T-07: tugas belum selesai sampai 7 hari ke belakang ditawarkan pindah
MAX_LIST = 30
_DAY_LABEL = ["Senin", "Selasa", "Rabu", "Kamis", "Jumat", "Sabtu", "Minggu"]


# --- format -----------------------------------------------------------------------


def due_time(t: Task) -> time | None:
    return t.due_at.astimezone(WIB).time() if t.due_at else None


def hhmm(tm: time | None) -> str:
    return tm.strftime("%H.%M") if tm else ""


def when_text(d: date | None, tm: time | None) -> str:
    if d is None:
        return f"tanpa tanggal {hhmm(tm)}".strip()
    return f"{tgl(d)} {hhmm(tm)}".strip()


def to_due_at(d: date | None, tm: time | None) -> datetime | None:
    if d is None or tm is None:
        return None
    return datetime.combine(d, tm, tzinfo=WIB).astimezone(UTC)


def task_snapshot(t: Task) -> dict[str, Any]:
    cols = ["title", "notes", "due_at", "due_date", "priority", "status", "recurrence", "completed_at", "series_id",
            "pinned_at"]
    return {c: _jsonable(getattr(t, c)) for c in cols}


def _line(t: Task, show_date: bool = False, today: date | None = None, pin: bool = True) -> str:
    box = "✅" if t.status == "done" else "⬜"
    parts = [box]
    if show_date:
        parts.append(f"{tgl(t.due_date)} ·" if t.due_date else "tanpa tanggal ·")
    tm = due_time(t)
    if tm:
        parts.append(hhmm(tm))
    parts.append(t.title)
    line = " ".join(parts)
    if t.priority == 1:
        line += " ❗"
    if pin and t.pinned_at and t.status == "open":
        line += " 📌"
    if t.recurrence:
        line += " 🔁"
    if today and t.status == "open" and t.due_date and t.due_date < today:
        line += " ⚠️ lewat"
    return line


def _sort_key(t: Task) -> tuple[Any, ...]:
    tm = due_time(t)
    return (t.due_date or date.max, tm is None, tm or time(0), t.priority, t.id)


def block(t: Task, atts: list[TaskAttachment] | None, show_date: bool = False, today: date | None = None,
          pin: bool = True) -> str:
    """Satu tugas + link/catatan + nama berkas di bawahnya (jawaban bot, ringkasan pagi)."""
    return "\n".join([_line(t, show_date, today, pin), *bot_details(t.notes, atts)])


def pinned_tasks(s: Session) -> list[Task]:
    """Tugas disematkan yang belum selesai: yang bertanggal dulu (terdekat), lalu yang tanpa tanggal."""
    return sorted(s.scalars(select(Task).where(Task.status == "open", Task.pinned_at.is_not(None))), key=_sort_key)


def pinned_lines(s: Session, today: date) -> list[str]:
    """Bagian "Disematkan" untuk ringkasan pagi, tinjauan malam, dan daftar (kosong bila tidak ada)."""
    tasks = pinned_tasks(s)
    if not tasks:
        return []
    atts = attachments_for(s, [t.id for t in tasks])
    return [f"📌 Disematkan ({len(tasks)}):", *[block(t, atts.get(t.id), True, today, pin=False) for t in tasks]]


def queue_task_files(tasks: list[Task], atts: dict[int, list[TaskAttachment]], limit: int = MAX_SEND) -> list[str]:
    """Antrikan berkas tugas-tugas ini untuk dikirim ulang setelah jawaban teks. Mengembalikan baris
    keterangan bila ada yang tidak ikut terkirim."""
    files = [(t, a) for t in tasks for a in atts.get(t.id, [])]
    queue_files([SendFile(a.kind, a.file_id, a.file_name, f"📎 {t.title}") for t, a in files[:limit]])
    if len(files) > limit:
        return [f'📎 …dan {len(files) - limit} lampiran lagi (ketik "lampiran <judul tugas>").']
    return []


# --- tambah -----------------------------------------------------------------------


def add_tasks(ctx: Ctx, drafts: list[TaskDraft]) -> str:
    s = ctx.session
    lines_by_date: dict[date | None, list[str]] = {}
    for d in drafts:
        dates = [d.due_date]
        if d.recurrence and d.due_date:
            kind = d.recurrence.split(":")[0]
            for _ in range(SERIES_COUNT[kind] - 1):
                dates.append(next_occurrence(d.recurrence, dates[-1]))
        series_id = None
        for i, day in enumerate(dates):
            t = Task(
                title=d.title, notes=d.notes, due_date=day, due_at=to_due_at(day, d.due_time),
                priority=d.priority, status="open", recurrence=d.recurrence, source_msg_id=ctx.msg_id,
            )
            s.add(t)
            s.flush()
            if d.recurrence:
                if i == 0:
                    series_id = t.id
                t.series_id = series_id
                s.flush()
            log_action(ctx, "task", t.id, "create", None, task_snapshot(t))
        line = "• " + " ".join(x for x in (hhmm(d.due_time), d.title) if x)
        if d.priority == 1:
            line += " ❗"
        if d.recurrence:
            line += f" (🔁 {rule_label(d.recurrence)}, dibuat s.d. {tgl(dates[-1], False)})"
        if d.notes:
            line += "\n" + "\n".join(bot_details(d.notes, None))
        lines_by_date.setdefault(d.due_date, []).append(line)

    out: list[str] = []
    for day, lines in lines_by_date.items():
        if day is None:
            out.append("✅ Dicatat (tanpa tanggal):")
        else:
            out.append(f"✅ Dicatat untuk {tgl(day)}:")
        out += lines
    out.append(UNDO_HINT)
    return "\n".join(out)


# --- daftar -----------------------------------------------------------------------


def _live() -> Any:
    return Task.status != "cancelled"


def _tasks_between(s: Session, start: date, end: date, open_only: bool = False) -> list[Task]:
    q = select(Task).where(_live(), Task.due_date >= start, Task.due_date <= end)
    if open_only:
        q = q.where(Task.status == "open")
    return sorted(s.scalars(q), key=_sort_key)


def _spending(s: Session, start: date, end: date) -> tuple[int, int]:
    """(total, jumlah catatan) pengeluaran variabel (sama dengan footer keuangan)."""
    total, n = s.execute(
        select(func.coalesce(func.sum(Transaction.amount), 0), func.count())
        .join(Category, Transaction.category_id == Category.id)
        .where(Transaction.type == "expense", Transaction.deleted_at.is_(None), Category.kind == "variable",
               Transaction.tx_date >= start, Transaction.tx_date <= end)
    ).one()
    return int(total), int(n)


def _spend_line(s: Session, start: date, end: date, label: str) -> str | None:
    total, n = _spending(s, start, end)
    return f"💸 Pengeluaran {label}: {rp(total)} ({n} catatan)" if n else None


def _count_label(tasks: list[Task]) -> str:
    open_n = sum(1 for t in tasks if t.status == "open")
    done_n = len(tasks) - open_n
    if not tasks:
        return "belum ada tugas"
    if done_n == 0:
        return f"{len(tasks)} tugas"
    return f"{len(tasks)} tugas ({done_n} selesai, {open_n} belum)"


def list_tasks(ctx: Ctx, rng: str, day: date | None = None, open_only: bool = False) -> str:
    s, today = ctx.session, ctx.today
    if rng == "open":
        return _list_open(ctx)
    if rng in ("this_week", "next_week"):
        monday = today - timedelta(days=today.weekday()) + timedelta(days=7 if rng == "next_week" else 0)
        return _list_week(ctx, monday, "Minggu ini" if rng == "this_week" else "Minggu depan", open_only)
    if rng == "tomorrow":
        day = today + timedelta(days=1)
    elif rng != "date" or day is None:
        day = today
    tasks = _tasks_between(s, day, day, open_only)
    if day == today:
        label = f"Hari ini ({tgl(day)})"
    elif day == today + timedelta(days=1):
        label = f"Besok ({tgl(day)})"
    elif day == today - timedelta(days=1):
        label = f"Kemarin ({tgl(day)})"
    else:
        label = tgl(day)
    lines = [f"📋 {label}: {_count_label(tasks)}" + (" 🎉" if not tasks and day >= today else "")]
    atts = attachments_for(s, [t.id for t in tasks])
    lines += [block(t, atts.get(t.id)) for t in tasks]
    lines += queue_task_files(tasks, atts)
    if day == today:
        lines += _carry_offer(ctx)
        undated = s.scalar(select(func.count()).select_from(Task).where(Task.status == "open", Task.due_date.is_(None)))
        if undated:
            lines.append(f'🗂️ {undated} tugas tanpa tanggal (ketik "tugas yang belum selesai").')
    if day <= today:
        spend = _spend_line(s, day, day, "hari ini" if day == today else tgl(day, False))
        if spend:
            lines.append(spend)
    return "\n".join(lines)


def _list_week(ctx: Ctx, monday: date, label: str, open_only: bool) -> str:
    s, today = ctx.session, ctx.today
    sunday = monday + timedelta(days=6)
    tasks = _tasks_between(s, monday, sunday, open_only)
    lines = [f"🗓️ {label} ({tgl(monday, False)} – {tgl(sunday, False)}): {_count_label(tasks)}"]
    current: date | None = None
    atts = attachments_for(s, [t.id for t in tasks])
    for t in tasks:
        if t.due_date != current:
            current = t.due_date
            mark = " (hari ini)" if current == today else ""
            lines.append(f"\n{_DAY_LABEL[current.weekday()]}, {tgl(current, False)}{mark}")
        lines.append(block(t, atts.get(t.id), today=today))
    lines += queue_task_files(tasks, atts)
    if monday <= today:
        spend = _spend_line(s, monday, min(sunday, today), "minggu ini")
        if spend:
            lines.append("\n" + spend)
    return "\n".join(lines)


def _list_open(ctx: Ctx) -> str:
    s, today = ctx.session, ctx.today
    tasks = sorted(s.scalars(select(Task).where(Task.status == "open")), key=_sort_key)
    if not tasks:
        return "Semua tugas sudah beres. Nggak ada yang nunggak 🎉"
    lines = [f"📋 Belum selesai: {len(tasks)} tugas"]
    shown = tasks[:MAX_LIST]
    atts = attachments_for(s, [t.id for t in shown])
    lines += [block(t, atts.get(t.id), show_date=True, today=today) for t in shown]
    lines += queue_task_files(shown, atts)
    if len(tasks) > MAX_LIST:
        lines.append(f"…dan {len(tasks) - MAX_LIST} lagi.")
    return "\n".join(lines)


def _carry_offer(ctx: Ctx) -> list[str]:
    """T-07: tugas sebelum hari ini yang belum selesai -> tawarkan pindah ke hari ini."""
    s, today = ctx.session, ctx.today
    old = _tasks_between(s, today - timedelta(days=CARRY_DAYS), today - timedelta(days=1), open_only=True)
    if not old:
        return []
    set_pending(ctx, "task_carry", {"task_ids": [t.id for t in old]})
    yesterday = today - timedelta(days=1)
    head = "kemarin" if all(t.due_date == yesterday for t in old) else "hari sebelumnya"
    lines = [f"\n⚠️ Belum selesai dari {head}:"]
    lines += [f"• {t.title} ({when_text(t.due_date, due_time(t))})" for t in old]
    lines.append("Pindahin ke hari ini? (ya/nggak)")
    return lines


def carry_over(ctx: Ctx, task_ids: list[int]) -> str:
    s, today = ctx.session, ctx.today
    moved = []
    for tid in task_ids:
        t = s.get(Task, tid)
        if t is None or t.status != "open" or (t.due_date and t.due_date >= today):
            continue
        before = task_snapshot(t)
        t.due_date = today
        t.due_at = to_due_at(today, due_time(t))
        s.flush()
        log_action(ctx, "task", t.id, "update", before, task_snapshot(t))
        moved.append(t)
    if not moved:
        return "Nggak ada yang perlu dipindah."
    lines = [f"👍 Dipindah ke hari ini ({tgl(today)}):"] + ["• " + " ".join(
        x for x in (hhmm(due_time(t)), t.title) if x) for t in moved]
    lines.append(UNDO_HINT)
    return "\n".join(lines)


# --- cari & ubah ------------------------------------------------------------------

_STOP = {
    "yang", "yg", "tugas", "jadwal", "agenda", "acara", "kegiatan", "todo", "udah", "sudah", "dah", "tadi",
    "hari", "ini", "itu", "nya", "semua", "semuanya", "seterusnya", "tiap", "setiap", "aku", "saya", "ku",
    "ya", "dong", "deh", "aja", "jam", "the", "di", "ke", "sama", "dengan", "punya",
}


_UNDATED_RE = re.compile(r"(?<!\w)tanpa\s+(?:tanggal|tgl)(?!\w)", re.IGNORECASE)


def _target_words(target: str, today: date) -> tuple[list[str], set[date]]:
    """Kata kunci judul + tanggal (bila target menyebut tanggal: "meeting besok"). Judul yang hanya
    angka ("2") tetap dipakai sebagai kata kunci. "24 Desember" yang sudah lewat bisa berarti tugas lewat
    (bukan cuma tahun depan), jadi kedua tanggalnya dicari."""
    w = parse_when(target, today, prefer_past=False)
    text = target
    for st, en in sorted(w.spans, reverse=True):
        text = text[:st] + " " + text[en:]
    words = [x for x in re.findall(r"\w+", normalize(text)) if (len(x) >= 2 or x.isdigit()) and x not in _STOP]
    past = parse_when(target, today, prefer_past=True).date
    return words, {d for d in (w.date, past) if d is not None}


def find_task_candidates(s: Session, target: str, today: date, statuses: tuple[str, ...]) -> list[Task]:
    # "2 (tanpa tanggal)": penanda yang dipakai daftar bot untuk tugas tanpa tanggal.
    undated = bool(_UNDATED_RE.search(target))
    words, on_dates = _target_words(_UNDATED_RE.sub(" ", target), today)
    base = select(Task).where(
        Task.status.in_(statuses),
        or_(Task.due_date.is_(None), Task.due_date >= today - timedelta(days=60)),
    )
    if on_dates:
        base = base.where(Task.due_date.in_(on_dates))
    elif undated:
        base = base.where(Task.due_date.is_(None))
    if not words:
        if not on_dates and not undated:
            return []
        return sorted(s.scalars(base), key=_sort_key)
    hits = list(s.scalars(base.where(*[Task.title.icontains(w, autoescape=True) for w in words])))
    if not hits:
        hits = list(s.scalars(base.where(or_(*[Task.title.icontains(w, autoescape=True) for w in words]))))
    if len(hits) > 1:  # judul yang persis sama dengan yang disebut menang ("2" vs "Meeting 2")
        exact = [t for t in hits if normalize(t.title) == " ".join(words)]
        hits = exact or hits
    return sorted(hits, key=_sort_key)


def _pick(cands: list[Task], today: date) -> Task | list[Task] | None:
    """Satu tugas bila jelas; daftar bila perlu ditanyakan; None bila tidak ada."""
    if not cands:
        return None
    # Tugas berulang: ambil kejadian terdekat saja per seri.
    seen: dict[Any, Task] = {}
    for t in sorted(cands, key=lambda x: (x.due_date is None, abs(((x.due_date or today) - today).days),
                                          (x.due_date or today) < today)):
        key = ("s", t.series_id) if t.series_id else ("t", t.id)
        seen.setdefault(key, t)
    uniq = sorted(seen.values(), key=_sort_key)
    if len(uniq) == 1:
        return uniq[0]
    todays = [t for t in uniq if t.due_date == today]
    if len(todays) == 1:
        return todays[0]
    return uniq[:5]


def update_task(
    ctx: Ctx, target: str, action: str, when: When | None = None, all_series: bool = False,
    task_id: int | None = None, notes: str | None = None, attachment: dict[str, Any] | None = None,
) -> str:
    s, today = ctx.session, ctx.today
    if action not in ("done", "reschedule", "delete", "reopen", "note", "attach", "pin", "unpin", "relink"):
        return 'Mau diapain tugasnya? Mis. "meeting udah selesai", "pindahin meeting ke besok", "hapus tugas meeting".'
    if task_id is not None:
        found: Task | list[Task] | None = s.get(Task, task_id)
    else:
        statuses = ("done",) if action == "reopen" else ("open",)  # pin/unpin: hanya yang belum selesai
        found = _pick(find_task_candidates(s, target, today, statuses), today)
        if found is None and action in ("delete", "note", "attach", "relink"):  # tugas yang sudah selesai juga boleh
            found = _pick(find_task_candidates(s, target, today, ("done",)), today)
    if found is None:
        return f'Hmm, nggak nemu tugas "{target.strip()}". Coba sebut judulnya, atau cek "tugas yang belum selesai".'
    if isinstance(found, list):
        set_pending(ctx, "task_pick", {
            "ids": [t.id for t in found], "action": action, "all_series": all_series, "notes": notes,
            "attachment": attachment,
            "date": when.date.isoformat() if when and when.date else None,
            "time": when.time.strftime("%H:%M") if when and when.time else None,
        })
        verb = {"done": "ditandai selesai", "reschedule": "dipindah", "delete": "dihapus", "reopen": "dibuka lagi",
                "note": "ditambahi catatan", "attach": "diberi lampiran", "pin": "disematkan",
                "unpin": "dilepas sematannya", "relink": "diganti linknya"}
        lines = [f"Ada {len(found)} tugas yang cocok. Yang mana mau {verb[action]}?"]
        lines += [f"{i}. {t.title} ({when_text(t.due_date, due_time(t))})" for i, t in enumerate(found, 1)]
        lines.append('Balas nomornya ya (boleh lebih dari satu, mis. "1 dan 3", atau "semua").')
        return "\n".join(lines)
    t = found
    label = f"{t.title} ({when_text(t.due_date, due_time(t))})"
    if action == "attach":
        if not attachment:
            return 'Lampirannya mana? Kirim foto/berkasnya dengan keterangan "untuk tugas <judul>".'
        if s.scalar(select(TaskAttachment.id).where(TaskAttachment.task_id == t.id,
                                                    TaskAttachment.file_id == attachment["file_id"])):
            return f"Berkas itu sudah terlampir di {label}."
        row = TaskAttachment(
            task_id=t.id, kind=attachment["kind"], file_id=attachment["file_id"], file_name=attachment["name"],
            mime=attachment.get("mime"), size=attachment.get("size"), source_msg_id=ctx.msg_id,
        )
        s.add(row)
        s.flush()
        log_action(ctx, "task_attachment", row.id, "create", None, {"task_id": t.id, "file_name": row.file_name})
        return f"📎 Lampiran ditambahkan ke: {label}\n   📎 {row.file_name}\n{UNDO_HINT}"
    if action == "relink":
        if not notes:
            return 'Link barunya mana? Mis. "ganti link ujian dengan link berikut https://...".'
        before = task_snapshot(t)
        kept = [line for line in (t.notes or "").splitlines() if line.strip() and not urls_in(line)]
        t.notes = "\n".join([*kept, notes])[:MAX_NOTES]
        s.flush()
        log_action(ctx, "task", t.id, "update", before, task_snapshot(t))
        return f"🔗 Link diganti di: {label}\n   🔗 {notes}\n{UNDO_HINT}"
    if action == "note":
        if not notes:
            return 'Catatannya apa? Mis. "untuk tugas meeting tambahkan catatan: bawa laptop".'
        if notes in (t.notes or ""):
            return f"Catatan itu sudah ada di {label}."
        before = task_snapshot(t)
        t.notes = (f"{t.notes}\n{notes}" if t.notes else notes)[:MAX_NOTES]
        s.flush()
        log_action(ctx, "task", t.id, "update", before, task_snapshot(t))
        shown = "\n".join(bot_details(notes, None))  # 🔗 untuk link, 📝 untuk catatan: sama dengan daftar tugas
        return f"📝 Catatan ditambahkan ke: {label}\n{shown}\n{UNDO_HINT}"
    if action in ("pin", "unpin"):
        pin = action == "pin"
        if pin == (t.pinned_at is not None):
            return f"{label} memang sudah {'disematkan' if pin else 'tidak disematkan'}."
        before = task_snapshot(t)
        t.pinned_at = ctx.now if pin else None
        s.flush()
        log_action(ctx, "task", t.id, "update", before, task_snapshot(t))
        if pin:
            return (f"📌 Disematkan: {label}\nAkan muncul di ringkasan pagi dan tinjauan malam sampai selesai. "
                    f'Lepas: "lepas pin {t.title.lower()}".\n{UNDO_HINT}')
        return f"📌 Sematan dilepas: {label}\n{UNDO_HINT}"
    if action == "done":
        if t.status == "done":
            return f"{label} memang sudah selesai."
        before = task_snapshot(t)
        t.status, t.completed_at = "done", ctx.now
        s.flush()
        log_action(ctx, "task", t.id, "update", before, task_snapshot(t))
        extra = ""
        if t.due_date == today:  # sisa hari ini hanya relevan untuk tugas hari ini
            left = s.scalar(select(func.count()).select_from(Task).where(Task.status == "open", Task.due_date == today))
            extra = f"\nSisa hari ini: {left} tugas." if left else "\nTugas hari ini beres semua 🎉"
        return f"✅ Selesai: {label}. Mantap!{extra}\n{UNDO_HINT}"
    if action == "reopen":
        before = task_snapshot(t)
        t.status, t.completed_at = "open", None
        s.flush()
        log_action(ctx, "task", t.id, "update", before, task_snapshot(t))
        return f"↩️ Dibuka lagi: {label}.\n{UNDO_HINT}"
    if action == "delete":
        targets = [t]
        if all_series and t.series_id:
            targets = list(s.scalars(select(Task).where(
                Task.series_id == t.series_id, Task.status == "open",
                or_(Task.due_date.is_(None), Task.due_date >= (t.due_date or today)),
            ).order_by(Task.due_date)))
        for x in targets:
            before = task_snapshot(x)
            x.status = "cancelled"
            s.flush()
            log_action(ctx, "task", x.id, "update", before, task_snapshot(x))
        if len(targets) > 1:
            return f"🗑️ Dihapus: {t.title} ({rule_label(t.recurrence or '')}, {len(targets)} kejadian).\n{UNDO_HINT}"
        return f"🗑️ Dihapus: {label}.\n{UNDO_HINT}"
    # reschedule
    if when is None or (when.date is None and when.time is None):
        return f'Mau dipindah ke kapan? Mis. "pindahin {t.title.lower()} ke besok jam 3".'
    old_tm = due_time(t)
    new_tm = when.time or old_tm
    if when.date is not None:
        new_date = when.date
    elif t.due_date is not None:
        new_date = t.due_date
    else:
        new_date = default_date_for_time(new_tm, ctx.now.astimezone(WIB)) if new_tm else today
    if new_date == t.due_date and new_tm == old_tm:
        return f"{label} memang sudah di jadwal itu."
    before = task_snapshot(t)
    t.due_date, t.due_at = new_date, to_due_at(new_date, new_tm)
    if t.status == "done":
        t.status, t.completed_at = "open", None
    s.flush()
    log_action(ctx, "task", t.id, "update", before, task_snapshot(t))
    return (f"📅 Dipindah: {t.title}\n• {when_text(before_date(before), old_tm)} → {when_text(new_date, new_tm)}"
            f"\n{UNDO_HINT}")


def before_date(snapshot: dict[str, Any]) -> date | None:
    v = snapshot.get("due_date")
    return date.fromisoformat(v) if v else None


def attach_to_task(
    session_factory: Any, msg_id: str, attachment: dict[str, Any], target: str, now: datetime,
) -> tuple[str, str]:
    """Foto/berkas dengan keterangan "untuk tugas X": tempel ke tugas itu (tanya bila ada beberapa)."""
    with session_factory() as s:
        reply = update_task(Ctx(s, now, msg_id), target, "attach", attachment=attachment)
        s.commit()
    return "task_attach", reply


def offer_attach(
    session_factory: Any, msg_id: str, attachment: dict[str, Any], now: datetime, lead: str = "",
) -> tuple[str, str]:
    """Berkas tanpa keterangan tugas dan bukan CV/struk: tanya mau dilampirkan ke tugas mana."""
    with session_factory() as s:
        set_pending(Ctx(s, now, msg_id), "task_attach", {"att": attachment})
        s.commit()
    return "task_attach_offer", (
        f'{lead}📎 {attachment["name"]} mau dilampirkan ke tugas yang mana? Sebut judulnya, '
        'atau balas "batal". (Lain kali bisa langsung beri keterangan "untuk tugas <judul>" pada berkasnya.)')


def attachment_route(ctx: Ctx, text: str) -> tuple[str, str] | None:
    """"lampiran <judul tugas>": tampilkan link/catatan + kirim ulang semua berkas tugas itu."""
    target = match_attachment_query(text)
    if target is None:
        return None
    s = ctx.session
    found = find_task_candidates(s, target, ctx.today, ("open",)) or find_task_candidates(
        s, target, ctx.today, ("done",))
    if not found:
        return "task_attachments", f'Hmm, nggak nemu tugas "{target}". Coba sebut judulnya, atau cek "tugas yang belum selesai".'
    found = sorted(found, key=_sort_key)[:5]
    atts = attachments_for(s, [t.id for t in found])
    lines: list[str] = []
    for t in found:
        details = bot_details(t.notes, atts.get(t.id))
        lines.append(f"📎 {t.title} ({when_text(t.due_date, due_time(t))})")
        lines += details or ["   (belum ada link atau lampiran)"]
    lines += queue_task_files(found, atts, MAX_SEND_EXPLICIT)
    return "task_attachments", "\n".join(lines)


def note_route(ctx: Ctx, text: str) -> tuple[str, str] | None:
    """"Untuk tugas X tambahkan link/catatan ...": tempel ke tugas yang sudah ada (tanpa LLM, jadi tidak
    pernah menjadi tugas baru yang kembar)."""
    r = match_task_relink(text)
    if r is not None:
        return "update_task", update_task(ctx, r.target, "relink", notes=r.notes)
    m = match_task_note(text)
    if m is None:
        return None
    return "update_task", update_task(ctx, m.target, "note", notes=m.notes)


# --- undo & pertanyaan tertunda ---------------------------------------------------


def revert_task(s: Session, a: ActionLog) -> str | None:
    t = s.get(Task, a.entity_id)
    if t is None:
        return None
    if a.action == "create":
        t.status = "cancelled"
        return f"• Tugas dibatalkan: {t.title}"
    for col, value in (a.before_json or {}).items():
        if col == "due_date" and value:
            value = date.fromisoformat(value)
        elif col in ("due_at", "completed_at", "pinned_at") and value:
            value = datetime.fromisoformat(value)
        setattr(t, col, value)
    status = {"open": "belum selesai", "done": "selesai", "cancelled": "dihapus"}.get(t.status, t.status)
    return f"• {t.title} dikembalikan ({when_text(t.due_date, due_time(t))}, {status})"


_PICK_RE = re.compile(r"\s*(?:no\.?\s*|nomor\s*|yang\s+)?(?P<n>\d(?:\s*(?:,|dan|&|sama|\+|-)?\s*\d)*)\s*", re.I)
_PICK_ALL_RE = re.compile(r"\s*(?:semua(?:nya)?|dua-?duanya|kedua(?:nya)?|keduanya)\s*", re.I)


def parse_picks(text: str, count: int) -> list[int]:
    """Jawaban atas daftar bernomor: "2", "2 dan 3", "1,3", "semua" -> nomor (1..count) berurutan tanpa
    duplikat. Kosong bila bukan jawaban yang sah (angka di luar daftar membatalkan seluruh jawaban)."""
    if _PICK_ALL_RE.fullmatch(text):
        return list(range(1, count + 1))
    m = _PICK_RE.fullmatch(text)
    if not m:
        return []
    picks = list(dict.fromkeys(int(d) for d in re.findall(r"\d", m.group("n"))))
    return picks if all(1 <= n <= count for n in picks) else []


def resolve_task_pending(ctx: Ctx, kind: str, payload: dict[str, Any], text: str) -> PendingOutcome:
    answer = yes_no(text)
    if kind == "task_carry":
        if answer == "yes":
            return PendingOutcome(True, "carry_over", carry_over(ctx, payload["task_ids"]))
        if answer == "no":
            return PendingOutcome(True, "cancel", "Oke, dibiarkan di tanggal lamanya.")
        return PendingOutcome(False, dropped=True)
    if kind == "task_attach":
        att = payload["att"]
        if answer == "no":
            return PendingOutcome(True, "cancel", "Oke, berkasnya nggak jadi dilampirkan.")
        target = re.sub(r"(?i)^\s*(?:ke|untuk|buat|di|pada)?\s*(?:tugas|jadwal|agenda|to-?do|kegiatan|acara)?\s+", "",
                        text.strip()).strip() or text.strip()
        if answer == "yes" or not re.search(r"\w", target):
            set_pending(ctx, "task_attach", payload)
            return PendingOutcome(True, "task_attach_offer", "Judul tugasnya apa? Sebut aja, atau balas \"batal\".")
        reply = update_task(ctx, target, "attach", attachment=att)
        if reply.startswith("Hmm, nggak nemu"):
            # Bukan judul tugas (mungkin pesan lain): jangan membajak pesan berikutnya, proses seperti biasa.
            return PendingOutcome(False, dropped=True)
        return PendingOutcome(True, "task_attach", reply)
    if kind == "task_pick":
        ids = payload["ids"]
        picks = parse_picks(text, len(ids))
        if picks:
            when = When(
                date=date.fromisoformat(payload["date"]) if payload.get("date") else None,
                time=time.fromisoformat(payload["time"]) if payload.get("time") else None,
            )
            replies = [
                update_task(ctx, "", payload["action"], when, payload.get("all_series", False),
                            task_id=ids[n - 1], notes=payload.get("notes"), attachment=payload.get("attachment"))
                for n in picks
            ]
            # Satu petunjuk undo di akhir cukup: undo membatalkan semua yang berubah di pesan ini.
            body = [r.removesuffix("\n" + UNDO_HINT) for r in replies[:-1]] + [replies[-1]]
            return PendingOutcome(True, "update_task", "\n".join(body))
        if answer == "no":
            return PendingOutcome(True, "cancel", "Oke, nggak jadi.")
        return PendingOutcome(False, dropped=True)
    return PendingOutcome(False)
