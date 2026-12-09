"""Halaman Lowongan: cocok & belum ditindaklanjuti, papan lamaran, corong, sumber, skor, kondisi sistem."""

from dataclasses import dataclass
from datetime import datetime
from html import escape

from sqlalchemy.orm import Session

from app.finance.fmt import WIB, tgl
from app.jobs.report_data import PERIODS, TREND_DAYS, JobData, Listing, job_data, source_label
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
    searchbar,
    table,
    tile,
    tiles,
)

BOARD_LABEL = {"interview": "Wawancara", "applied": "Dilamar", "saved": "Disimpan", "rejected": "Ditolak"}
EXPORT_FORM = (
    '<form class="row" method="get" action="/dashboard/export.csv">'
    f'<input type="hidden" name="modul" value="jobs"><button>{icon("download")}Unduh CSV lowongan</button></form>'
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
        title = f'<a href="{escape(j.url)}" rel="noopener noreferrer"><b>{title}</b></a>'
    else:
        title = f"<b>{title}</b>"
    if extra:
        title += f'<span class="sub">{escape(extra)}</span>'
    meta = " · ".join(x for x in (f"#{j.id}", j.company, j.location) if x)
    tone = "good" if (j.score or 0) >= 70 else "mid" if (j.score or 0) >= 50 else ""
    badge = f'<span class="score {tone}" title="Skor kecocokan">{j.score if j.score is not None else "-"}</span>'
    return item(title, meta, lead_html=badge)


def _matches(d: JobData) -> str:
    if d.matches:
        body = item_list([_job(j, j.reason) for j in d.matches])
        body += '<p class="muted small">Balas di bot, mis. "simpan #12" atau "abaikan #12".</p>'
    else:
        body = empty("Belum ada lowongan skor 70+ yang menunggu.")
    if d.mid_count:
        body += f'<p class="muted small">Ada {d.mid_count} lagi dengan skor 50-69: ketik "lowongan lain" di bot.</p>'
    return card("Cocok, belum ditindaklanjuti", body, "spark", panel_tone="lavender")


def _board(d: JobData) -> str:
    body = ""
    for status, rows in d.board.items():
        if not rows:
            continue
        items = []
        for j in rows:
            note = f"{j.deadline} {tgl(j.deadline_day)}" if j.deadline_day else (
                f"sejak {tgl(j.status_day, False)}" if j.status_day else "")
            items.append(_job(j, note))
        body += f"<h3>{BOARD_LABEL[status]} ({len(rows)})</h3>{item_list(items)}"
    return card("Papan lamaran", body or empty("Belum ada yang disimpan atau dilamar."), "briefcase",
                panel_tone="butter")


def _funnel(d: JobData) -> str:
    top = d.found
    body = "".join(
        charts.hbar(name, value, top, f"{charts.percent(value, top)}%" if top else "") for name, value in d.funnel
    )
    body += '<p class="muted small">Berdasarkan status terakhir tiap lowongan.</p>'
    return card(f"Corong ({_period_label(d.days).lower()})", body, "chart")


def _trend(d: JobData) -> str:
    if not d.trend:
        body = empty("Belum ada lowongan masuk.")
    else:
        classes = ["c1", "c2", "c3"]
        series = [
            ("Lainnya", "c0") if name == "lainnya" else (source_label(name), classes[i])
            for i, (name, _) in enumerate(d.trend)
        ]
        cols = [(str(day.day), [values[i] for _, values in d.trend]) for i, day in enumerate(d.trend_days)]
        body = charts.stacked_columns(cols, series, "Temuan per hari per sumber", "lowongan")
    if d.sources:
        rows = [(source_label(x.source), x.found, x.passed, x.good) for x in d.sources]
        body += details(f"Per sumber ({_period_label(d.days).lower()})",
                        table(["Sumber", "Ditemukan", "Lolos", "70+"], rows, (1, 2, 3)))
    return card(f"Temuan {TREND_DAYS} hari terakhir", body, "calendar")


def _scores(d: JobData) -> str:
    from app.web.modules.search import JOB_PATH, link

    points = [(label, n, f"Skor {label}") for label, n in d.score_bins]
    hrefs = [link(JOB_PATH, skor_min=label.split("-")[0], skor_max=label.split("-")[1]) for label, _ in d.score_bins]
    chart = charts.count_columns(points, "Sebaran skor", "lowongan", hrefs=hrefs)
    return card("Sebaran skor", chart + '<p class="hint">Ketuk batang untuk lihat lowongannya.</p>', "chart")


def _reasons(d: JobData) -> str:
    if not d.filter_reasons:
        return ""
    from app.web.modules.search import JOB_PATH, link

    top = d.filter_reasons[0][1]
    bars = "".join(charts.hbar(r, n, top, href=link(JOB_PATH, alasan=r)) for r, n in d.filter_reasons)
    return card("Kenapa ditolak filter", bars + '<p class="hint">Ketuk alasan untuk lihat lowongannya.</p>', "list")


def _health(view: View) -> str:
    h = view.data.health
    active = ", ".join(f"{name} {'✅' if on else '❌'}" for name, on in view.active_sources.items())
    rows = []
    for name, ran_at, found in h.last_runs:
        local = ran_at.astimezone(WIB)
        rows.append((name.capitalize(), f"{tgl(local.date())} {local:%H.%M}", "-" if found is None else found))
    body = f'<p class="small">Aktif: {escape(active)}</p>'
    body += table(["Sumber", "Terakhir dicek (WIB)", "Hasil"], rows, (2,)) if rows else empty("Belum pernah dicek.")
    body += (f'<p class="small muted">Menunggu skor: {h.waiting_score} · email antre: {h.emails_pending} · '
             f"email gagal: {h.emails_error}</p>")
    if h.errors_24h:
        body += f'<div class="notice">⚠️ {h.errors_24h} error pengambilan lowongan dalam 24 jam.</div>'
    return card("Kondisi sumber", body, "refresh")


def render(view: View) -> str:
    from app.web.modules.search import JOB_PATH

    d = view.data
    waiting = len(d.matches)
    summary = tiles(
        tile("Cocok menunggu", f"{waiting}{'+' if waiting >= 10 else ''}", "skor 70+, 14 hari", strong=True,
             symbol="star", tone="cobalt"),
        tile("Disimpan", str(len(d.board["saved"])), symbol="bookmark", tone="lavender"),
        tile("Dilamar", str(len(d.board["applied"])), symbol="send", tone="mint"),
        tile("Wawancara", str(len(d.board["interview"])), symbol="calendar", tone="butter"),
    )
    summary += searchbar(JOB_PATH, "Cari posisi, perusahaan, keahlian, atau lokasi…")
    return (
        heading("Lowongan", "Rekomendasi saja: melamar tetap kamu yang lakukan.", _chips(d.days)) + summary
        + columns(_matches(d), _board(d), "r75")
        + columns(_funnel(d) + _reasons(d), _trend(d) + _scores(d) + _health(view) + card(
            "Unduh data", EXPORT_FORM, "download", panel_tone="butter"))
    )
