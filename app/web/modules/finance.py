"""Halaman Keuangan: kartu ringkas, anggaran vs terpakai, tren harian, banding siklus, alokasi, transaksi."""

from dataclasses import dataclass
from datetime import datetime
from html import escape

from sqlalchemy.orm import Session

from app.finance.fmt import rp, rp_round, tgl, today_wib
from app.finance.report_data import FinanceData, finance_data, list_cycles, pick_cycle
from app.models import BudgetCycle
from app.web import charts
from app.web.layout import card, details, table, tile

EXPORT_FORM = (
    '<form class="row" method="get" action="/dashboard/export.csv">'
    '<input type="hidden" name="modul" value="finance">'
    '<select name="cakupan" aria-label="Cakupan"><option value="cycle">Siklus berjalan</option>'
    '<option value="last_cycle">Siklus lalu</option><option value="all">Semua</option></select>'
    '<label><input type="checkbox" name="dihapus" value="1"> sertakan yang dihapus</label>'
    "<button>Unduh CSV</button></form>"
)


@dataclass
class View:
    cycles: list[BudgetCycle]
    data: FinanceData | None


def load(s: Session, now: datetime, cycle_id: int | None = None) -> View:
    cycles = list_cycles(s)
    cycle = pick_cycle(cycles, cycle_id)
    return View(cycles, finance_data(s, cycles, cycle, today_wib(now)) if cycle else None)


def _left(amount: float) -> str:
    return rp_round(amount) if amount >= 0 else f"lebih {rp_round(-amount)}"


def _short(d) -> str:
    return tgl(d, False)


def _chips(view: View) -> str:
    if len(view.cycles) < 2:
        return ""
    links = []
    for c in view.cycles:
        current = ' aria-current="true"' if view.data and c.id == view.data.cycle_id else ""
        suffix = " (berjalan)" if c.end_date is None else ""
        links.append(f'<a href="/dashboard/keuangan?c={c.id}"{current}>{_short(c.start_date)}{suffix}</a>')
    return f'<div class="chips">{"".join(links)}</div>'


def _tiles(d: FinanceData) -> str:
    tiles = []
    if d.today:
        t = d.today
        tiles.append(tile("Sisa jatah hari ini", _left(t.flex_allowance - t.flex_spent_today),
                          f"jatah {rp_round(t.flex_allowance)}, terpakai {rp(t.flex_spent_today)}", hero=True))
        tiles.append(tile("Sisa anggaran fleksibel", _left(t.flex_left_cycle), f"dari {rp(t.flex_budget)}"))
    tiles.append(tile("Pengeluaran variabel", rp(d.var_spent),
                      f"{charts.percent(d.var_spent, d.var_budget)}% dari {rp(d.var_budget)}", hero=not d.today))
    status = ("ideal tercapai" if d.saving_spent >= d.saving_ideal
              else "minimal tercapai" if d.saving_spent >= d.saving_min else "belum mencapai minimal")
    tiles.append(tile("Tabungan", rp(d.saving_spent), f"{status} (min {rp(d.saving_min)})"))
    return f'<div class="tiles">{"".join(tiles)}</div>'


def _budget_card(d: FinanceData) -> str:
    if not d.categories:
        return card("Anggaran per kategori", '<p class="muted">Belum ada pengeluaran atau anggaran.</p>')
    meters = "".join(charts.meter(c.name, c.spent, c.budget) for c in d.categories)
    return card("Anggaran per kategori", meters)


def _daily_cards(d: FinanceData) -> str:
    done = [r for r in d.daily if r.amount is not None]
    points = [(str(r.day.day), r.amount) for r in d.daily]
    rows = [(tgl(r.day), rp(r.amount or 0), rp(r.cumulative or 0), rp(r.pace)) for r in reversed(done)]
    columns = charts.daily_columns(points)
    lines = charts.cumulative_lines(
        [_short(r.day) for r in d.daily], [r.cumulative for r in d.daily], [r.pace for r in d.daily])
    numbers = details("Lihat angkanya", table(["Tanggal", "Hari itu", "Kumulatif", "Jalur"], rows, (1, 2, 3)))
    return card("Pengeluaran variabel per hari", columns) + card("Kumulatif vs jalur anggaran", lines + numbers)


def _compare_card(d: FinanceData) -> str:
    bars = [
        charts.CycleBar(
            _short(h.start), h.spent, h.budget,
            f"{rp(h.spent)} dari {rp(h.budget)}, {h.days} hari{' (berjalan)' if h.is_current else ''}")
        for h in d.history
    ]
    body = charts.cycle_columns(bars)
    rows = [
        (f"{_short(h.start)} – {_short(h.end)}{' (berjalan)' if h.is_current else ''}", rp(h.spent), rp(h.budget),
         rp(h.spent / h.days))
        for h in reversed(d.history)
    ]
    body += table(["Siklus", "Terpakai", "Anggaran", "Rata-rata/hari"], rows, (1, 2, 3))
    if d.previous_start is None:
        body += '<p class="muted small">Belum ada siklus sebelumnya untuk dibandingkan.</p>'
        return card("Perbandingan siklus", body)
    diff = d.var_spent - d.previous_total
    verdict = "sama" if diff == 0 else f"{'lebih boros' if diff > 0 else 'lebih hemat'} {rp(abs(diff))}"
    body += (f"<p>Sampai hari ke-{d.day_no}: <b>{rp(d.var_spent)}</b>; siklus sebelumnya di hari yang sama "
             f"{rp(d.previous_total)} ({escape(verdict)}).</p>")
    per_cat = [(c.name, rp(c.spent), rp(c.previous), ("+" if c.spent > c.previous else "") + rp(c.spent - c.previous))
               for c in d.categories if c.spent or c.previous]
    body += details("Per kategori", table(["Kategori", "Ini", "Sebelumnya", "Selisih"], per_cat, (1, 2, 3)))
    return card("Perbandingan siklus", body)


def _allocation_card(d: FinanceData) -> str:
    income = d.income_base + d.income_extra
    used = d.fixed_spent + d.saving_spent + d.var_spent
    parts = [
        ("Kos & tetap", d.fixed_spent, "c2"), ("Tabungan", d.saving_spent, "c3"),
        ("Variabel", d.var_spent, "c1"), ("Belum terpakai", max(income - used, 0), "c0"),
    ]
    head = f'<p class="muted small">Pemasukan {rp(d.income_base)}'
    head += f" + tambahan {rp(d.income_extra)}" if d.income_extra else ""
    head += "</p>"
    if used > income:
        head += f"<p>🚨 Pengeluaran melebihi pemasukan {rp(used - income)}.</p>"
    return card("Ke mana uang siklus ini", head + charts.stacked_bar(parts, income))


def _tx_cards(d: FinanceData) -> str:
    top = [(tgl(t.day, False), t.description, t.category, rp(t.amount)) for t in d.top]
    recent = [
        (tgl(t.day, False), t.description, "Pemasukan" if t.type == "income" else t.category,
         ("+" if t.type == "income" else "") + rp(t.amount))
        for t in d.recent
    ]
    empty = '<p class="muted">Belum ada.</p>'
    return (
        card("5 pengeluaran terbesar",
             table(["Tgl", "Deskripsi", "Kategori", "Nominal"], top, (3,)) if top else empty)
        + card("20 transaksi terakhir",
               table(["Tgl", "Deskripsi", "Kategori", "Nominal"], recent, (3,)) if recent else empty)
    )


def render(view: View) -> str:
    d = view.data
    if d is None:
        return (
            "<h1>Keuangan</h1>"
            + card("Belum ada siklus",
                   '<p>Catat kiriman lewat bot, mis. "kiriman masuk 5.729.000", lalu jawab "ya".</p>')
            + card("Unduh data", EXPORT_FORM)
        )
    when = f"hari ke-{d.day_no} dari {d.total_days}" if d.is_current else f"selesai, {d.total_days} hari"
    html = (f"<h1>Siklus {_short(d.start)} – {_short(d.end)}</h1><div class=\"muted\">{when}</div>"
            + _chips(view) + _tiles(d) + _budget_card(d))
    if d.bills:
        html += card("Tagihan", "<ul>" + "".join(f"<li>{escape(line)}</li>" for line in d.bills) + "</ul>")
    return html + _daily_cards(d) + _compare_card(d) + _allocation_card(d) + _tx_cards(d) \
        + card("Unduh data", EXPORT_FORM)
