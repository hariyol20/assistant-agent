"""Utang ke tabungan sendiri (permintaan pengguna 17 Des 2026).

Asalnya dua: (1) dibayar langsung pakai uang tabungan (transaksi type 'loan', kode @PINJAM), dan (2) Lain-lain
melewati anggaran siklus itu (dihitung, tidak disimpan). Berkurang lewat 'repay' ("bayar utang 100rb").
Pembayaran menutup yang PALING LAMA dulu. Utang siklus berjalan jatuh tempo di siklus berikutnya.
"""

from dataclasses import dataclass
from datetime import date

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.finance.cycle import cycle_days
from app.finance.parsing import DEFAULT_CATEGORY
from app.finance.service import pos_income, setting_int
from app.models import BudgetCycle, Category, CycleBudget, Transaction


@dataclass
class DebtEntry:
    day: date
    description: str
    amount: int
    remaining: int = 0
    current_cycle: bool = False  # True = baru dibayar di siklus berikutnya


@dataclass
class Debt:
    entries: list[DebtEntry]  # terlama dulu, semua (termasuk yang sudah lunas)
    repaid: int
    remaining: int
    overdue: int  # sisa dari siklus-siklus sebelumnya: harus dibayar sekarang
    upcoming: int  # sisa dari siklus berjalan: dibayar di siklus berikutnya

    @property
    def open_entries(self) -> list[DebtEntry]:
        return [e for e in self.entries if e.remaining > 0]


def _total(s: Session, *where) -> int:
    return int(s.scalar(select(func.coalesce(func.sum(Transaction.amount), 0)).where(
        Transaction.deleted_at.is_(None), *where)))


def next_due(s: Session, today: date) -> date | None:
    """Tanggal mulai siklus berikutnya (perkiraan): saat utang siklus berjalan jatuh tempo."""
    start = s.scalar(select(BudgetCycle.start_date).where(BudgetCycle.end_date.is_(None)))
    if start is None:
        return None
    return cycle_days(start, today, setting_int(s, "expected_cycle_day", 17)).next_start


def debt(s: Session) -> Debt:
    cycles = list(s.scalars(select(BudgetCycle).order_by(BudgetCycle.start_date)))
    current = next((c for c in reversed(cycles) if c.end_date is None), None)
    entries: list[DebtEntry] = []

    lain = s.scalar(select(Category.id).where(Category.name == DEFAULT_CATEGORY))
    for c in cycles:
        budget = s.scalar(select(CycleBudget.amount).where(
            CycleBudget.cycle_id == c.id, CycleBudget.category_id == lain))
        if budget is None:
            continue
        budget = int(budget) + pos_income(s, c).get(lain, 0)
        within = [Transaction.tx_date >= c.start_date]
        if c.end_date is not None:
            within.append(Transaction.tx_date <= c.end_date)
        spent = _total(s, Transaction.type == "expense", Transaction.category_id == lain, *within)
        extra = _total(s, Transaction.type == "income", Transaction.extra_alloc == "spend", *within)
        over = spent - int(budget) - extra
        if over > 0:
            entries.append(DebtEntry(c.end_date or c.start_date, f"{DEFAULT_CATEGORY} lewat anggaran", over,
                                     current_cycle=c is current))

    for tx in s.scalars(select(Transaction).where(Transaction.type == "loan", Transaction.deleted_at.is_(None))
                        .order_by(Transaction.tx_date, Transaction.id)):
        entries.append(DebtEntry(tx.tx_date, tx.description or "Pakai tabungan", int(tx.amount),
                                 current_cycle=current is not None and tx.tx_date >= current.start_date))

    # Terlama dulu; utang siklus lama selalu sebelum utang siklus berjalan.
    entries.sort(key=lambda e: (e.current_cycle, e.day))
    repaid = _total(s, Transaction.type == "repay")
    left = repaid
    for e in entries:
        paid = min(left, e.amount)
        e.remaining = e.amount - paid
        left -= paid
    overdue = sum(e.remaining for e in entries if not e.current_cycle)
    upcoming = sum(e.remaining for e in entries if e.current_cycle)
    return Debt(entries, repaid, overdue + upcoming, overdue, upcoming)


OPENING_KEY = "saving_opening"  # tabungan yang sudah ada sebelum memakai bot


@dataclass
class SavingBalance:
    opening: int
    deposits: int  # semua setoran ke pos Tabungan
    extra: int  # pemasukan tambahan yang dijawab "tabungan"
    borrowed: int  # pinjaman + kelebihan Lain-lain
    repaid: int

    @property
    def total(self) -> int:
        return self.opening + self.deposits + self.extra - self.borrowed + self.repaid


def saving_balance(s: Session) -> SavingBalance:
    """Saldo tabungan sepanjang waktu: berkurang saat dipinjam, naik lagi saat utang dibayar."""
    saving = select(Category.id).where(Category.kind == "saving")
    owed = debt(s)
    return SavingBalance(
        opening=setting_int(s, OPENING_KEY, 0),
        deposits=_total(s, Transaction.type == "expense", Transaction.category_id.in_(saving)),
        extra=_total(s, Transaction.type == "income", Transaction.extra_alloc == "saving"),
        borrowed=sum(e.amount for e in owed.entries), repaid=owed.repaid,
    )
