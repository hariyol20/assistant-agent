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
from app.web.layout import card, tile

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
        jobs_interview=jobs.get("interview", 0),
    )


def render(v: View) -> str:
    html = f"<h1>Hari ini</h1><div class=\"muted\">{escape(v.date_label)}</div>"

    money = ""
    if v.finance:
        t = v.finance
        left = t.flex_allowance - t.flex_spent_today
        money = '<div class="tiles">' + tile(
            "Sisa jatah hari ini", rp_round(left) if left >= 0 else f"lebih {rp_round(-left)}",
            f"terpakai {rp(t.flex_spent_today)}", hero=True)
        if t.makan_allowance is not None:
            m = t.makan_allowance - t.makan_spent_today
            money += tile("Makan", rp_round(m) if m >= 0 else f"lebih {rp_round(-m)}",
                          f"jatah {rp_round(t.makan_allowance)}")
        money += "</div>"
    else:
        money = '<p class="muted">Belum ada siklus berjalan.</p>'
    if v.bills:
        money += "<ul>" + "".join(f"<li>{escape(line)}</li>" for line in v.bills) + "</ul>"
    html += card("Keuangan", money + '<a href="/dashboard/keuangan">Lihat detail keuangan</a>')

    if v.tasks_today:
        items = "".join(f"<li>{escape(f'{clock} {title}'.strip())}</li>" for clock, title in v.tasks_today)
        todo = f"<ul>{items}</ul>"
        if v.tasks_today_total > len(v.tasks_today):
            todo += f'<p class="muted small">…dan {v.tasks_today_total - len(v.tasks_today)} lagi.</p>'
    else:
        todo = '<p class="muted">Tidak ada tugas terbuka hari ini.</p>'
    if v.overdue:
        todo += f"<p>⚠️ {v.overdue} tugas lewat jadwal (7 hari terakhir).</p>"
    html += card("To-Do", todo + '<a href="/dashboard/tugas">Lihat detail to-do</a>')

    jobs = ('<div class="tiles">' + tile("Baru, skor 70+", str(v.jobs_new), "7 hari terakhir")
            + tile("Disimpan", str(v.jobs_saved)) + tile("Dilamar", str(v.jobs_applied))
            + tile("Wawancara", str(v.jobs_interview)) + "</div>")
    return html + card("Lowongan", jobs + '<a href="/dashboard/lowongan">Lihat detail lowongan</a>')
