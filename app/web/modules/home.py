"""Beranda: ringkasan hari ini dari tiga modul."""

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from html import escape

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.finance.bills import bill_lines
from app.finance.debt import Debt, debt, next_due
from app.finance.fmt import WIB, rp, rp_round, tgl, today_wib
from app.finance.report_data import TodayFigures, today_figures
from app.finance.service import current_cycle
from app.models import JobListing, Task
from app.tasks.service import pinned_tasks
from app.web.modules.debt import debt_body
from app.web.layout import (
    card_head,
    columns,
    empty,
    hero,
    icon,
    item,
    item_list,
    more,
    panel,
    sticker,
    tile,
    tiles,
)

MAX_TASKS = 10


@dataclass
class View:
    date_label: str
    finance: TodayFigures | None
    bills: list[str]
    tasks_today: list[tuple[str, str]]  # (jam, judul)
    tasks_today_total: int
    overdue: int
    jobs_new: int
    jobs_saved: int
    jobs_applied: int
    jobs_interview: int
    greeting: str = "Hari ini"
    time_label: str = ""
    debt: Debt | None = None
    debt_due: date | None = None
    pinned: list[tuple[str, str]] = field(default_factory=list)  # (judul, kapan)


def greeting_for(hour: int) -> str:
    return ("Selamat pagi" if 4 <= hour < 11 else "Selamat siang" if 11 <= hour < 15
            else "Selamat sore" if 15 <= hour < 18 else "Selamat malam")


def load(s: Session, now: datetime) -> View:
    today = today_wib(now)
    cycle = current_cycle(s)
    tasks = list(s.scalars(
        select(Task).where(Task.status == "open", Task.due_date == today)
        .order_by(Task.due_at.asc().nulls_last(), Task.priority, Task.id)
    ))
    overdue = s.scalar(
        select(func.count()).select_from(Task).where(
            Task.status == "open", Task.due_date < today, Task.due_date >= today - timedelta(days=7))
    )
    jobs = dict(s.execute(
        select(JobListing.status, func.count())
        .where(JobListing.status.in_(["saved", "applied", "interview"]))
        .group_by(JobListing.status)
    ).tuples().all())
    jobs_new = s.scalar(
        select(func.count()).select_from(JobListing).where(
            JobListing.status == "new", JobListing.match_score >= 70,
            JobListing.found_at >= now - timedelta(days=7))
    )
    return View(
        date_label=tgl(today), finance=today_figures(s, cycle, today) if cycle else None,
        bills=bill_lines(s, today),
        tasks_today=[(t.due_at.astimezone(WIB).strftime("%H.%M") if t.due_at else "", t.title)
                     for t in tasks[:MAX_TASKS]],
        tasks_today_total=len(tasks), overdue=overdue, jobs_new=jobs_new,
        jobs_saved=jobs.get("saved", 0), jobs_applied=jobs.get("applied", 0),
        jobs_interview=jobs.get("interview", 0), greeting=greeting_for(now.astimezone(WIB).hour),
        time_label=f"{now.astimezone(WIB):%H.%M} WIB",
        debt=debt(s), debt_due=next_due(s, today),
        pinned=[(t.title, tgl(t.due_date, False) if t.due_date else "tanpa tanggal") for t in pinned_tasks(s)],
    )


def _left(amount: float) -> str:
    return rp_round(amount) if amount >= 0 else f"lebih {rp_round(-amount)}"


def _money_hero(t: TodayFigures) -> str:
    left = t.day_allowance - t.day_spent
    extras = []
    if t.lain_left is not None:
        extras.append(("Sisa Lain-lain", _left(t.lain_left)))
    extras.append(("Sisa anggaran siklus", _left(t.flex_left_cycle)))
    share = 100 * t.day_spent / t.day_allowance if t.day_allowance > 0 else 100 if t.day_spent else 0
    return hero("Sisa jatah makan hari ini", _left(left),
                f"Terpakai {rp(t.day_spent)} dari jatah {rp(t.day_allowance)}",
                share=share, over=left < 0, extras=extras, flat=True)


def _sentence(v: View) -> str:
    """Satu kalimat ringkas dari angka hari ini (disusun kode, bukan LLM)."""
    parts = [f"{v.tasks_today_total} tugas terbuka hari ini" if v.tasks_today_total
             else "Tidak ada tugas terbuka hari ini"]
    if v.overdue:
        parts.append(f"{v.overdue} tugas lewat jadwal")
    if v.bills:
        parts.append(f"{len(v.bills)} tagihan menunggu perhatian")
    if v.debt and v.debt.remaining:
        parts.append(f"utang ke tabungan {rp(v.debt.remaining)}")
    return ", ".join(parts) + "."


def _todo_panel(v: View) -> str:
    stamp = " · ".join(x for x in (v.date_label, v.time_label) if x)
    head = (f'<div class="greet"><div class="stamp">{escape(stamp)}</div><h1>{escape(v.greeting)}</h1></div>'
            f"<p>{escape(_sentence(v))}</p>")
    title = f'<div class="card-head sect"><span class="ci">{icon("check")}</span><h2>To-Do hari ini</h2></div>'
    if v.tasks_today:
        rows = item_list([
            item(escape(text), lead_html=f'<span class="lead">{escape(clock or "hari ini")}</span>',
                 trail_html=f'<span class="muted">{icon("clock")}</span>')
            for clock, text in v.tasks_today
        ])
        if v.tasks_today_total > len(v.tasks_today):
            rows += f'<p class="muted small">…dan {v.tasks_today_total - len(v.tasks_today)} lagi.</p>'
    else:
        rows = empty("Tidak ada tugas terbuka hari ini.")
    if v.overdue:
        rows += f'<div class="notice">⚠️ {v.overdue} tugas lewat jadwal (7 hari terakhir).</div>'
    if v.pinned:  # sematan selalu terlihat di Beranda
        pins = item_list([item(escape(title), when, lead_html='<span class="ci warn">' + icon("pin") + "</span>")
                          for title, when in v.pinned[:MAX_TASKS]])
        rows = f'<div class="card-head sect"><span class="ci warn">{icon("pin")}</span><h2>Disematkan</h2></div>' + pins + rows
    badge = sticker(f"{v.tasks_today_total} agenda hari ini") if v.tasks_today_total else ""
    return panel(head + title + rows + more("/dashboard/tugas", "Lihat detail to-do", solid=True), "butter", badge)


def _finance_panel(v: View) -> str:
    inner = card_head("Keuangan", "wallet", aside="" if v.finance else "Belum ada siklus berjalan")
    if v.debt and v.debt.remaining:  # paling atas supaya selalu teringat
        inner += debt_body(v.debt, v.debt_due, limit=3)
    inner += _money_hero(v.finance) if v.finance else ""
    if v.bills:
        inner += item_list([item(escape(line), lead_html=f'<span class="ci warn">{icon("pin")}</span>')
                            for line in v.bills])
    elif v.finance:
        inner += empty("Tidak ada tagihan yang perlu diperhatikan.")
    else:
        inner += empty("Catat gaji lewat bot untuk memulai siklus.")
    return panel(inner + more("/dashboard/keuangan", "Lihat detail keuangan"), "mint")


def _jobs_panel(v: View) -> str:
    head = card_head("Lowongan", "briefcase", aside="7 hari terakhir")
    body = tiles(
        tile("Baru, skor 70+", str(v.jobs_new), strong=True, tone="cobalt"),
        tile("Disimpan", str(v.jobs_saved)), tile("Dilamar", str(v.jobs_applied)),
        tile("Wawancara", str(v.jobs_interview)),
    )
    return panel(head + body + more("/dashboard/lowongan", "Lihat detail lowongan"), "lavender")


def render(v: View) -> str:
    html = columns(_todo_panel(v), _finance_panel(v) + _jobs_panel(v), "r57 tall")
    return html + more("/dashboard/analitik", "Lihat analitik lengkap")
