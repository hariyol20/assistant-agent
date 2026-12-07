"""Halaman To-Do & Jadwal: terlewat, agenda 7 hari, beban per hari, ketepatan per minggu, tugas berulang."""

from datetime import date, datetime, timedelta
from html import escape

from sqlalchemy.orm import Session

from app.finance.fmt import tgl, today_wib
from app.tasks.report_data import WEEKS, TaskData, TaskRow, task_data
from app.web import charts
from app.web.layout import card, details, table, tile

SERIES = [("Tepat waktu", "st-good"), ("Telat", "st-late"), ("Belum selesai (lewat)", "st-missed"),
          ("Belum jatuh tempo", "st-next")]
EXPORT_FORM = (
    '<form class="row" method="get" action="/dashboard/export.csv">'
    '<input type="hidden" name="modul" value="tasks"><button>Unduh CSV tugas</button></form>'
)


def load(s: Session, now: datetime) -> TaskData:
    return task_data(s, today_wib(now))


def _items(rows: list[TaskRow], show_date: bool = False) -> str:
    out = []
    for r in rows:
        lead = tgl(r.day, False) if show_date and r.day else r.clock
        title = (f"{r.clock} " if show_date and r.clock else "") + r.title
        marks = (" ❗" if r.high else "") + (" 🔁" if r.recurring else "")
        out.append(f'<li><span class="clock">{escape(lead)}</span><span>{escape(title)}{marks}</span></li>')
    return f'<ul class="tasks">{"".join(out)}</ul>'


def _day_name(day: date, today: date) -> str:
    prefix = "Hari ini · " if day == today else "Besok · " if day == today + timedelta(days=1) else ""
    return prefix + tgl(day)


def _tiles(d: TaskData) -> str:
    share = d.on_time_share
    overdue = len(d.overdue)
    return '<div class="tiles">' + "".join([
        tile("Hari ini", str(d.today_count), "tugas terbuka", hero=True),
        tile("7 hari ke depan", str(d.upcoming_count)),
        tile("Terlewat", f"⚠️ {overdue}" if overdue else "0", "7 hari terakhir"),
        tile("Tepat waktu", "-" if share is None else f"{share}%", f"{len(d.weeks)} minggu terakhir"),
    ]) + "</div>"


def _agenda(d: TaskData) -> str:
    html = ""
    for day, rows in d.agenda:
        body = _items(rows) if rows else '<p class="muted">Tidak ada tugas terbuka.</p>'
        html += f"<h3>{escape(_day_name(day, d.today))}</h3>{body}"
    return card("Agenda 7 hari", html)


def _load_card(d: TaskData) -> str:
    points = [(str(day.day), count, tgl(day)) for day, count in d.load]
    rows = [(_day_name(day, d.today), count) for day, count in d.load]
    return card("Beban pekan ini & pekan depan",
                charts.count_columns(points) + details("Lihat angkanya", table(["Hari", "Tugas"], rows, (1,))))


def _weekly_card(d: TaskData) -> str:
    columns = [(tgl(w.monday, False), [w.on_time, w.late, w.missed, w.upcoming]) for w in d.weeks]
    rows = [(f"{tgl(w.monday, False)} – {tgl(w.monday + timedelta(days=6), False)}",
             w.on_time, w.late, w.missed, w.upcoming) for w in reversed(d.weeks)]
    body = charts.stacked_columns(columns, SERIES)
    body += table(["Pekan", "Tepat", "Telat", "Lewat", "Nanti"], rows, (1, 2, 3, 4))
    body += f'<p class="muted small">Dihitung dari tanggal jatuh tempo, maksimal {WEEKS} minggu.</p>'
    return card("Selesai tepat waktu per minggu", body)


def render(d: TaskData) -> str:
    html = "<h1>To-Do & Jadwal</h1>" + f'<div class="muted">{escape(tgl(d.today))}</div>' + _tiles(d)
    if d.overdue or d.overdue_older:
        body = _items(d.overdue, show_date=True) if d.overdue else ""
        if d.overdue_older:
            body += f'<p class="muted small">Ada {d.overdue_older} lagi yang lewat lebih dari 7 hari.</p>'
        html += card("Terlewat", body)
    html += _agenda(d)
    if d.undated:
        body = _items(d.undated)
        if d.undated_total > len(d.undated):
            body += f'<p class="muted small">…dan {d.undated_total - len(d.undated)} lagi.</p>'
        html += card("Tanpa tanggal", body)
    html += _load_card(d) + _weekly_card(d)
    if d.series:
        rows = [(r.title, r.rule, tgl(r.next_day), r.remaining) for r in d.series]
        html += card("Tugas berulang", table(["Tugas", "Pola", "Berikutnya", "Sisa"], rows, (3,)))
    p = d.priority
    html += card("Prioritas tugas terbuka",
                 f"<p>❗ Penting: <b>{p[1]}</b> · Biasa: <b>{p[2]}</b> · Santai: <b>{p[3]}</b></p>"
                 '<p class="muted small">Termasuk yang terlewat, 7 hari ke depan, dan tanpa tanggal.</p>')
    return html + card("Unduh data", EXPORT_FORM)
