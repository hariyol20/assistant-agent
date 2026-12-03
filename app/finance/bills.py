"""Tagihan rutin (HANDOFF bagian 3-4, PRD K-11): Kos Rp1.550.000 tiap tgl 20.

Satu kejadian tagihan = (bill, due_date). Pengeluaran di kategori tagihan (mis. "bayar kos
1.550.000") otomatis ditautkan ke kejadian paling awal yang belum lunas dan jatuh temponya
paling lama GRACE_DAYS hari sebelum tanggal transaksi. Lunas = jumlah transaksi hidup yang
tertaut >= nominal tagihan (bayar dicicil juga terhitung). Tautan dicatat di action_log.

Pengingat H-3 jatuh di tgl 17 = awal siklus, jadi digabung ke pesan awal siklus
(start_new_cycle). Pengingat terjadwal lewat tick: Sprint 4.
"""

import calendar
from dataclasses import dataclass
from datetime import date, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.finance.fmt import rp, tgl
from app.models import BillPayment, RecurringBill, Transaction

GRACE_DAYS = 15  # bayar telat sampai 15 hari masih dihitung untuk jatuh tempo itu


def due_on(year: int, month: int, day: int) -> date:
    """Tanggal jatuh tempo di bulan itu (tgl 31 di bulan pendek = hari terakhir)."""
    return date(year, month, min(day, calendar.monthrange(year, month)[1]))


def _add_months(d: date, n: int) -> tuple[int, int]:
    m = d.month - 1 + n
    return d.year + m // 12, m % 12 + 1


def occurrences(ref: date, day: int, before: int = 1, after: int = 2) -> list[date]:
    """Kejadian di sekitar `ref`: bulan sebelumnya sampai `after` bulan ke depan."""
    return [due_on(*_add_months(ref, k), day) for k in range(-before, after + 1)]


def active_bills(s: Session) -> list[RecurringBill]:
    cache = s.info.get("bills")
    if cache is None:
        cache = list(s.scalars(select(RecurringBill).where(RecurringBill.active).order_by(RecurringBill.id)))
        s.info["bills"] = cache
    return cache


def paid_amounts(s: Session, bill: RecurringBill, dues: list[date]) -> dict[date, int]:
    rows = s.execute(
        select(BillPayment.due_date, func.sum(Transaction.amount))
        .join(Transaction, BillPayment.transaction_id == Transaction.id)
        .where(
            BillPayment.bill_id == bill.id, BillPayment.due_date.in_(dues),
            Transaction.deleted_at.is_(None), Transaction.type == "expense",
            Transaction.category_id == bill.category_id,
        )
        .group_by(BillPayment.due_date)
    ).all()
    return {d: int(a) for d, a in rows}


@dataclass
class BillState:
    bill: RecurringBill
    due: date
    paid: int
    prev_settled: date | None = None  # kejadian sebelumnya yang sudah lunas (jatuh tempo sudah lewat)

    @property
    def amount(self) -> int:
        return int(self.bill.amount)

    @property
    def settled(self) -> bool:
        return self.paid >= self.amount


def bill_state(s: Session, bill: RecurringBill, today: date) -> BillState:
    """Kejadian yang relevan hari ini: yang paling awal sejak today - GRACE_DAYS; bila sudah lunas
    dan jatuh temponya sudah lewat, kejadian berikutnya."""
    cands = [d for d in occurrences(today, bill.day_of_month) if d >= today - timedelta(days=GRACE_DAYS)]
    paid = paid_amounts(s, bill, cands)
    prev: date | None = None
    for d in cands:
        st = BillState(bill, d, paid.get(d, 0), prev)
        if not st.settled or d >= today:
            return st
        prev = d
    return BillState(bill, cands[-1], paid.get(cands[-1], 0), prev)


def _days_text(due: date, today: date) -> str:
    n = (due - today).days
    if n == 0:
        return "hari ini"
    return f"{n} hari lagi" if n > 0 else f"lewat {-n} hari"


def state_text(st: BillState, today: date) -> str:
    """Satu baris status, mis. "Kos Rp1.550.000 jatuh tempo Sab, 20 Des (3 hari lagi), belum dibayar"."""
    name = st.bill.name
    if st.settled:
        return f"✅ {name} {tgl(st.due, False)} sudah lunas"
    part = f", baru dibayar {rp(st.paid)} (kurang {rp(st.amount - st.paid)})" if st.paid else ", belum dibayar"
    body = f"{name} {rp(st.amount)} jatuh tempo {tgl(st.due)} ({_days_text(st.due, today)}){part}"
    if st.prev_settled is not None:
        return f"✅ {name} {tgl(st.prev_settled, False)} sudah lunas. Berikutnya: {body}"
    return f"{'⚠️' if st.due < today else '📌'} {body}"


def bills_for_category(s: Session, category_id: int | None) -> list[RecurringBill]:
    return [b for b in active_bills(s) if category_id is not None and b.category_id == category_id]


def bill_lines(s: Session, today: date, category_id: int | None = None, until: date | None = None) -> list[str]:
    """Status tagihan aktif (opsional: hanya satu kategori / jatuh tempo sebelum `until`)."""
    out = []
    for b in active_bills(s):
        if category_id is not None and b.category_id != category_id:
            continue
        st = bill_state(s, b, today)
        if until is not None and st.due >= until and not st.settled:
            continue
        out.append(state_text(st, today))
    return out


def link_payments(ctx, txs: list[Transaction]) -> list[str]:
    """Tautkan pengeluaran di kategori tagihan ke kejadian tagihan; kembalikan baris status."""
    from app.finance.service import log_action  # impor lambat: service memakai modul ini

    s = ctx.session
    out: list[str] = []
    for tx in txs:
        if tx.type != "expense" or tx.deleted_at is not None:
            continue
        bills = bills_for_category(s, tx.category_id)
        if not bills or s.scalar(select(BillPayment.id).where(BillPayment.transaction_id == tx.id)):
            continue
        bill = bills[0]
        cands = [d for d in occurrences(tx.tx_date, bill.day_of_month)
                 if d >= tx.tx_date - timedelta(days=GRACE_DAYS)]
        paid = paid_amounts(s, bill, cands)
        due = next((d for d in cands if paid.get(d, 0) < int(bill.amount)), cands[0])
        pay = BillPayment(bill_id=bill.id, due_date=due, transaction_id=tx.id)
        s.add(pay)
        s.flush()
        log_action(ctx, "bill_payment", pay.id, "create", None,
                   {"bill_id": bill.id, "due_date": due.isoformat(), "transaction_id": tx.id})
        total = paid_amounts(s, bill, [due]).get(due, 0)
        st = BillState(bill, due, total)
        if st.settled:
            out.append(f"🏠 Tagihan {bill.name} ({tgl(due)}): lunas ✅")
        else:
            out.append(f"🏠 Tagihan {bill.name} ({tgl(due)}): baru dibayar {rp(total)}, kurang {rp(st.amount - total)}.")
    return out
