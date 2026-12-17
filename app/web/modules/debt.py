"""Blok "utang ke tabungan" untuk Beranda dan Keuangan."""

from datetime import date
from html import escape

from app.finance.debt import Debt
from app.finance.fmt import rp, tgl
from app.web.layout import item, item_list


def debt_body(owed: Debt, due: date | None, limit: int = 8) -> str:
    """Catatan jatuh tempo + daftar yang belum lunas (terlama dulu)."""
    later = f"siklus mulai {tgl(due, False)}" if due else "siklus depan"
    when = []
    if owed.overdue:
        when.append(f"{rp(owed.overdue)} dari siklus lalu, bayar siklus ini")
    if owed.upcoming:
        when.append(f"{rp(owed.upcoming)} bayar di {later}" if owed.overdue else f"Dibayar di {later}")
    note = (f'<div class="notice">🪣 <b>Utang ke tabungan {rp(owed.remaining)}</b><br>{escape("; ".join(when))}. '
            'Bayar lewat bot: "bayar utang 100rb".</div>')
    rows = [
        item(escape(e.description), f"{tgl(e.day, False)}" + (f" · dari {rp(e.amount)}" if e.remaining < e.amount else ""),
             trail_html=f'<span class="amount">{rp(e.remaining)}</span>')
        for e in owed.open_entries[:limit]
    ]
    more_count = len(owed.open_entries) - limit
    tail = f'<p class="muted small">…dan {more_count} lagi.</p>' if more_count > 0 else ""
    return f'<div class="debt">{note}{item_list(rows)}{tail}</div>'
