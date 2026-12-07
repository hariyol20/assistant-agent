"""Halaman Lowongan: cocok & belum ditindaklanjuti, papan lamaran, corong, sumber, skor, kondisi sistem."""

from dataclasses import dataclass
from datetime import datetime
from html import escape

from sqlalchemy.orm import Session

from app.finance.fmt import WIB, tgl
from app.jobs.report_data import PERIODS, TREND_DAYS, JobData, Listing, job_data, source_label
from app.web import charts
from app.web.layout import card, details, table, tile

BOARD_LABEL = {"interview": "Wawancara", "applied": "Dilamar", "saved": "Disimpan", "rejected": "Ditolak"}
EXPORT_FORM = (
    '<form class="row" method="get" action="/dashboard/export.csv">'
    '<input type="hidden" name="modul" value="jobs"><button>Unduh CSV lowongan</button></form>'
)


@dataclass
class View:
    data: JobData
    active_sources: dict[str, bool]


def load(s: Session, now: datetime, days: int, active_sources: dict[str, bool]) -> View:
    return View(job_data(s, now, days), active_sources)


def _period_label(days: int) -> str:
    return f"{days} hari" if days else "Semua"


def _chips(days: int) -> str:
    links = "".join(
        f'<a href="/dashboard/lowongan?hari={p}"{" aria-current=\"true\"" if p == days else ""}>{_period_label(p)}</a>'
        for p in PERIODS
    )
    return f'<div class="chips">{links}</div>'


def _job(j: Listing, extra: str = "") -> str:
    title = escape(j.title)
    if j.url:  # clean_url hanya meloloskan http/https
        title = f'<a href="{escape(j.url)}" rel="noopener noreferrer">{title}</a>'
    meta = " · ".join(x for x in (j.company, j.location, f"skor {j.score}" if j.score is not None else "") if x)
    html = f'<div class="job">{title}<div class="muted small">#{j.id} · {escape(meta)}</div>'
    if extra:
        html += f'<div class="small">{escape(extra)}</div>'
    return html + "</div>"


def _matches(d: JobData) -> str:
    if d.matches:
        body = "".join(_job(j, j.reason) for j in d.matches)
        body += '<p class="muted small">Balas di bot, mis. "simpan #12" atau "abaikan #12".</p>'
    else:
        body = '<p class="muted">Belum ada lowongan skor 70+ yang menunggu.</p>'
    if d.mid_count:
        body += f'<p class="muted small">Ada {d.mid_count} lagi dengan skor 50-69: ketik "lowongan lain" di bot.</p>'
    return card("Cocok, belum ditindaklanjuti", body)


def _board(d: JobData) -> str:
    body = ""
    for status, rows in d.board.items():
        if not rows:
            continue
        items = ""
        for j in rows:
            note = f"{j.deadline} {tgl(j.deadline_day)}" if j.deadline_day else (
                f"sejak {tgl(j.status_day, False)}" if j.status_day else "")
            items += _job(j, note)
        body += f"<h3>{BOARD_LABEL[status]} ({len(rows)})</h3>{items}"
    return card("Papan lamaran", body or '<p class="muted">Belum ada yang disimpan atau dilamar.</p>')


def _funnel(d: JobData) -> str:
    top = d.found
    body = "".join(
        charts.hbar(name, value, top, f"{charts.percent(value, top)}%" if top else "") for name, value in d.funnel
    )
    body += '<p class="muted small">Berdasarkan status terakhir tiap lowongan.</p>'
    return card(f"Corong ({_period_label(d.days).lower()})", body)


def _trend(d: JobData) -> str:
    if not d.trend:
        body = '<p class="muted">Belum ada lowongan masuk.</p>'
    else:
        classes = ["c1", "c2", "c3"]
        series = [
            ("Lainnya", "c0") if name == "lainnya" else (source_label(name), classes[i])
            for i, (name, _) in enumerate(d.trend)
        ]
        columns = [(str(day.day), [values[i] for _, values in d.trend]) for i, day in enumerate(d.trend_days)]
        body = charts.stacked_columns(columns, series, "Temuan per hari per sumber", "lowongan")
    if d.sources:
        rows = [(source_label(x.source), x.found, x.passed, x.good) for x in d.sources]
        body += details(f"Per sumber ({_period_label(d.days).lower()})",
                        table(["Sumber", "Ditemukan", "Lolos", "70+"], rows, (1, 2, 3)))
    return card(f"Temuan {TREND_DAYS} hari terakhir", body)


def _scores_and_reasons(d: JobData) -> str:
    points = [(label, n, f"Skor {label}") for label, n in d.score_bins]
    html = card("Sebaran skor", charts.count_columns(points, "Sebaran skor", "lowongan"))
    if d.filter_reasons:
        top = d.filter_reasons[0][1]
        html += card("Kenapa ditolak filter", "".join(charts.hbar(r, n, top) for r, n in d.filter_reasons))
    return html


def _health(view: View) -> str:
    h = view.data.health
    active = ", ".join(f"{name} {'✅' if on else '❌'}" for name, on in view.active_sources.items())
    rows = []
    for name, ran_at, found in h.last_runs:
        local = ran_at.astimezone(WIB)
        rows.append((name.capitalize(), f"{tgl(local.date())} {local:%H.%M}", "-" if found is None else found))
    body = f'<p class="small">Aktif: {escape(active)}</p>'
    body += table(["Sumber", "Terakhir dicek (WIB)", "Hasil"], rows, (2,)) if rows else (
        '<p class="muted">Belum pernah dicek.</p>')
    body += (f"<p class=\"small\">Menunggu skor: {h.waiting_score} · email antre: {h.emails_pending} · "
             f"email gagal: {h.emails_error}</p>")
    if h.errors_24h:
        body += f"<p>⚠️ {h.errors_24h} error pengambilan lowongan dalam 24 jam.</p>"
    return card("Kondisi sumber", body)


def render(view: View) -> str:
    d = view.data
    waiting = len(d.matches)
    tiles = '<div class="tiles">' + "".join([
        tile("Cocok menunggu", f"{waiting}{'+' if waiting >= 10 else ''}", "skor 70+, 14 hari", hero=True),
        tile("Disimpan", str(len(d.board["saved"]))),
        tile("Dilamar", str(len(d.board["applied"]))),
        tile("Wawancara", str(len(d.board["interview"]))),
    ]) + "</div>"
    return ("<h1>Lowongan</h1>" + tiles + _matches(d) + _board(d) + _chips(d.days) + _funnel(d) + _trend(d)
            + _scores_and_reasons(d) + _health(view) + card("Unduh data", EXPORT_FORM))
