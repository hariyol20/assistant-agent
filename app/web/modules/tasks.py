"""Halaman To-Do & Jadwal: terlewat, agenda 7 hari, beban per hari, ketepatan per minggu, tugas berulang."""

from datetime import date, datetime, timedelta
from html import escape

from sqlalchemy.orm import Session

from app.finance.fmt import tgl, today_wib
from app.tasks.report_data import WEEKS, TaskData, TaskRow, task_data
from app.web import charts
from app.web.layout import (
    card,
    columns,
    details,
    empty,
    heading,
    icon,
    item,
    item_list,
    pill,
    searchbar,
    table,
    tile,
    tiles,
)
from app.web.modules.attachments import Budget, details_html
from app.web.modules.search import TASK_PATH, link

SERIES = [("Tepat waktu", "st-good"), ("Telat", "st-late"), ("Belum selesai (lewat)", "st-missed"),
          ("Belum jatuh tempo", "st-next")]
EXPORT_FORM = (
    '<form class="row" method="get" action="/dashboard/export.csv">'
    f'<input type="hidden" name="modul" value="tasks"><button>{icon("download")}Unduh CSV tugas</button></form>'
)


def load(s: Session, now: datetime) -> TaskData:
    return task_data(s, today_wib(now))


def _items(rows: list[TaskRow], show_date: bool = False, budget: Budget | None = None) -> str:
    out = []
    for r in rows:
        lead = tgl(r.day, False) if show_date and r.day else r.clock or "kapan aja"
        sub = " · ".join(x for x in (
            r.clock if show_date else "", "❗ penting" if r.high else "", "🔁 berulang" if r.recurring else "") if x)
        cls = "lead high" if r.high or show_date else "lead"
        title = escape(r.title) + details_html(r.notes, r.files, budget)
        out.append(item(title, sub, lead_html=f'<span class="{cls}">{escape(lead)}</span>'))
    return item_list(out)


def _day_name(day: date, today: date) -> str:
    prefix = "Hari ini · " if day == today else "Besok · " if day == today + timedelta(days=1) else ""
    return prefix + tgl(day)


def _tiles(d: TaskData) -> str:
    share = d.on_time_share
    overdue = len(d.overdue)
    return tiles(
        tile("Hari ini", str(d.today_count), "tugas terbuka", strong=True, symbol="check", tone="butter"),
        tile("7 hari ke depan", str(d.upcoming_count), "sudah terjadwal", symbol="calendar", tone="lavender"),
        tile("Terlewat", f"⚠️ {overdue}" if overdue else "0", "7 hari terakhir", symbol="alert", tone="mint"),
        tile("Tepat waktu", "-" if share is None else f"{share}%", f"{len(d.weeks)} minggu terakhir",
             symbol="clock", tone="cobalt"),
    )


def _agenda(d: TaskData, budget: Budget) -> str:
    html = ""
    for day, rows in d.agenda:
        body = _items(rows, budget=budget) if rows else empty("Tidak ada tugas terbuka.")
        html += f"<h3>{escape(_day_name(day, d.today))}</h3>{body}"
    return card("Agenda 7 hari", html, "calendar", panel_tone="butter", aside=f"Hari ini · {tgl(d.today)}")


def _load_card(d: TaskData) -> str:
    points = [(str(day.day), count, tgl(day)) for day, count in d.load]
    rows = [(_day_name(day, d.today), count) for day, count in d.load]
    hrefs = [link(TASK_PATH, dari=day, sampai=day) for day, _ in d.load]
    body = charts.count_columns(points, hrefs=hrefs) + '<p class="hint">Ketuk hari untuk lihat tugasnya.</p>'
    return card("Beban pekan ini & pekan depan",
                body + details("Lihat angkanya", table(["Hari", "Tugas"], rows, (1,))),
                "chart")


def weekly_card(d: TaskData) -> str:
    cols = [(tgl(w.monday, False), [w.on_time, w.late, w.missed, w.upcoming]) for w in d.weeks]
    rows = [(f"{tgl(w.monday, False)} – {tgl(w.monday + timedelta(days=6), False)}",
             w.on_time, w.late, w.missed, w.upcoming) for w in reversed(d.weeks)]
    hrefs = [link(TASK_PATH, dari=w.monday, sampai=w.monday + timedelta(days=6)) for w in d.weeks]
    body = charts.stacked_columns(cols, SERIES, hrefs=hrefs)
    body += '<p class="hint">Ketuk pekan untuk lihat tugasnya.</p>'
    body += details("Lihat angkanya", table(["Pekan", "Tepat", "Telat", "Lewat", "Nanti"], rows, (1, 2, 3, 4)))
    body += f'<p class="muted small">Dihitung dari tanggal jatuh tempo, maksimal {WEEKS} minggu.</p>'
    return card("Selesai tepat waktu per minggu", body, "check")


def render(d: TaskData) -> str:
    badge = pill(f"{d.today_count} agenda hari ini", "solid") if d.today_count else ""
    html = (heading("To-Do & Jadwal", f"{tgl(d.today)} · Agenda terstruktur dan pantauan ketepatan waktu.", badge)
            + _tiles(d) + searchbar(TASK_PATH, "Cari dan saring tugas…"))
    budget = Budget()  # jatah foto yang tampil langsung di halaman ini
    left = ""
    if d.pinned:
        left += card("Disematkan", _items(d.pinned, show_date=True, budget=budget), "pin", panel_tone="rose",
                     aside=f"{len(d.pinned)} tugas")
    if d.overdue or d.overdue_older:
        body = _items(d.overdue, show_date=True, budget=budget) if d.overdue else ""
        if d.overdue_older:
            body += f'<p class="muted small">Ada {d.overdue_older} lagi yang lewat lebih dari 7 hari.</p>'
        left += card("Terlewat", body, "alert", "warn", panel_tone="peach")
    left += _agenda(d, budget)
    if d.undated:
        body = _items(d.undated, budget=budget)
        if d.undated_total > len(d.undated):
            body += f'<p class="muted small">…dan {d.undated_total - len(d.undated)} lagi.</p>'
        left += card("Tanpa tanggal", body, "list")

    right = _load_card(d) + weekly_card(d)
    if d.series:
        series = [
            item(escape(r.title), f"{r.rule} · berikutnya {tgl(r.next_day)}",
                 trail_html=pill(f"sisa {r.remaining}"))
            for r in d.series
        ]
        right += card("Tugas berulang", item_list(series), "refresh")
    p = d.priority
    right += card(
        "Prioritas tugas terbuka",
        f'<div>{pill(f"❗ Penting {p[1]}", "crit")} {pill(f"Biasa {p[2]}", "info")} {pill(f"Santai {p[3]}")}</div>'
        '<p class="muted small">Termasuk yang terlewat, 7 hari ke depan, dan tanpa tanggal.</p>', "list", panel_tone="lavender")
    right += card("Unduh data", EXPORT_FORM, "download", panel_tone="butter")
    return html + columns(left, right, "r57")
