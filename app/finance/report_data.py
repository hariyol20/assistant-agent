"""Angka keuangan untuk dashboard (hanya SELECT, tanpa HTML).

Aturan sama dengan jawaban bot: transaksi hidup saja; grafik/persentase hanya `kind='variable'`
(Kos dan Tabungan ditampilkan terpisah); anggaran dari snapshot `cycle_budgets` siklus itu; jatah
harian dari `compute_status`.
"""

from dataclasses import dataclass, field
from datetime import date, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.finance.bills import bill_lines
from app.finance.cycle import cycle_days
from app.finance.debt import Debt, debt, next_due, saving_balance
from app.finance.service import all_categories, compute_status, cycle_target, pos_income, setting_int
from app.models import BudgetCycle, Category, CycleBudget, Transaction

HISTORY_CYCLES = 6
SELECTABLE_CYCLES = 12
SAVING_NAME = "Tabungan"
POS_ORDER = ("Makan & Minum", "Kos & Tempat Tinggal", "Tabungan", "Lain-lain")  # urutan kartu (permintaan pengguna)
POS_ROWS = 5  # pemakaian terbaru yang ditampilkan per kartu; sisanya lewat halaman cari


@dataclass
class CategoryRow:
    name: str
    spent: int
    budget: int
    previous: int = 0  # siklus sebelumnya sampai hari ke-N yang sama
    id: int = 0  # untuk tautan ke transaksi kategori ini


@dataclass
class DayRow:
    day: date
    amount: int | None  # None = belum terjadi
    cumulative: int | None
    pace: float  # jalur anggaran: anggaran variabel x hari ke-n / panjang siklus


@dataclass
class HistoryRow:
    cycle_id: int
    start: date
    end: date
    spent: int
    budget: int
    days: int  # hari yang sudah berjalan
    is_current: bool


@dataclass
class TxRow:
    id: int
    day: date
    type: str
    category: str
    description: str
    amount: int


@dataclass
class PosRow:
    """Satu pos uang siklus itu: anggarannya, yang sudah dipakai/ditabung, dan untuk apa saja."""

    id: int
    name: str
    kind: str  # variable | fixed | saving
    budget: int
    spent: int
    count: int  # jumlah catatan siklus itu
    rows: list[TxRow]  # terbaru dulu, maks. POS_ROWS


@dataclass
class TodayFigures:
    day_allowance: int  # jatah makan per hari
    day_spent: int  # makan hari ini
    flex_left_cycle: int
    flex_budget: int
    lain_left: int | None  # sisa Lain-lain siklus ini


@dataclass
class FinanceData:
    cycle_id: int
    start: date
    end: date  # akhir siklus (perkiraan bila masih berjalan)
    through: date  # data sampai tanggal ini
    day_no: int
    total_days: int
    is_current: bool
    categories: list[CategoryRow]
    var_spent: int
    var_budget: int
    daily: list[DayRow]
    history: list[HistoryRow]
    previous_start: date | None
    previous_through: date | None
    previous_total: int
    income_base: int
    income_extra: int
    fixed_spent: int
    saving_spent: int
    saving_min: int
    saving_ideal: int
    saving_used: int = 0  # kelebihan Lain-lain yang ditutup dari tabungan
    today: TodayFigures | None = None
    bills: list[str] = field(default_factory=list)
    top: list[TxRow] = field(default_factory=list)
    recent: list[TxRow] = field(default_factory=list)
    pos: list[PosRow] = field(default_factory=list)
    loan_spent: int = 0  # dibayar pakai tabungan siklus ini
    income_saved: int = 0  # pemasukan tambahan yang langsung disetor ke tabungan
    saving_balance: int = 0  # saldo tabungan sepanjang waktu
    moved: dict[int, int] = field(default_factory=dict)  # pos -> dipindah dari tabungan
    saving_moves: list[TxRow] = field(default_factory=list)  # pinjaman & bayar utang siklus ini
    debt: Debt | None = None  # utang ke tabungan (semua siklus)
    debt_due: date | None = None  # siklus berikutnya


def list_cycles(s: Session, limit: int = SELECTABLE_CYCLES) -> list[BudgetCycle]:
    """Terbaru dulu."""
    return list(s.scalars(select(BudgetCycle).order_by(BudgetCycle.start_date.desc()).limit(limit)))


def pick_cycle(cycles: list[BudgetCycle], cycle_id: int | None) -> BudgetCycle | None:
    """Siklus diminta; kalau tidak ada: yang berjalan; kalau tidak ada: terbaru."""
    for c in cycles:
        if c.id == cycle_id:
            return c
    return next((c for c in cycles if c.end_date is None), cycles[0] if cycles else None)


def _expected_end(cycle: BudgetCycle, today: date, cycle_day: int) -> date:
    """Akhir siklus: tanggal tutup, atau H-1 perkiraan siklus berikutnya (mundur ke hari ini bila telat)."""
    if cycle.end_date is not None:
        return cycle.end_date
    return max(cycle_days(cycle.start_date, today, cycle_day).next_start - timedelta(days=1), today)


def finance_data(s: Session, cycles: list[BudgetCycle], cycle: BudgetCycle, today: date) -> FinanceData:
    cycle_day = setting_int(s, "expected_cycle_day", 17)
    cats = {c.id: c for c in all_categories(s)}
    variable = {i for i, c in cats.items() if c.kind == "variable"}

    index = next(i for i, c in enumerate(cycles) if c.id == cycle.id)
    window = cycles[index: index + HISTORY_CYCLES]  # terpilih + sebelumnya (terbaru dulu)
    previous = window[1] if len(window) > 1 else None

    # Satu query untuk semua grafik: pengeluaran per (tanggal, kategori) di rentang yang dipakai.
    query = (
        select(Transaction.tx_date, Transaction.category_id, func.sum(Transaction.amount))
        .where(Transaction.type == "expense", Transaction.deleted_at.is_(None),
               Transaction.tx_date >= window[-1].start_date)
        .group_by(Transaction.tx_date, Transaction.category_id)
    )
    if cycle.end_date is not None:
        query = query.where(Transaction.tx_date <= cycle.end_date)
    rows = [(d, cid, int(a)) for d, cid, a in s.execute(query).all()]

    def in_range(d: date, c: BudgetCycle) -> bool:
        return d >= c.start_date and (c.end_date is None or d <= c.end_date)

    budgets: dict[int, dict[int, int]] = {c.id: {} for c in window}
    for cb in s.scalars(select(CycleBudget).where(CycleBudget.cycle_id.in_(budgets))):
        budgets[cb.cycle_id][cb.category_id] = int(cb.amount)
    for c in window:
        for cid, amount in pos_income(s, c).items():
            budgets[c.id][cid] = budgets[c.id].get(cid, 0) + amount

    def var_budget_of(c: BudgetCycle) -> int:
        return sum(a for cid, a in budgets[c.id].items() if cid in variable)

    spent: dict[int, int] = {}
    per_day: dict[date, int] = {}
    for d, cid, amount in rows:
        if cid is None or not in_range(d, cycle):
            continue
        spent[cid] = spent.get(cid, 0) + amount
        if cid in variable:
            per_day[d] = per_day.get(d, 0) + amount

    is_current = cycle.end_date is None
    end = _expected_end(cycle, today, cycle_day)
    through = min(today, end) if is_current else end
    through = max(through, cycle.start_date)
    total_days = (end - cycle.start_date).days + 1
    if is_current:
        total_days = cycle_days(cycle.start_date, today, cycle_day).total
    day_no = (through - cycle.start_date).days + 1

    budget = budgets[cycle.id]
    var_budget = var_budget_of(cycle)

    daily: list[DayRow] = []
    running = 0
    for n in range((end - cycle.start_date).days + 1):
        d = cycle.start_date + timedelta(days=n)
        pace = var_budget * min(n + 1, total_days) / total_days if total_days else 0
        if d > through:
            daily.append(DayRow(d, None, None, pace))
            continue
        amount = per_day.get(d, 0)
        running += amount
        daily.append(DayRow(d, amount, running, pace))

    previous_spent: dict[int, int] = {}
    previous_through = None
    if previous is not None:
        previous_through = previous.start_date + timedelta(days=day_no - 1)
        if previous.end_date is not None:
            previous_through = min(previous_through, previous.end_date)
        for d, cid, amount in rows:
            if cid is not None and previous.start_date <= d <= previous_through:
                previous_spent[cid] = previous_spent.get(cid, 0) + amount

    categories = [
        CategoryRow(cats[i].name, spent.get(i, 0), budget.get(i, 0), previous_spent.get(i, 0), i)
        for i in variable
        if spent.get(i, 0) or budget.get(i, 0) or previous_spent.get(i, 0)
    ]
    categories.sort(key=lambda r: (-r.spent, -r.budget, r.name))

    history = []
    for c in reversed(window):  # lama -> baru
        current = c.end_date is None
        c_end = _expected_end(c, today, cycle_day)
        last_day = min(today, c_end) if current else c_end
        history.append(HistoryRow(
            c.id, c.start_date, c_end,
            sum(a for d, cid, a in rows if cid in variable and in_range(d, c)),
            var_budget_of(c), max((last_day - c.start_date).days + 1, 1), current,
        ))

    in_cycle = Transaction.tx_date >= cycle.start_date
    if cycle.end_date is not None:
        in_cycle = in_cycle & (Transaction.tx_date <= cycle.end_date)
    income_extra = int(s.scalar(
        select(func.coalesce(func.sum(Transaction.amount), 0)).where(
            Transaction.type == "income", Transaction.income_kind == "extra",
            Transaction.deleted_at.is_(None), in_cycle,
        )
    ))

    data = FinanceData(
        cycle_id=cycle.id, start=cycle.start_date, end=end, through=through, day_no=day_no,
        total_days=total_days, is_current=is_current, categories=categories,
        var_spent=sum(per_day.values()), var_budget=var_budget, daily=daily, history=history,
        previous_start=previous.start_date if previous else None, previous_through=previous_through,
        previous_total=sum(a for cid, a in previous_spent.items() if cid in variable),
        income_base=int(cycle.income_amount or 0), income_extra=income_extra,
        fixed_spent=sum(a for cid, a in spent.items() if cats[cid].kind == "fixed"),
        saving_spent=sum(a for cid, a in spent.items() if cats[cid].kind == "saving"),
        saving_min=cycle_target(cycle, "min"), saving_ideal=cycle_target(cycle, "ideal"),
    )
    lain = next((i for i, c in cats.items() if c.name == "Lain-lain"), None)
    if lain is not None and lain in budget:
        spend_extra = int(s.scalar(select(func.coalesce(func.sum(Transaction.amount), 0)).where(
            Transaction.type == "income", Transaction.extra_alloc == "spend",
            Transaction.deleted_at.is_(None), in_cycle,
        )))
        data.saving_used = max(0, spent.get(lain, 0) - budget[lain] - spend_extra)
    if is_current:
        data.today = today_figures(s, cycle, today)
        data.bills = bill_lines(s, today)

    def tx_rows(stmt) -> list[TxRow]:
        return [
            TxRow(tx.id, tx.tx_date, tx.type, name or "-", tx.description or "-", int(tx.amount))
            for tx, name in s.execute(stmt).all()
        ]

    base = (
        select(Transaction, Category.name)
        .outerjoin(Category, Transaction.category_id == Category.id)
        .where(Transaction.deleted_at.is_(None), in_cycle)
    )
    data.top = tx_rows(
        base.where(Transaction.type == "expense", Category.kind == "variable")
        .order_by(Transaction.amount.desc(), Transaction.id.desc()).limit(5)
    )
    data.recent = tx_rows(base.order_by(Transaction.tx_date.desc(), Transaction.id.desc()).limit(20))

    usage: dict[int, list[TxRow]] = {}
    for tx, name in s.execute(
        base.where(Transaction.type == "expense")
        .order_by(Transaction.tx_date.desc(), Transaction.id.desc())
    ).all():
        usage.setdefault(tx.category_id, []).append(
            TxRow(tx.id, tx.tx_date, tx.type, name or "-", tx.description or "-", int(tx.amount)))
    order = {name: i for i, name in enumerate(POS_ORDER)}
    data.pos = [
        PosRow(i, c.name, c.kind, budget.get(i, 0), spent.get(i, 0), len(usage.get(i, [])), usage.get(i, [])[:POS_ROWS])
        for i, c in sorted(cats.items(), key=lambda kv: (order.get(kv[1].name, len(order)), kv[1].name))
        if budget.get(i, 0) or spent.get(i, 0)
    ]
    data.loan_spent = int(s.scalar(select(func.coalesce(func.sum(Transaction.amount), 0)).where(
        Transaction.type == "loan", Transaction.category_id.is_(None), Transaction.deleted_at.is_(None), in_cycle)))
    data.moved = {cid: int(a) for cid, a in s.execute(select(Transaction.category_id, func.sum(Transaction.amount)).where(
        Transaction.type == "loan", Transaction.category_id.is_not(None), Transaction.deleted_at.is_(None), in_cycle)
        .group_by(Transaction.category_id))}
    data.income_saved = int(s.scalar(select(func.coalesce(func.sum(Transaction.amount), 0)).where(
        Transaction.type == "income", Transaction.extra_alloc == "tabung", Transaction.deleted_at.is_(None),
        in_cycle)))
    data.debt, data.debt_due = debt(s), next_due(s, today)
    data.saving_balance = saving_balance(s).total
    data.saving_moves = tx_rows(base.where(Transaction.type.in_(("loan", "repay"))))
    data.saving_moves += [TxRow(0, e.day, "loan", "-", e.description, e.amount) for e in data.debt.entries
                          if e.description.endswith("lewat anggaran") and cycle.start_date <= e.day
                          and (cycle.end_date is None or e.day <= cycle.end_date)]
    return data


def recent_spending(s: Session, today: date, days: int = 7) -> list[tuple[date, int]]:
    """Pengeluaran variabel (makan dan lain-lain) per hari, `days` hari terakhir, terlama dulu; hari kosong = 0."""
    first = today - timedelta(days=days - 1)
    totals = dict(s.execute(
        select(Transaction.tx_date, func.sum(Transaction.amount))
        .join(Category, Transaction.category_id == Category.id)
        .where(Transaction.type == "expense", Transaction.deleted_at.is_(None), Category.kind == "variable",
               Transaction.tx_date >= first, Transaction.tx_date <= today)
        .group_by(Transaction.tx_date)
    ).tuples().all())
    return [(first + timedelta(days=i), int(totals.get(first + timedelta(days=i), 0))) for i in range(days)]


def today_figures(s: Session, cycle: BudgetCycle, today: date) -> TodayFigures:
    """Angka jatah hari ini, persis sumber yang dipakai bot (`compute_status`)."""
    st = compute_status(s, cycle, today)
    lain = st.lain_id
    return TodayFigures(
        day_allowance=st.day_allowance, day_spent=st.day_spent,
        flex_left_cycle=st.flex_budget - st.flex_spent, flex_budget=st.flex_budget,
        lain_left=st.budget.get(lain, 0) - st.spent.get(lain, 0) if lain else None,
    )
