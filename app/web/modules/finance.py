"""Halaman Keuangan: angka utama, ritme siklus, anggaran vs terpakai, tren, banding siklus, transaksi."""

from dataclasses import dataclass
from datetime import datetime
from html import escape

from sqlalchemy.orm import Session

from app.finance.fmt import rp, rp_round, tgl, today_wib
from app.finance.report_data import FinanceData, PosRow, TxRow, finance_data, list_cycles, pick_cycle
from app.models import BudgetCycle
from app.web import charts
from app.web.layout import (
    card,
    columns,
    details,
    empty,
    heading,
    hero,
    icon,
    item,
    item_list,
    lead_icon,
    more,
    pill,
    searchbar,
    table,
    tile,
    tiles,
)
from app.web.modules.debt import debt_body
from app.web.modules.search import TX_PATH, link

EXPORT_FORM = (
    '<form class="row" method="get" action="/dashboard/export.csv">'
    '<input type="hidden" name="modul" value="finance">'
    '<select name="cakupan" aria-label="Cakupan"><option value="cycle">Siklus berjalan</option>'
    '<option value="last_cycle">Siklus lalu</option><option value="all">Semua</option></select>'
    '<label class="small"><input type="checkbox" name="dihapus" value="1"> sertakan yang dihapus</label>'
    f'<button>{icon("download")}Unduh CSV</button></form>'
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


def _saving_note(d: FinanceData) -> str:
    net = d.saving_spent - d.saving_used
    if d.saving_min == d.saving_ideal:
        status = "target tercapai" if net >= d.saving_ideal else "belum mencapai target"
        note = f"{status} (target {rp(d.saving_ideal)})"
    else:
        status = ("ideal tercapai" if net >= d.saving_ideal
                  else "minimal tercapai" if net >= d.saving_min else "belum mencapai minimal")
        note = f"{status} (min {rp(d.saving_min)})"
    if d.saving_used:
        note += f" · dipakai nutup Lain-lain {rp(d.saving_used)}"
    return note


_POS_LOOK = {  # nama pos -> (ikon, warna panel)
    "Makan & Minum": ("wallet", "mint"), "Kos & Tempat Tinggal": ("home", "peach"),
    "Tabungan": ("star", "butter"), "Lain-lain": ("list", "lavender"),
}


def _money_card(d: FinanceData) -> str:
    """Kartu besar: uang yang masih ada. Tabungan tetap uang sendiri, jadi tidak mengurangi angka ini."""
    income = d.income_base + d.income_extra
    out = d.fixed_spent + d.var_spent + d.loan_spent
    note = f"Masuk {rp(income)}, terpakai {rp(out)}"
    note += f" · termasuk tabungan {rp(d.saving_spent)}" if d.saving_spent else " · tabungan belum disisihkan"
    extras = [("Pemasukan", rp(income)), ("Terpakai", rp(out)), ("Ditabung", rp(d.saving_spent))]
    free = income - (sum(p.budget for p in d.pos) - sum(d.moved.values())) - d.income_saved
    if free > 0:
        extras.append(("Belum masuk pos", rp(free)))
    label = "Uang saat ini" if d.is_current else "Sisa uang siklus ini"
    return hero(label, rp(income - out), note, extras=extras)


def _debt_card(d: FinanceData) -> str:
    """Utang ke tabungan sendiri: sisa, kapan dibayar, dan dipakai untuk apa."""
    owed = d.debt
    if owed is None or not owed.remaining:
        return ""
    return card("Utang ke tabungan", debt_body(owed, d.debt_due), "pin", panel_tone="rose")


def _pos_card(d: FinanceData, p: PosRow) -> str:
    saving = p.kind == "saving"
    share = 100 * p.spent / p.budget if p.budget else 100 if p.spent else 0
    if saving:
        balance = ("-" if d.saving_balance < 0 else "") + rp(abs(d.saving_balance))
        lo, hi = d.saving_min, d.saving_ideal
        status = "ideal tercapai" if p.spent >= hi else "aman" if p.spent >= lo else "belum mencapai minimal"
        note = f"Setoran bulan ini {rp(p.spent)} · minimal {rp(lo)}, ideal {rp(hi)} · {status}"
        head = hero("Saldo tabungan", balance, note, share=share, over=d.saving_balance < 0, flat=True)
        if d.saving_balance < 0:
            head += empty('Punya tabungan sebelumnya? Isi lewat bot: "saldo tabungan awal 5jt".')
    else:
        left = p.budget - p.spent
        note = f"Terpakai {rp(p.spent)} dari {rp(p.budget)}"
        if d.moved.get(p.id):
            note += f" (termasuk {rp(d.moved[p.id])} dari tabungan)"
        head = hero("Sisa" if left >= 0 else "Lewat anggaran", rp(abs(left)), note, share=share, over=left < 0, flat=True)
    used = sorted([*p.rows, *d.saving_moves], key=lambda t: (t.day, t.id), reverse=True)[:5] if saving else p.rows
    rows = []
    for t in used:
        plus = saving and t.type != "loan"  # Tabungan: setoran & bayar utang menambah, pinjaman mengurangi
        rows.append(item(escape(t.description), tgl(t.day, False),
                         trail_html=f'<span class="amount{" in" if plus else ""}">{"+" if plus else "-"}{rp(t.amount)}</span>'))
    body = head + (item_list(rows) if rows else empty("Belum ada tabungan." if saving else "Belum ada pemakaian."))
    if p.count > len(p.rows):
        body += more(link(TX_PATH, kategori=p.id, dari=d.start, sampai=d.through, jenis="expense"),
                     f"Lihat semua ({p.count})")
    symbol, tone = _POS_LOOK.get(p.name, ("wallet", "rose"))
    return card(p.name, body, symbol, panel_tone=tone, aside=f"{rp(p.budget)}/siklus")


def _pos_cards(d: FinanceData) -> str:
    cards = [_pos_card(d, p) for p in d.pos]
    # Berpasangan, supaya urutan di HP tetap: makan, kos, tabungan, lain-lain.
    return "".join(columns(cards[i], cards[i + 1] if i + 1 < len(cards) else "") for i in range(0, len(cards), 2))


def _summary(d: FinanceData) -> str:
    var_share = charts.percent(d.var_spent, d.var_budget)
    var_note = f"{var_share}% dari {rp(d.var_budget)}"
    saving = tile("Tabungan", rp(d.saving_spent), _saving_note(d), symbol="star", tone="butter")
    if d.today is None:
        return hero("Pengeluaran variabel", rp(d.var_spent), var_note, share=var_share,
                    over=d.var_spent > d.var_budget) + tiles(saving)
    t = d.today
    left = t.flex_allowance - t.flex_spent_today
    share = 100 * t.flex_spent_today / t.flex_allowance if t.flex_allowance > 0 else 100 if t.flex_spent_today else 0
    top = hero("Sisa jatah hari ini", _left(left),
               f"Terpakai {rp(t.flex_spent_today)} dari jatah {rp_round(t.flex_allowance)}",
               share=share, over=left < 0)
    return top + tiles(
        tile("Sisa anggaran fleksibel", _left(t.flex_left_cycle), f"dari {rp(t.flex_budget)}", symbol="wallet",
             tone="mint"),
        tile("Pengeluaran variabel", rp(d.var_spent), var_note, symbol="chart", tone="peach"),
        saving,
    )


def _pace_card(d: FinanceData) -> str:
    """Seberapa cepat anggaran terpakai dibanding hari yang sudah berjalan."""
    if not d.is_current or not d.var_budget or not d.total_days:
        return ""
    time_share = min(100, charts.percent(d.day_no, d.total_days))
    money_share = charts.percent(d.var_spent, d.var_budget)
    gap = money_share - time_share
    verdict = (pill("lebih cepat dari waktu", "warn") if gap > 5
               else pill("hemat", "good") if gap < -5 else pill("sesuai waktu", "info"))

    def bar(label: str, share: int, cls: str) -> str:
        return (f'<div class="meter"><div class="meter-head"><span class="small">{label}</span>'
                f'<span class="small muted">{share}%</span></div><div class="track">'
                f'<div class="fill {cls}" style="width:{min(share, 100)}%"></div></div></div>')

    body = bar("Waktu berjalan", time_share, "neutral") + bar(
        "Anggaran terpakai", money_share, "over" if money_share > 100 else "warn" if gap > 5 else "ok")
    return card("Ritme siklus", body + f"<div>{verdict}</div>", "clock", panel_tone="butter")


def _budget_card(d: FinanceData) -> str:
    if not d.categories:
        return card("Anggaran per kategori", empty("Belum ada pengeluaran atau anggaran."), "wallet")
    meters = "".join(
        charts.meter(c.name, c.spent, c.budget,
                     link(TX_PATH, kategori=c.id, dari=d.start, sampai=d.through, jenis="expense"))
        for c in d.categories
    )
    return card("Anggaran per kategori", meters + '<p class="hint">Ketuk kategori untuk lihat transaksinya.</p>',
                "wallet")


def _daily_cards(d: FinanceData) -> str:
    done = [r for r in d.daily if r.amount is not None]
    points = [(str(r.day.day), r.amount) for r in d.daily]
    rows = [(tgl(r.day), rp(r.amount or 0), rp(r.cumulative or 0), rp(r.pace)) for r in reversed(done)]
    lines = charts.cumulative_lines(
        [_short(r.day) for r in d.daily], [r.cumulative for r in d.daily], [r.pace for r in d.daily])
    numbers = details("Lihat angkanya", table(["Tanggal", "Hari itu", "Kumulatif", "Jalur"], rows, (1, 2, 3)))
    hrefs = [link(TX_PATH, dari=r.day, sampai=r.day, variabel="1") if r.amount is not None else None
             for r in d.daily]
    per_day = charts.daily_columns(points, hrefs=hrefs) + '<p class="hint">Ketuk hari untuk lihat transaksinya.</p>'
    # Batang di HP terlalu kurus untuk jari: sediakan juga daftar hari dengan baris yang lega.
    spent_days = [
        item(f'<a href="{escape(link(TX_PATH, dari=r.day, sampai=r.day, variabel="1"))}">{tgl(r.day)}</a>',
             trail_html=f'<span class="amount">{rp(r.amount)}</span>')
        for r in reversed(done) if r.amount
    ]
    if spent_days:
        per_day += details("Pilih hari dari daftar", item_list(spent_days))
    return (card("Kumulatif vs jalur anggaran", lines + numbers, "chart")
            + card("Pengeluaran variabel per hari", per_day, "calendar"))


def _compare_card(d: FinanceData) -> str:
    bars = [
        charts.CycleBar(
            _short(h.start), h.spent, h.budget,
            f"{rp(h.spent)} dari {rp(h.budget)}, {h.days} hari{' (berjalan)' if h.is_current else ''}",
            f"/dashboard/keuangan?c={h.cycle_id}")
        for h in d.history
    ]
    body = charts.cycle_columns(bars)
    if d.previous_start is None:
        body += '<p class="muted small">Belum ada siklus sebelumnya untuk dibandingkan.</p>'
    else:
        diff = d.var_spent - d.previous_total
        verdict = "sama" if diff == 0 else f"{'lebih boros' if diff > 0 else 'lebih hemat'} {rp(abs(diff))}"
        body += (f"<p>Sampai hari ke-{d.day_no}: <b>{rp(d.var_spent)}</b>; siklus sebelumnya di hari yang sama "
                 f"{rp(d.previous_total)} ({escape(verdict)}).</p>")
        per_cat = [
            (c.name, rp(c.spent), rp(c.previous), ("+" if c.spent > c.previous else "") + rp(c.spent - c.previous))
            for c in d.categories if c.spent or c.previous
        ]
        body += details("Per kategori", table(["Kategori", "Ini", "Sebelumnya", "Selisih"], per_cat, (1, 2, 3)))
    rows = [
        (f"{_short(h.start)} – {_short(h.end)}{' (berjalan)' if h.is_current else ''}", rp(h.spent), rp(h.budget),
         rp(h.spent / h.days))
        for h in reversed(d.history)
    ]
    body += details("Per siklus", table(["Siklus", "Terpakai", "Anggaran", "Rata-rata/hari"], rows, (1, 2, 3)))
    return card("Perbandingan siklus", body, "chart")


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
        head += f'<div class="notice">🚨 Pengeluaran melebihi pemasukan {rp(used - income)}.</div>'
    return card("Ke mana uang siklus ini", head + charts.stacked_bar(parts, income), "wallet", panel_tone="lavender")


def _tx_list(rows: list[TxRow]) -> str:
    if not rows:
        return empty("Belum ada.")
    out = []
    for t in rows:
        income = t.type == "income"
        amount = ("+" if income else "-") + rp(t.amount)
        label = "Pemasukan" if income else {"loan": "Pakai tabungan", "repay": "Bayar utang"}.get(t.type, t.category)
        out.append(item(
            escape(t.description), f"{tgl(t.day, False)} · {label}",
            lead_html=lead_icon("trend", "mint") if income else lead_icon("wallet", "butter"),
            trail_html=f'<span class="amount{" in" if income else ""}">{amount}</span>',
        ))
    return item_list(out)


def render(view: View) -> str:
    d = view.data
    if d is None:
        return (
            heading("Keuangan")
            + searchbar(TX_PATH, "Cari transaksi, kategori, atau catatan…")
            + card("Belum ada siklus",
                   '<p>Catat gaji lewat bot, mis. "gaji masuk 5.729.000", lalu jawab "ya".</p>', "wallet")
            + card("Unduh data", EXPORT_FORM, "download", panel_tone="butter")
        )
    when = f"hari ke-{d.day_no} dari {d.total_days}" if d.is_current else f"selesai, {d.total_days} hari"
    html = (heading(f"Siklus {_short(d.start)} – {_short(d.end)}", when) + searchbar(TX_PATH, "Cari transaksi, kategori, atau catatan…")
            + _chips(view) + _money_card(d) + _debt_card(d) + _pos_cards(d) + _summary(d))
    bills = ""
    if d.bills:
        bills = card("Tagihan", item_list([item(escape(line)) for line in d.bills]), "calendar", panel_tone="peach")
    html += columns(_pace_card(d) + _budget_card(d) + bills, _daily_cards(d))
    html += columns(
        _compare_card(d) + _allocation_card(d),
        card("5 pengeluaran terbesar", _tx_list(d.top), "star", panel_tone="rose"),
    )
    recent = _tx_list(d.recent) + more(TX_PATH, "Cari & saring transaksi")
    return html + columns(card("20 transaksi terakhir", recent, "list"),
                          card("Unduh data", EXPORT_FORM, "download", panel_tone="butter"))
