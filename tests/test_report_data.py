"""Angka dashboard keuangan (Postgres dev): dua siklus buatan, cocok dengan hitungan bot."""

from datetime import date

from sqlalchemy import select

from app.finance.report_data import finance_data, list_cycles, pick_cycle
from app.finance.service import compute_status
from app.models import BudgetCycle, Category, CycleBudget, Transaction

from .conftest import DEFAULT_NOW

TODAY = date(2026, 12, 20)  # hari ke-4 siklus 17 Des
VAR_BUDGET = 2_179_000


def seed(session_factory) -> tuple[int, int]:
    with session_factory() as s:
        cats = {c.name: c for c in s.scalars(select(Category))}
        prev = BudgetCycle(start_date=date(2026, 11, 17), end_date=date(2026, 12, 16), income_amount=5_729_000)
        cur = BudgetCycle(start_date=date(2026, 12, 17), income_amount=5_729_000)
        s.add_all([prev, cur])
        s.flush()
        for cycle in (prev, cur):
            s.add_all([CycleBudget(cycle_id=cycle.id, category_id=c.id, amount=c.monthly_budget)
                       for c in cats.values()])

        def tx(day, amount, cat=None, **extra):
            return Transaction(
                type=extra.pop("type", "expense"), amount=amount, tx_date=day,
                category_id=cats[cat].id if cat else None, description=f"tx {amount}", **extra)

        s.add_all([
            tx(date(2026, 11, 17), 30_000, "Makan & Minum"),
            tx(date(2026, 11, 20), 10_000, "Lain-lain"),
            tx(date(2026, 11, 21), 99_000, "Makan & Minum"),  # sesudah "hari yang sama"
            tx(date(2026, 12, 1), 1_550_000, "Kos & Tempat Tinggal"),
            tx(date(2026, 12, 17), 25_000, "Makan & Minum"),
            tx(date(2026, 12, 19), 40_000, "Makan & Minum"),
            tx(date(2026, 12, 19), 15_000, "Lain-lain"),
            tx(date(2026, 12, 20), 1_550_000, "Kos & Tempat Tinggal"),
            tx(date(2026, 12, 18), 1_800_000, "Tabungan"),
            tx(date(2026, 12, 18), 5_000, "Makan & Minum", deleted_at=DEFAULT_NOW),
            tx(date(2026, 12, 17), 5_729_000, type="income", income_kind="base"),
            tx(date(2026, 12, 18), 100_000, type="income", income_kind="extra"),
        ])
        s.commit()
        return prev.id, cur.id


def load(session_factory, cycle_id=None, today=TODAY):
    with session_factory() as s:
        cycles = list_cycles(s)
        return finance_data(s, cycles, pick_cycle(cycles, cycle_id), today)


def test_siklus_berjalan(session_factory):
    _, cur = seed(session_factory)
    d = load(session_factory)
    assert d.cycle_id == cur and d.is_current
    assert (d.day_no, d.total_days, d.through) == (4, 31, TODAY)
    assert d.end == date(2027, 1, 16)
    assert d.var_spent == 80_000 and d.var_budget == VAR_BUDGET
    rows = {c.name: c for c in d.categories}
    assert (rows["Makan & Minum"].spent, rows["Makan & Minum"].previous) == (65_000, 30_000)
    assert (rows["Lain-lain"].spent, rows["Lain-lain"].previous) == (15_000, 10_000)
    assert "Kos & Tempat Tinggal" not in rows and "Tabungan" not in rows
    assert d.categories[0].name == "Makan & Minum"  # terbesar dulu
    assert len(d.daily) == 31
    assert [r.amount for r in d.daily[:5]] == [25_000, 0, 55_000, 0, None]
    assert [r.cumulative for r in d.daily[:5]] == [25_000, 25_000, 80_000, 80_000, None]
    assert round(d.daily[0].pace) == round(VAR_BUDGET / 31) and round(d.daily[-1].pace) == VAR_BUDGET
    assert d.previous_total == 40_000 and d.previous_through == date(2026, 11, 20)
    assert [(h.spent, h.days, h.is_current) for h in d.history] == [(139_000, 30, False), (80_000, 4, True)]
    assert (d.fixed_spent, d.saving_spent, d.income_base, d.income_extra) == (1_550_000, 1_800_000, 5_729_000, 100_000)
    assert [t.amount for t in d.top] == [40_000, 25_000, 15_000]
    assert 5_000 not in [t.amount for t in d.recent]
    assert d.bills and d.today is not None


def test_cocok_dengan_hitungan_bot(session_factory):
    seed(session_factory)
    d = load(session_factory)
    with session_factory() as s:
        cycle = s.scalar(select(BudgetCycle).where(BudgetCycle.end_date.is_(None)))
        st = compute_status(s, cycle, TODAY)
        names = {c.name: c.id for c in st.cats}
        for row in d.categories:
            assert row.spent == st.spent.get(names[row.name], 0)
            assert row.budget == st.budget.get(names[row.name], 0)
    assert d.today.day_allowance == st.day_allowance == 50_000
    assert d.today.flex_left_cycle == st.flex_budget - st.flex_spent


def test_siklus_lalu_dipilih(session_factory):
    prev, _ = seed(session_factory)
    d = load(session_factory, prev)
    assert not d.is_current and d.today is None and d.bills == []
    assert (d.end, d.total_days, d.day_no) == (date(2026, 12, 16), 30, 30)
    assert d.var_spent == 139_000 and len(d.daily) == 30 and d.daily[-1].amount == 0
    assert d.previous_start is None and len(d.history) == 1


def test_id_tak_dikenal_dan_tanpa_siklus(session_factory):
    with session_factory() as s:
        assert pick_cycle(list_cycles(s), None) is None
    _, cur = seed(session_factory)
    with session_factory() as s:
        assert pick_cycle(list_cycles(s), 999_999).id == cur


def test_siklus_telat_kiriman(session_factory):
    seed(session_factory)
    d = load(session_factory, today=date(2027, 1, 20))  # lewat perkiraan siklus baru
    assert d.end == date(2027, 1, 20) and len(d.daily) == 35 and d.daily[-1].amount == 0
    assert round(d.daily[-1].pace) == VAR_BUDGET  # jalur berhenti di total anggaran
