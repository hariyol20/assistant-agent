"""Halaman Analitik: ketepatan to-do, kewajiban keuangan, dan corong lowongan dalam satu pandangan.

Memakai kembali data halaman lain (to-do, lowongan, tagihan); tidak ada tabel atau perhitungan baru.
"""

from dataclasses import dataclass
from datetime import datetime

from sqlalchemy.orm import Session

from app.finance.bills import bill_lines
from app.finance.fmt import today_wib
from app.jobs.report_data import PERIODS, JobData, job_data
from app.tasks.report_data import TaskData, task_data
from app.web import charts
from app.web.layout import card, columns, empty, heading, more, tile, tiles
from app.web.modules import tasks as tasks_page


@dataclass
class View:
    tasks: TaskData
    jobs: JobData
    bills: list[str]


def load(s: Session, now: datetime, days: int) -> View:
    today = today_wib(now)
    return View(task_data(s, today), job_data(s, now, days), bill_lines(s, today))


def _label(days: int) -> str:
    return f"{days} hari" if days else "Semua"


def _chips(days: int) -> str:
    links = "".join(
        f'<a href="/dashboard/analitik?hari={p}"{" aria-current=\"true\"" if p == days else ""}>{_label(p)}</a>'
        for p in PERIODS
    )
    return f'<div class="chips" role="group" aria-label="Rentang waktu">{links}</div>'


def _kpis(v: View) -> str:
    t, j = v.tasks, v.jobs
    share = t.on_time_share
    active = sum(t.priority.values())  # sudah termasuk yang terlewat dan tanpa tanggal
    good = next((n for name, n in j.funnel if name.startswith("Skor")), 0)
    bill_note = v.bills[0] if v.bills else "Tidak ada yang perlu diperhatikan"
    return tiles(
        tile("Tepat waktu", "-" if share is None else f"{share}%", f"{len(t.weeks)} minggu terakhir",
             strong=True, symbol="clock", tone="butter"),
        tile("Tugas aktif", str(active), f"{len(t.overdue)} terlewat", strong=True, symbol="check", tone="mint"),
        tile("Lowongan skor 70+", str(good), f"{len(j.board['saved'])} disimpan", strong=True,
             symbol="briefcase", tone="cobalt"),
        tile("Tagihan", str(len(v.bills)), bill_note, strong=True, symbol="wallet", tone="peach"),
    )


def _funnel(j: JobData) -> str:
    if not j.found:
        body = empty("Belum ada lowongan pada rentang ini.")
    else:
        body = "".join(charts.hbar(name, n, j.found, f"{charts.percent(n, j.found)}%") for name, n in j.funnel)
    body += more("/dashboard/lowongan", "Lihat detail lowongan", solid=True)
    label = f"{j.days} hari" if j.days else "semua waktu"
    return card(f"Corong lowongan ({label})", body, "filter", panel_tone="lavender")


def render(v: View, days: int) -> str:
    sub = "Ringkasan produktivitas to-do, kewajiban keuangan, dan progres lowongan kerja."
    weekly = tasks_page.weekly_card(v.tasks) + more("/dashboard/tugas", "Lihat detail to-do")
    return (heading("Analitik", sub, _chips(days)) + _kpis(v)
            + columns(weekly, _funnel(v.jobs), "r75")
            + '<p class="muted small">Rentang waktu hanya memengaruhi corong lowongan.</p>')
