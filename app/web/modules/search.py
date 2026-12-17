"""Halaman cari & saring: transaksi, tugas, lowongan. Form GET biasa (tanpa JavaScript)."""

from collections.abc import Sequence
from datetime import date, datetime, timedelta
from html import escape

from sqlalchemy.orm import Session

from app.finance.fmt import WIB, rp, tgl, today_wib
from app.finance.report_data import list_cycles
from app.finance.service import all_categories
from app.jobs.report_data import _listing
from app.tasks.attachments import attachments_for
from app.tasks.report_data import file_refs
from app.web import search_data as data
from app.web.layout import card, empty, heading, icon, item, item_list, lead_icon, more, pill
from app.web.modules.attachments import Budget, details_html
from app.web.modules.jobs import _job

TX_PATH = "/dashboard/keuangan/cari"
TASK_PATH = "/dashboard/tugas/cari"
JOB_PATH = "/dashboard/lowongan/cari"


def link(path: str, **params: object) -> str:
    query = data.query_string(params)
    return f"{path}?{query}" if query else path


# --- potongan form ------------------------------------------------------------------


def _field(label: str, control: str) -> str:
    return f"<label><span>{escape(label)}</span>{control}</label>"


def _search_box(value: str, hint: str) -> str:
    return (f'<label class="wide search"><span class="sr">Cari</span>{icon("search")}'
            f'<input type="search" name="q" value="{escape(value)}" '
            f'maxlength="{data.MAX_QUERY}" placeholder="{escape(hint)}"></label>')


def _date_input(label: str, name: str, value: date | None) -> str:
    return _field(label, f'<input type="date" name="{name}" value="{value.isoformat() if value else ""}">')


def _select(label: str, name: str, options: Sequence[tuple[object, str]], current: object) -> str:
    body = "".join(
        f'<option value="{escape(str(v))}"{" selected" if str(v) == str(current or "") else ""}>{escape(t)}</option>'
        for v, t in options
    )
    return _field(label, f'<select name="{name}">{body}</select>')


def _check(label: str, name: str, on: bool) -> str:
    return (f'<label class="wide check"><input type="checkbox" name="{name}" value="1"{" checked" if on else ""}> '
            f"{escape(label)}</label>")


def _form(path: str, fields: str) -> str:
    return (f'<form class="filters" method="get" action="{path}">{fields}'
            f'<button class="wide">Terapkan</button><a class="wide reset" href="{path}">Hapus saringan</a></form>')


def _chips(options: Sequence[tuple[str, str, bool]]) -> str:
    links = "".join(
        f'<a href="{escape(href)}"{" aria-current=\"true\"" if on else ""}>{escape(label)}</a>'
        for label, href, on in options
    )
    return f'<div class="chips">{links}</div>'


def _pager(path: str, params: dict[str, object], page: int, count: int) -> str:
    html = ""
    if page > 1:
        html += more(link(path, **params, hal=page - 1), "‹ Sebelumnya")
    if page * data.PAGE_SIZE < count:
        html += more(link(path, **params, hal=page + 1), f"Berikutnya ({count - page * data.PAGE_SIZE} lagi) ›")
    return html


# --- transaksi ----------------------------------------------------------------------


def transactions(s: Session, now: datetime, f: data.TxFilter) -> str:
    today = today_wib(now)
    result = data.search_transactions(s, f)
    cats = all_categories(s)
    cycles = list_cycles(s)
    current = next((c for c in cycles if c.end_date is None), None)

    presets: list[tuple[str, date | None, date | None]] = [
        ("Semua", None, None), ("Hari ini", today, today), ("7 hari", today - timedelta(days=6), today)]
    if current is not None:
        presets.append(("Siklus ini", current.start_date, today))
    keep = {**f.params(), "dari": None, "sampai": None}
    chips = _chips([(label, link(TX_PATH, **{**keep, "dari": a, "sampai": b}), (f.start, f.end) == (a, b))
                    for label, a, b in presets])

    fields = _search_box(f.q, "mis. kopi, grab, kos")
    fields += _date_input("Dari", "dari", f.start) + _date_input("Sampai", "sampai", f.end)
    fields += _select("Kategori", "kategori", [("", "Semua kategori")] + [(c.id, c.name) for c in cats], f.category)
    fields += _select("Jenis", "jenis", [("", "Semua"), ("expense", "Pengeluaran"), ("income", "Pemasukan")], f.kind)
    fields += _select("Urutkan", "urut", [("", "Terbaru"), ("besar", "Nominal terbesar")],
                      "besar" if f.biggest_first else "")
    fields += _check("Hanya pengeluaran variabel (tanpa Kos & Tabungan)", "variabel", f.variable_only)

    total = f"{result.count} transaksi · keluar {rp(result.spent)}"
    if result.earned:
        total += f" · masuk {rp(result.earned)}"
    rows = [
        item(escape(desc), f"{tgl(day, False)} {day.year} · "
             f"{ {'income': 'Pemasukan', 'loan': 'Pakai tabungan', 'repay': 'Bayar utang'}.get(kind, cat) }",
             lead_html=lead_icon("trend", "mint") if kind == "income" else lead_icon("wallet", "butter"),
             trail_html=f'<span class="amount{" in" if kind == "income" else ""}">'
                        f'{"+" if kind == "income" else "-"}{rp(amount)}</span>')
        for day, kind, cat, desc, amount in result.rows
    ]
    body = f"<p><b>{total}</b></p>" + (item_list(rows) if rows else empty("Tidak ada yang cocok."))
    return (heading("Cari transaksi") + more("/dashboard/keuangan", "‹ Kembali ke Keuangan") + chips
            + card("Saringan", _form(TX_PATH, fields), "list")
            + card("Hasil", body + _pager(TX_PATH, f.params(), f.page, result.count), "wallet"))


# --- tugas --------------------------------------------------------------------------


def tasks(s: Session, now: datetime, f: data.TaskFilter) -> str:
    rows, count = data.search_tasks(s, f)
    chips = _chips([(label, link(TASK_PATH, **{**f.params(), "status": value}), f.status == value)
                    for value, label in [("", "Semua"), *data.TASK_STATUSES.items()]])
    fields = _search_box(f.q, "mis. meeting, ujian")
    fields += _date_input("Jatuh tempo dari", "dari", f.start) + _date_input("Sampai", "sampai", f.end)
    fields += _select("Status", "status", [("", "Semua"), *data.TASK_STATUSES.items()], f.status)

    today = today_wib(now)
    items = []
    atts = attachments_for(s, [t.id for t in rows])
    budget = Budget()
    for t in rows:
        when = f"{tgl(t.due_date, False)} {t.due_date.year}" if t.due_date else "tanpa tanggal"
        if t.due_at:
            when += f" {t.due_at.astimezone(WIB):%H.%M}"
        marks = " · ".join(x for x in ("❗ penting" if t.priority == 1 else "",
                                       "🔁 berulang" if t.recurrence else "") if x)
        if t.status == "done":
            state = pill("selesai", "good")
        elif t.due_date and t.due_date < today:
            state = pill("terlewat", "warn")
        else:
            state = pill("belum", "info")
        title = escape(t.title) + details_html(t.notes, file_refs(atts.get(t.id)), budget)
        items.append(item(title, " · ".join(x for x in (when, marks) if x), trail_html=state))
    body = f"<p><b>{count} tugas</b></p>" + (item_list(items) if items else empty("Tidak ada yang cocok."))
    return (heading("Cari tugas") + more("/dashboard/tugas", "‹ Kembali ke To-Do") + chips
            + card("Saringan", _form(TASK_PATH, fields), "list")
            + card("Hasil", body + _pager(TASK_PATH, f.params(), f.page, count), "check"))


# --- lowongan -------------------------------------------------------------------------


def jobs(s: Session, f: data.JobFilter) -> str:
    rows, count = data.search_jobs(s, f)
    chips = _chips([(label, link(JOB_PATH, **{**f.params(), "status": value}), f.status == value)
                    for value, label in [("", "Semua"), ("new", "Belum ditandai"), ("saved", "Disimpan"),
                                         ("applied", "Dilamar"), ("interview", "Wawancara")]])
    fields = _search_box(f.q, "judul, perusahaan, atau lokasi")
    fields += _select("Status", "status", [("", "Semua"), *data.JOB_STATUSES.items()], f.status)
    fields += _select("Skor minimal", "skor_min", [("", "Berapa saja"), (50, "50+"), (70, "70+"), (85, "85+")],
                      f.score_min)
    fields += _date_input("Ditemukan dari", "dari", f.start) + _date_input("Sampai", "sampai", f.end)
    fields += _check("Sertakan yang ditolak filter", "ditolak_filter", f.include_filtered)
    if f.score_max is not None:
        fields += f'<input type="hidden" name="skor_max" value="{f.score_max}">'

    items = [_job(_listing(j), f"ditolak: {j.filter_reason}" if j.stage == "filtered" else (j.match_reason or ""))
             for j in rows]
    head = f"<p><b>{count} lowongan</b></p>"
    if f.reason:
        head += f'<p class="small muted">Ditolak filter karena: {escape(f.reason)}</p>'
    if f.score_max is not None:
        head += f'<p class="small muted">Skor {f.score_min or 0}–{f.score_max}</p>'
    body = head + (item_list(items) if items else empty("Tidak ada yang cocok."))
    return (heading("Cari lowongan") + more("/dashboard/lowongan", "‹ Kembali ke Lowongan") + chips
            + card("Saringan", _form(JOB_PATH, fields), "list")
            + card("Hasil", body + _pager(JOB_PATH, f.params(), f.page, count), "briefcase"))
