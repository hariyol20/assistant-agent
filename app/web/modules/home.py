"""Beranda: ringkasan hari ini dari tiga modul."""

from dataclasses import dataclass
from datetime import datetime, timedelta
from html import escape

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.finance.bills import bill_lines
from app.finance.fmt import WIB, rp, rp_round, tgl, today_wib
from app.finance.report_data import TodayFigures, today_figures
from app.finance.service import current_cycle
from app.models import JobListing, Task
from app.web.layout import card, columns, empty, heading, hero, item, item_list, more, tile, tiles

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
    )


def _left(amount: float) -> str:
    return rp_round(amount) if amount >= 0 else f"lebih {rp_round(-amount)}"


def _money_hero(t: TodayFigures) -> str:
    left = t.flex_allowance - t.flex_spent_today
    extras = []
    if t.makan_allowance is not None:
        extras.append(("Sisa makan hari ini", _left(t.makan_allowance - t.makan_spent_today)))
    extras.append(("Sisa anggaran siklus", _left(t.flex_left_cycle)))
    share = 100 * t.flex_spent_today / t.flex_allowance if t.flex_allowance > 0 else 100 if t.flex_spent_today else 0
    return hero("Sisa jatah hari ini", _left(left),
                f"Terpakai {rp(t.flex_spent_today)} dari jatah {rp_round(t.flex_allowance)}",
                share=share, over=left < 0, extras=extras)


def render(v: View) -> str:
    html = heading(v.greeting, v.date_label)
    html += _money_hero(v.finance) if v.finance else ""

    money = "" if v.finance else empty("Belum ada siklus berjalan.")
    if v.bills:
        money += item_list([item(escape(line)) for line in v.bills])
    elif v.finance:
        money += empty("Tidak ada tagihan yang perlu diperhatikan.")
    finance_card = card("Keuangan", money + more("/dashboard/keuangan", "Lihat detail keuangan"), "wallet")

    if v.tasks_today:
        todo = item_list([
            item(escape(title), lead_html=f'<span class="lead">{escape(clock or "hari ini")}</span>')
            for clock, title in v.tasks_today
        ])
        if v.tasks_today_total > len(v.tasks_today):
            todo += f'<p class="muted small">…dan {v.tasks_today_total - len(v.tasks_today)} lagi.</p>'
    else:
        todo = empty("Tidak ada tugas terbuka hari ini.")
    if v.overdue:
        todo += f'<div class="notice">⚠️ {v.overdue} tugas lewat jadwal (7 hari terakhir).</div>'
    todo_card = card("To-Do hari ini", todo + more("/dashboard/tugas", "Lihat detail to-do"), "check")

    jobs = tiles(
        tile("Baru, skor 70+", str(v.jobs_new), "7 hari terakhir", strong=True),
        tile("Disimpan", str(v.jobs_saved)), tile("Dilamar", str(v.jobs_applied)),
        tile("Wawancara", str(v.jobs_interview)),
    )
    jobs_card = card("Lowongan", jobs + more("/dashboard/lowongan", "Lihat detail lowongan"), "briefcase")
    return html + columns(todo_card, finance_card + jobs_card)
