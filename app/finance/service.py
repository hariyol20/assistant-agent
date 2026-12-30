"""Operasi keuangan di database (tool agent).

Semua angka berasal dari database dan fungsi kode. Setiap perubahan dicatat di
action_log (grup = source_msg_id) sehingga "undo" membatalkan satu pesan utuh.
Transaksi tidak pernah dihapus permanen (soft delete lewat deleted_at).
"""

import json
import re
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import case, delete, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.codes import code_category, strip_codes
from app.finance.cycle import CycleDays, cycle_days
from app.finance.fmt import pct, rp, rp_round, tgl, today_wib
from app.finance.parsing import (
    DEFAULT_CATEGORY,
    find_amounts,
    guess_category,
    normalize,
    parse_amount,
    yes_no,
)
from app.models import (
    ActionLog,
    BillPayment,
    BudgetAlert,
    BudgetCycle,
    Category,
    CycleBudget,
    Setting,
    TaskAttachment,
    Transaction,
)

PENDING_KEY = "pending"
PENDING_TTL = timedelta(minutes=30)
UNDO_HINT = 'Salah? ketik "undo".'
MAX_UNDO_LINES = 10
MAKAN = "Makan & Minum"
LAIN = DEFAULT_CATEGORY  # "Lain-lain": kelebihannya ditutup dari tabungan
SAVING = "Tabungan"


@dataclass
class Ctx:
    session: Session
    now: datetime  # UTC, aware
    msg_id: str

    @property
    def today(self) -> date:
        return today_wib(self.now)


# --- settings & pending -----------------------------------------------------------


def _settings(session: Session) -> dict[str, str | None]:
    """Semua settings, dibaca sekali per sesi DB (hemat bolak-balik ke database)."""
    cache = session.info.get("settings")
    if cache is None:
        cache = dict(session.execute(select(Setting.key, Setting.value)).tuples().all())
        session.info["settings"] = cache
    return cache


def get_setting(session: Session, key: str, default: str = "") -> str:
    value = _settings(session).get(key)
    return value if value not in (None, "") else default


def set_setting(session: Session, key: str, value: str) -> None:
    stmt = pg_insert(Setting).values(key=key, value=value)
    session.execute(stmt.on_conflict_do_update(index_elements=["key"], set_={"value": value}))
    _settings(session)[key] = value


def setting_int(session: Session, key: str, default: int) -> int:
    try:
        return int(get_setting(session, key, str(default)))
    except ValueError:
        return default


def get_pending(ctx: Ctx) -> dict[str, Any] | None:
    raw = get_setting(ctx.session, PENDING_KEY)
    if not raw:
        return None
    try:
        data = json.loads(raw)
        created = datetime.fromisoformat(data["created_at"])
    except (ValueError, KeyError, TypeError):
        return None
    if ctx.now - created > PENDING_TTL:
        return None
    return data


def set_pending(ctx: Ctx, kind: str, payload: dict[str, Any]) -> None:
    data = {"kind": kind, "payload": payload, "created_at": ctx.now.isoformat(), "msg_id": ctx.msg_id}
    set_setting(ctx.session, PENDING_KEY, json.dumps(data))


def clear_pending(ctx: Ctx) -> None:
    if get_setting(ctx.session, PENDING_KEY):
        set_setting(ctx.session, PENDING_KEY, "")


# --- kategori ---------------------------------------------------------------------


def all_categories(session: Session) -> list[Category]:
    """Dibaca sekali per sesi DB; objeknya tetap objek ORM yang sama (perubahan ikut terlihat)."""
    cache = session.info.get("categories")
    if cache is None:
        cache = list(session.scalars(select(Category).order_by(Category.id)))
        session.info["categories"] = cache
    return cache


def resolve_category(session: Session, name: str | None) -> Category | None:
    """Nama kategori dari LLM/pengguna -> baris kategori (toleran: "makan", "pulsa")."""
    if not name:
        return None
    cats = all_categories(session)
    n = normalize(name)
    for c in cats:
        if normalize(c.name) == n:
            return c
    guessed = guess_category(n)
    if guessed:
        for c in cats:
            if c.name == guessed:
                return c
    for c in cats:
        if n and n in normalize(c.name):
            return c
    return None


# --- action_log -------------------------------------------------------------------


def _jsonable(value: Any) -> Any:
    if isinstance(value, Decimal):
        return int(value)
    if isinstance(value, datetime | date):
        return value.isoformat()
    return value


def tx_snapshot(tx: Transaction) -> dict[str, Any]:
    cols = ["type", "amount", "category_id", "description", "tx_date", "income_kind", "extra_alloc", "deleted_at"]
    return {c: _jsonable(getattr(tx, c)) for c in cols}


def log_action(
    ctx: Ctx, entity: str, entity_id: int | None, action: str,
    before: dict[str, Any] | None, after: dict[str, Any] | None,
) -> None:
    ctx.session.add(
        ActionLog(entity=entity, entity_id=entity_id, action=action, before_json=before,
                  after_json=after, source_msg_id=ctx.msg_id)
    )


# --- draf transaksi ---------------------------------------------------------------


@dataclass
class Draft:
    type: str  # expense | income
    amount: int | None
    description: str
    category: str | None  # nama kategori (expense)
    tx_date: date
    income_kind: str | None = None  # base | extra

    def to_json(self) -> dict[str, Any]:
        d = asdict(self)
        d["tx_date"] = self.tx_date.isoformat()
        return d

    @classmethod
    def from_json(cls, d: dict[str, Any]) -> "Draft":
        return cls(**{**d, "tx_date": date.fromisoformat(d["tx_date"])})


def _draft_line(d: Draft, show_date: bool) -> str:
    when = f" [{tgl(d.tx_date)}]" if show_date else ""
    if d.type == "income":
        label = "gaji/pemasukan dasar" if d.income_kind == "base" else "pemasukan tambahan"
        if d.category:
            label += f" → {d.category}"
        return f"• {d.description}: +{rp(d.amount or 0)} ({label}){when}"
    if d.type == "loan" and d.category:
        return f"• Pindah dari tabungan → {d.category}: {rp(d.amount or 0)} (jadi utang){when}"
    if d.type == "loan":
        return f"• {d.description}: {rp(d.amount or 0)} (pakai tabungan, jadi utang){when}"
    if d.type == "repay":
        return f"• Bayar utang tabungan: {rp(d.amount or 0)}{when}"
    return f"• {d.description}: {rp(d.amount or 0)} ({d.category}){when}"


def _lines(drafts: list[Draft], header: str) -> list[str]:
    dates = {d.tx_date for d in drafts}
    if len(dates) == 1:
        return [f"{header} ({tgl(next(iter(dates)))}):"] + [_draft_line(d, False) for d in drafts]
    return [f"{header}:"] + [_draft_line(d, True) for d in drafts]


def propose_transactions(ctx: Ctx, drafts: list[Draft]) -> str:
    """Tanya dulu bila perlu (nominal kosong, gaji = siklus baru, > Rp5 juta); selain itu catat."""
    for i, d in enumerate(drafts):
        if d.amount is None:
            set_pending(ctx, "clarify_amount", {"drafts": [x.to_json() for x in drafts], "index": i})
            hint = ' Kalau satu harga untuk semua, balas "total 17rb".' if len(drafts) > 1 else ""
            return f"{d.description} berapa nominalnya?{hint}"
    threshold = setting_int(ctx.session, "big_amount_threshold", 5_000_000)
    big = [d for d in drafts if (d.amount or 0) > threshold]
    payload = {"drafts": [d.to_json() for d in drafts]}
    if any(d.type == "income" and d.income_kind == "base" for d in drafts):
        set_pending(ctx, "cycle_start", payload)
        lines = _lines(drafts, "Mau kucatat")
        if big:
            lines.append(f"⚠️ Nominal di atas {rp(threshold)}, cek lagi ya.")
        lines.append("Mulai siklus baru hari ini?")
        lines.append('Balas "ya" (catat + siklus baru), "catat aja" (tanpa siklus baru), atau "batal".')
        return "\n".join(lines)
    if big:
        set_pending(ctx, "big_amount", payload)
        lines = _lines(drafts, "Mau kucatat")
        lines.append(f"⚠️ Ada nominal di atas {rp(threshold)}. Yakin? (ya/batal)")
        return "\n".join(lines)
    return commit_transactions(ctx, drafts)


def commit_transactions(ctx: Ctx, drafts: list[Draft], start_cycle: bool = False) -> str:
    s = ctx.session
    cats = {c.name: c for c in all_categories(s)}
    extra_ids: list[int] = []
    created: list[Transaction] = []
    for d in drafts:
        cat = (cats.get(d.category or "") or cats.get(DEFAULT_CATEGORY)) if d.type == "expense" else None
        alloc = None
        if d.type == "income" and d.income_kind == "extra" and d.category:
            cat = cats.get(d.category)  # ke satu pos; Tabungan = disetor, targetnya tidak berubah
            alloc = None if cat is None else "tabung" if cat.kind == "saving" else "pos"
        if d.type == "loan" and d.category:  # tabungan dipindah ke pos
            cat = cats.get(d.category)
        if cat is not None:
            d.category = cat.name
        tx = Transaction(
            type=d.type, amount=d.amount, category_id=cat.id if cat else None,
            description=d.description, tx_date=d.tx_date, source_msg_id=ctx.msg_id,
            income_kind=d.income_kind if d.type == "income" else None, extra_alloc=alloc,
        )
        s.add(tx)
        s.flush()
        created.append(tx)
        log_action(ctx, "transaction", tx.id, "create", None, tx_snapshot(tx))
        if d.type == "income" and d.income_kind == "extra" and alloc is None:
            extra_ids.append(tx.id)

    lines = _lines(drafts, "✅ Tercatat")
    if start_cycle:
        income = next(d for d in drafts if d.type == "income" and d.income_kind == "base")
        lines.append("")
        lines.append(start_new_cycle(ctx, income.tx_date, income.amount or 0))
    expenses = [tx for tx in created if tx.type == "expense"]
    if expenses:
        lines += _after_expense(ctx, expenses)
    lines += _pos_income_lines(ctx, [tx for tx in created
                                     if tx.extra_alloc == "pos" or (tx.type == "loan" and tx.category_id)])
    if any(tx.type in ("loan", "repay") for tx in created):
        lines.append(debt_line(ctx) or "Utang ke tabungan sudah lunas 🎉")
    savers = {c.id for c in cats.values() if c.kind == "saving"}
    if any(tx.type in ("loan", "repay") or (tx.type == "expense" and tx.category_id in savers) for tx in created):
        lines.append(saving_line(ctx))
    cycle = current_cycle(s)
    if cycle is not None and any(tx.type == "expense" and tx.category_id in savers for tx in created):
        s.flush()
        lines.append(saving_progress(s, cycle))
    if extra_ids:
        set_pending(ctx, "extra_alloc", {"tx_ids": extra_ids})
        lines.append("Pemasukan tambahan ini masuk ke mana: tabungan atau jatah biasa?")
    lines.append(UNDO_HINT)
    return "\n".join(lines)


def _pos_income_lines(ctx: Ctx, txs: list[Transaction]) -> list[str]:
    s = ctx.session
    cycle = current_cycle(s)
    if not txs:
        return []
    if cycle is None:
        return ["Belum ada siklus berjalan, jadi anggaran pos belum berubah."]
    s.flush()
    budgets = cycle_snapshot(s, cycle.id)
    lines = []
    for cid in dict.fromkeys(tx.category_id for tx in txs):
        cat = s.get(Category, cid)
        lines.append(f"Anggaran {cat.name} siklus ini: {rp(budgets.get(cat.name, 0))} "
                     f"(siklus berikutnya kembali {rp(int(cat.monthly_budget))}).")
    return lines


def _after_expense(ctx: Ctx, txs: list[Transaction]) -> list[str]:
    """Baris setelah pengeluaran dicatat/diubah: status tagihan (bayar kos), ringkasan hari ini,
    dan peringatan anggaran (80%/100%/laju) untuk kategori yang tersentuh di siklus berjalan."""
    from app.finance.alerts import check_budget_alerts
    from app.finance.bills import link_payments

    s = ctx.session
    lines = link_payments(ctx, txs)
    cycle = current_cycle(s)
    st = compute_status(s, cycle, ctx.today) if cycle is not None else None
    dates = sorted({tx.tx_date for tx in txs})
    if dates and dates[-1] < ctx.today:  # catatan tanggal mundur: tampilkan total hari itu, bukan hari ini
        lines += _past_footer(ctx, st, dates)
    else:
        lines.append(_today_footer(ctx, st))
    if st is not None:
        touched = {tx.category_id for tx in txs
                   if tx.category_id is not None and tx.deleted_at is None and tx.tx_date >= cycle.start_date}
        lines += check_budget_alerts(ctx, st, touched)
        if st.lain_id in touched and st.from_saving:
            lines.append(_saving_cover_text(st))
    return lines


def debt_line(ctx: Ctx) -> str | None:
    """Satu baris utang ke tabungan (None bila tidak ada). Dipakai balasan, ringkasan pagi, awal siklus."""
    from app.finance.debt import debt

    ctx.session.flush()
    d = debt(ctx.session)
    if not d.remaining:
        return None
    cycle = current_cycle(ctx.session)
    if cycle is None:
        return f"🪣 Utang ke tabungan: {rp(d.remaining)}."
    day = setting_int(ctx.session, "expected_cycle_day", 17)
    next_start = cycle_days(cycle.start_date, ctx.today, day).next_start
    later = f"siklus mulai {tgl(next_start, False)}"
    if d.overdue and d.upcoming:
        when = f"{rp(d.overdue)} dari siklus lalu, bayar siklus ini; {rp(d.upcoming)} bayar di {later}"
    else:
        when = "dari siklus lalu, bayar siklus ini" if d.overdue else f"dibayar di {later}"
    return f"🪣 Utang ke tabungan: {rp(d.remaining)} ({when})."


def _signed_rp(amount: int) -> str:
    return ("-" if amount < 0 else "") + rp(abs(amount))


def saving_line(ctx: Ctx) -> str:
    from app.finance.debt import saving_balance

    ctx.session.flush()
    return f"💰 Saldo tabungan: {_signed_rp(saving_balance(ctx.session).total)}."


def saving_report(ctx: Ctx) -> str:
    """Jawaban "saldo tabungan": rinciannya."""
    from app.finance.debt import saving_balance

    b = saving_balance(ctx.session)
    lines = [f"💰 Saldo tabungan: {_signed_rp(b.total)}", f"• Saldo awal: {rp(b.opening)}",
             f"• Disetor: +{rp(b.deposits + b.extra)}"]
    if b.borrowed:
        lines.append(f"• Dipinjam (termasuk Lain-lain lewat anggaran): -{rp(b.borrowed)}")
    if b.repaid:
        lines.append(f"• Utang dibayar: +{rp(b.repaid)}")
    if not b.opening:
        lines.append('Sudah punya tabungan sebelumnya? Isi: "saldo tabungan awal 5jt".')
    return "\n".join(lines)


def set_saving_opening(ctx: Ctx, amount: int) -> str:
    from app.finance.debt import OPENING_KEY

    s = ctx.session
    old = setting_int(s, OPENING_KEY, 0)
    set_setting(s, OPENING_KEY, str(amount))
    log_action(ctx, "saving_opening", None, "update", {"value": old}, {"value": amount})
    return "\n".join([f"👍 Saldo awal tabungan (sebelum dicatat di bot): {rp(amount)}.", saving_line(ctx), UNDO_HINT])


def move_from_saving(ctx: Ctx, amount: int, pos: str) -> str:
    """"300rb @PINDAH @LAIN": anggaran pos itu naik siklus ini, saldo tabungan turun, dan jadi utang."""
    s = ctx.session
    cat = next((c for c in all_categories(s) if c.name == pos), None)
    if cat is None or cat.kind == "saving":
        return 'Mau dipindah ke pos mana? Makan, Kos, atau Lain-lain. Mis. "300rb @PINDAH @LAIN".'
    if current_cycle(s) is None:
        return "Belum ada siklus berjalan. Pindahan tabungan bisa dicatat setelah gaji masuk."
    return propose_transactions(ctx, [Draft("loan", amount, f"Pindah ke {cat.name}", cat.name, ctx.today)])


def money_now(s: Session, cycle: BudgetCycle, st: "Status") -> tuple[int, int, int]:
    """(pemasukan siklus, terpakai, tabungan disetor). Sama dengan kartu "Uang saat ini" di dashboard:
    tabungan tetap uang sendiri, jadi tidak mengurangi; pinjaman tanpa pos (dibayar pakai tabungan) mengurangi."""
    extra = int(s.scalar(select(func.coalesce(func.sum(Transaction.amount), 0)).where(
        Transaction.type == "income", Transaction.income_kind == "extra", Transaction.deleted_at.is_(None),
        Transaction.tx_date >= cycle.start_date)))
    loans = int(s.scalar(select(func.coalesce(func.sum(Transaction.amount), 0)).where(
        Transaction.type == "loan", Transaction.category_id.is_(None), Transaction.deleted_at.is_(None),
        Transaction.tx_date >= cycle.start_date)))
    saving = {c.id for c in st.cats if c.kind == "saving"}
    out = sum(v for cid, v in st.spent.items() if cid not in saving) + loans
    return int(cycle.income_amount or 0) + extra, out, sum(v for cid, v in st.spent.items() if cid in saving)


def money_line(ctx: Ctx, cycle: BudgetCycle, st: "Status") -> str:
    income, out, _ = money_now(ctx.session, cycle, st)
    return f"💵 Uang saat ini: {_signed_rp(income - out)} (pemasukan {rp(income)} − terpakai {rp(out)})"


def money_report(ctx: Ctx) -> str:
    """Jawaban "sisa uang bulanan berapa?": uang saat ini, sisa tiap pos, saldo tabungan, dan utang."""
    s = ctx.session
    cycle = current_cycle(s)
    if cycle is None:
        return "Belum ada siklus berjalan, jadi sisa uang belum dihitung. Catat gaji dulu: \"gaji masuk 5.729.000\"."
    st = compute_status(s, cycle, ctx.today)
    income, out, saved = money_now(s, cycle, st)
    lines = [money_line(ctx, cycle, st), f"Sisa tiap pos siklus ini ({st.days.left} hari lagi):"]
    for c in st.cats:
        if c.kind == "saving":
            lines.append(f"• {c.name}: disetor {rp(saved)} dari target {rp(cycle_target(cycle, 'ideal'))}")
        else:
            lines.append(f"• {c.name}: sisa {_left_text(st.budget.get(c.id, 0) - st.spent.get(c.id, 0))} "
                         f"(terpakai {rp(st.spent.get(c.id, 0))} dari {rp(st.budget.get(c.id, 0))})")
    lines.append(saving_line(ctx))
    owed = debt_line(ctx)
    if owed:
        lines.append(owed)
    return "\n".join(lines)


def debt_report(ctx: Ctx) -> str:
    """Jawaban "utang": sisa dan dipakai untuk apa."""
    from app.finance.debt import debt

    d = debt(ctx.session)
    if not d.remaining:
        return "Nggak ada utang ke tabungan. 👍"
    lines = [debt_line(ctx) or ""]
    lines += [f"• {e.description}: {rp(e.remaining)}" + (f" (dari {rp(e.amount)})" if e.remaining < e.amount else "")
              for e in d.open_entries[:10]]
    if len(d.open_entries) > 10:
        lines.append(f"…dan {len(d.open_entries) - 10} lagi.")
    lines.append('Bayar: "bayar utang 100rb" atau "lunasi utang".')
    return "\n".join(lines)


def mark_as_loan(ctx: Ctx, target: str) -> str:
    """Catatan pengeluaran yang sudah ada ternyata dibayar pakai tabungan: ubah jadi utang (bisa di-undo)."""
    s = ctx.session
    tx = find_transaction(s, target, ctx.today)
    if tx is None or tx.type != "expense":
        return f'Hmm, nggak nemu pengeluaran "{target}" dalam 30 hari terakhir. Sebut namanya lagi ya.'
    before = tx_snapshot(tx)
    tx.type, tx.category_id = "loan", None
    s.flush()
    log_action(ctx, "transaction", tx.id, "update", before, tx_snapshot(tx))
    return "\n".join([f"✏️ {tx.description} {rp(int(tx.amount))} sekarang dibayar pakai tabungan.",
                      debt_line(ctx) or "", saving_line(ctx), UNDO_HINT])


def _saving_cover_text(st: "Status") -> str:
    left = cycle_target(st.cycle, "ideal") - st.from_saving
    return (f"🪣 {LAIN} lewat {rp(st.from_saving)} siklus ini → diambil dari tabungan "
            f"(sisa tabungan siklus ini {rp(left)}). Ini jadi utang yang dibayar siklus depan.")


def _past_footer(ctx: Ctx, st: "Status | None", dates: list[date]) -> list[str]:
    """Total per tanggal lampau yang tersentuh, plus pemberitahuan bila tanggalnya sebelum siklus ini."""
    s = ctx.session
    lines = []
    for day in dates[:3]:
        rows = s.execute(
            select(Transaction.category_id, func.sum(Transaction.amount))
            .join(Category, Transaction.category_id == Category.id)
            .where(_live_expense(), Transaction.tx_date == day, Category.kind == "variable")
            .group_by(Transaction.category_id)
        ).all()
        line = f"📅 Total {tgl(day)}: {rp(sum(int(total) for _, total in rows))}"
        if st is not None and st.makan_id is not None:
            meals = sum(int(total) for cid, total in rows if cid == st.makan_id)
            line += f" | Sisa jatah makan hari itu: {_left_text(st.day_allowance - meals)}"
        lines.append(line)
    if st is not None and dates[0] < st.cycle.start_date:
        lines.append(f"ℹ️ Tanggal sebelum {tgl(st.cycle.start_date)} masuk siklus sebelumnya, "
                     "jadi nggak mengurangi anggaran siklus ini.")
    return lines


def _today_footer(ctx: Ctx, st: "Status | None" = None) -> str:
    s, today = ctx.session, ctx.today
    spent_today = s.scalar(
        select(func.coalesce(func.sum(Transaction.amount), 0))
        .join(Category, Transaction.category_id == Category.id)
        .where(_live_expense(), Transaction.tx_date == today, Category.kind == "variable")
    )
    parts = [f"Pengeluaran hari ini: {rp(spent_today)}"]
    if st is None:
        cycle = current_cycle(s)
        st = compute_status(s, cycle, today) if cycle is not None else None
    if st is not None:
        parts.append(f"Sisa jatah makan hari ini: {_left_text(st.day_allowance - st.day_spent)}")
    return " | ".join(parts)


# --- siklus -----------------------------------------------------------------------


def current_cycle(session: Session) -> BudgetCycle | None:
    return session.scalar(
        select(BudgetCycle).where(BudgetCycle.end_date.is_(None)).order_by(BudgetCycle.id.desc())
    )


def start_new_cycle(ctx: Ctx, start: date, income_amount: int) -> str:
    s = ctx.session
    open_cycle = current_cycle(s)
    if open_cycle is not None and open_cycle.start_date >= start:
        return f"ℹ️ Siklus yang mulai {tgl(open_cycle.start_date)} masih berjalan, jadi nggak bikin siklus baru."
    closed_note = ""
    if open_cycle is not None:
        open_cycle.end_date = start - timedelta(days=1)
        log_action(ctx, "cycle", open_cycle.id, "update", {"end_date": None},
                   {"end_date": open_cycle.end_date.isoformat()})
        s.flush()  # tutup dulu: hanya boleh ada satu siklus berjalan
        closed_note = f"Siklus lalu ditutup ({tgl(open_cycle.start_date, False)} – {tgl(open_cycle.end_date, False)})."
    saving = next((int(c.monthly_budget) for c in all_categories(s) if c.name == SAVING), 2_000_000)
    cycle = BudgetCycle(start_date=start, income_amount=income_amount,
                        savings_target_min=saving, savings_target_ideal=saving)
    s.add(cycle)
    s.flush()
    log_action(ctx, "cycle", cycle.id, "create", None, {"start_date": start.isoformat()})
    for c in all_categories(s):
        s.add(CycleBudget(cycle_id=cycle.id, category_id=c.id, amount=c.monthly_budget))
    s.flush()

    st = compute_status(s, cycle, ctx.today)
    days = st.days
    lines = [
        f"🔄 Siklus baru: {tgl(start)} – {tgl(days.next_start - timedelta(days=1))} ({days.total} hari).",
        f"Jatah makan: {rp(st.day_allowance)}/hari. {LAIN} fleksibel (tanpa jatah harian).",
        "Pos: " + _plan_text(s),
        f"Tip: transfer tabungan {rp(saving)} dulu (minimal {rp(min(SAVING_MIN, saving))}), "
        f"lalu catat \"nabung {_short_jt(saving)}\".",
    ]
    from app.finance.bills import bill_lines

    # Pengingat H-3 kos (tgl 17 = awal siklus) digabung ke pesan awal siklus.
    lines += bill_lines(s, ctx.today, until=days.next_start)
    owed = debt_line(ctx)
    if owed:
        lines.append(owed + ' Cicil kapan bisa: "bayar utang 100rb".')
    if closed_note:
        lines.insert(0, closed_note)
    return "\n".join(lines)


SAVING_MIN = 1_000_000  # batas ambang tabungan sebulan (keputusan pengguna 17 Des); idealnya anggaran pos (2 juta)


def cycle_target(cycle: BudgetCycle, which: str) -> int:
    ideal = cycle.savings_target_ideal
    ideal = int(ideal if ideal is not None else 2_000_000)
    return min(SAVING_MIN, ideal) if which == "min" else ideal


def saved_this_cycle(s: Session, cycle: BudgetCycle) -> int:
    """Setoran ke pos Tabungan di siklus itu."""
    q = select(func.coalesce(func.sum(Transaction.amount), 0)).join(Category, Transaction.category_id == Category.id).where(
        _live_expense(), Category.kind == "saving", Transaction.tx_date >= cycle.start_date)
    if cycle.end_date is not None:
        q = q.where(Transaction.tx_date <= cycle.end_date)
    return int(s.scalar(q))


def saving_progress(s: Session, cycle: BudgetCycle) -> str:
    saved, lo, hi = saved_this_cycle(s, cycle), cycle_target(cycle, "min"), cycle_target(cycle, "ideal")
    mark = "🌟 ideal tercapai" if saved >= hi else "✅ aman, di atas minimal" if saved >= lo else "⚠️ belum mencapai minimal"
    return f"Setoran bulan ini {rp(saved)} (minimal {rp(lo)}, ideal {rp(hi)}): {mark}"


def _plan_text(s: Session) -> str:
    return " · ".join(f"{c.name} {rp(int(c.monthly_budget))}" for c in all_categories(s))


def _short_jt(amount: int) -> str:
    """2000000 -> "2jt", 1800000 -> "1,8jt" (format yang dipahami parser)."""
    return f"{amount / 1_000_000:g}".replace(".", ",") + "jt"


@dataclass
class Status:
    cycle: BudgetCycle
    days: CycleDays
    cats: list[Category]
    budget: dict[int, int]
    spent: dict[int, int]
    spent_today: dict[int, int]
    extra_spend: int = 0
    flex_ids: set[int] = field(default_factory=set)
    makan_id: int | None = None
    lain_id: int | None = None
    daily_limit: int = 50_000  # jatah makan per hari (angka tetap); Lain-lain fleksibel, tanpa jatah harian

    @property
    def flex_budget(self) -> int:
        return sum(self.budget.get(i, 0) for i in self.flex_ids) + self.extra_spend

    def _over_lain(self, spent: int) -> int:
        if self.lain_id is None:
            return 0
        return max(0, spent - self.budget.get(self.lain_id, 0) - self.extra_spend)

    @property
    def from_saving(self) -> int:
        """Kelebihan Lain-lain di atas anggarannya: ditutup dari tabungan."""
        return self._over_lain(self.spent.get(self.lain_id, 0))

    @property
    def from_saving_today(self) -> int:
        before = self.spent.get(self.lain_id, 0) - self.spent_today.get(self.lain_id, 0)
        return self.from_saving - self._over_lain(before)

    @property
    def flex_spent(self) -> int:
        """Pengeluaran yang membebani anggaran fleksibel (tanpa bagian yang ditutup tabungan)."""
        return sum(self.spent.get(i, 0) for i in self.flex_ids) - self.from_saving

    @property
    def day_allowance(self) -> int:
        return self.daily_limit

    @property
    def day_spent(self) -> int:
        """Yang membebani jatah hari ini: hanya makan."""
        return self.spent_today.get(self.makan_id, 0) if self.makan_id else 0

    @property
    def makan_budget(self) -> int:
        return self.budget.get(self.makan_id, 0) if self.makan_id else 0


def _live_expense() -> Any:
    return (Transaction.type == "expense") & Transaction.deleted_at.is_(None)


def compute_status(s: Session, cycle: BudgetCycle, today: date) -> Status:
    cycle_day = setting_int(s, "expected_cycle_day", 17)
    days = cycle_days(cycle.start_date, today, cycle_day)
    cats = all_categories(s)
    budget = {
        r.category_id: int(r.amount)
        for r in s.scalars(select(CycleBudget).where(CycleBudget.cycle_id == cycle.id))
    }
    for cid, amount in pos_income(s, cycle).items():
        budget[cid] = budget.get(cid, 0) + amount
    in_cycle = Transaction.tx_date >= cycle.start_date
    if cycle.end_date is not None:
        in_cycle = in_cycle & (Transaction.tx_date <= cycle.end_date)
    rows = s.execute(
        select(
            Transaction.category_id,
            func.sum(Transaction.amount),
            func.sum(case((Transaction.tx_date == today, Transaction.amount), else_=0)),
        )
        .where(_live_expense(), in_cycle)
        .group_by(Transaction.category_id)
    ).all()
    spent = {r[0]: int(r[1]) for r in rows if r[0] is not None}
    spent_today = {r[0]: int(r[2]) for r in rows if r[0] is not None}
    extra_spend = s.scalar(
        select(func.coalesce(func.sum(Transaction.amount), 0)).where(
            Transaction.type == "income", Transaction.deleted_at.is_(None),
            Transaction.extra_alloc == "spend", in_cycle,
        )
    )
    return Status(
        cycle=cycle, days=days, cats=cats, budget=budget, spent=spent, spent_today=spent_today,
        extra_spend=int(extra_spend), flex_ids={c.id for c in cats if c.in_daily_allowance},
        makan_id=next((c.id for c in cats if c.name == MAKAN), None),
        lain_id=next((c.id for c in cats if c.name == LAIN), None),
        daily_limit=setting_int(s, DAILY_KEY, DAILY_DEFAULT),
    )


def _left_text(amount: float) -> str:
    return rp_round(amount) if amount >= 0 else f"lebih {rp_round(-amount)}"


def budget_status(ctx: Ctx, category: str | None = None) -> str:
    from app.finance.bills import bill_lines

    s = ctx.session
    cycle = current_cycle(s)
    if cycle is None:
        cat = resolve_category(s, category) if category else None
        bills = bill_lines(s, ctx.today, category_id=cat.id if cat else None)
        day = setting_int(s, "expected_cycle_day", 17)
        year, month = ctx.today.year, ctx.today.month
        if ctx.today.day > day:
            year, month = (year + 1, 1) if month == 12 else (year, month + 1)
        base = rp(setting_int(s, "base_income", 5_729_000)).replace("Rp", "")
        note = (f"Belum ada siklus berjalan. Siklus mulai saat gaji masuk (sekitar {tgl(date(year, month, day))}): "
                f'kirim "gaji masuk {base}", lalu jawab "ya".\nRencana pos: {_plan_text(s)}')
        return "\n".join([note, *bills]) if cat is not None and bills else note
    st = compute_status(s, cycle, ctx.today)
    d = st.days
    lines = [
        f"📊 Siklus {tgl(d.start, False)} – {tgl(d.next_start - timedelta(days=1), False)} · "
        f"hari ke-{d.day_no}/{d.total} (sisa {d.left} hari)"
    ]
    if d.overdue:
        lines.append(f"⚠️ Sudah lewat perkiraan siklus baru ({tgl(d.next_start)}). Gaji sudah masuk?")

    cat = resolve_category(s, category) if category else None
    if cat is not None and cat.kind == "saving":  # tabungan bukan "terpakai": jawab saldo dan setoran
        return f"{saving_report(ctx)}\n{saving_progress(s, cycle)}"
    if cat is not None:
        b, sp = st.budget.get(cat.id, 0), st.spent.get(cat.id, 0)
        lines.append(f"{cat.name}: terpakai {rp(sp)} dari {rp(b)} ({pct(sp, b)}), sisa {_left_text(b - sp)}")
        if cat.id == st.makan_id:
            lines.append(f"Jatah hari ini {rp(st.day_allowance)} · terpakai {rp(st.day_spent)} · "
                         f"sisa {_left_text(st.day_allowance - st.day_spent)}")
        if cat.id == st.lain_id and st.from_saving:
            lines.append(_saving_cover_text(st))
        lines += bill_lines(s, ctx.today, category_id=cat.id)
        return "\n".join(lines)

    lines.append(money_line(ctx, cycle, st))
    owed = debt_line(ctx)
    if owed:
        lines.append(owed)
    lines.append(f"🍚 Jatah makan hari ini: {rp(st.day_allowance)} · terpakai {rp(st.day_spent)} · "
                 f"sisa {_left_text(st.day_allowance - st.day_spent)}")
    lines.append(f"Sisa anggaran fleksibel: {_left_text(st.flex_budget - st.flex_spent)} dari {rp(st.flex_budget)}")
    lines.append("Per kategori (terpakai / anggaran):")
    for c in st.cats:
        if c.kind != "variable":
            continue
        b, sp = st.budget.get(c.id, 0), st.spent.get(c.id, 0)
        if b or sp:
            flag = " ⚠️" if b and sp >= 0.8 * b else ""
            lines.append(f"• {c.name}: {rp(sp)} / {rp(b)} ({pct(sp, b)}){flag}")
    if st.from_saving:
        lines.append(_saving_cover_text(st))
    by_name = {c.name: c for c in st.cats}
    kos, tab = by_name.get("Kos & Tempat Tinggal"), by_name.get("Tabungan")
    extras = []
    if kos:
        extras.append(f"🏠 Kos {rp(st.spent.get(kos.id, 0))}/{rp(st.budget.get(kos.id, 0))}")
    if tab:
        extras.append(f"💰 Tabungan {rp(st.spent.get(tab.id, 0))} (target {rp(cycle_target(cycle, 'ideal'))})")
    if extras:
        lines.append(" · ".join(extras))
    lines += bill_lines(s, ctx.today)
    return "\n".join(lines)


# --- ringkasan pengeluaran --------------------------------------------------------

PERIODS = ["today", "yesterday", "this_week", "last_7_days", "this_cycle", "last_cycle", "this_month"]


def _period_range(ctx: Ctx, period: str) -> tuple[date, date, str] | str:
    today = ctx.today
    if period == "today":
        return today, today, f"Hari ini ({tgl(today)})"
    if period == "yesterday":
        y = today - timedelta(days=1)
        return y, y, f"Kemarin ({tgl(y)})"
    if period == "this_week":
        start = today - timedelta(days=today.weekday())
        return start, today, f"Minggu ini ({tgl(start, False)} – hari ini)"
    if period == "last_7_days":
        start = today - timedelta(days=6)
        return start, today, f"7 hari terakhir ({tgl(start, False)} – hari ini)"
    if period == "last_cycle":
        cyc = last_closed_cycle(ctx.session)
        if cyc is None:
            return "Belum ada siklus yang sudah selesai."
        return cyc.start_date, cyc.end_date, f"Siklus lalu ({tgl(cyc.start_date, False)} – {tgl(cyc.end_date, False)})"
    if period == "this_cycle":
        cyc = current_cycle(ctx.session)
        if cyc is not None:
            return cyc.start_date, today, f"Siklus ini ({tgl(cyc.start_date, False)} – hari ini)"
        start = today.replace(day=1)
        return start, today, f"Bulan ini ({tgl(start, False)} – hari ini; belum ada siklus)"
    start = today.replace(day=1)  # this_month
    return start, today, f"Bulan ini ({tgl(start, False)} – hari ini)"


def spending_summary(ctx: Ctx, period: str = "this_cycle", group_by: str = "category") -> str:
    rng = _period_range(ctx, period if period in PERIODS else "this_cycle")
    if isinstance(rng, str):
        return rng
    start, end, label = rng
    s = ctx.session
    in_range = (Transaction.tx_date >= start) & (Transaction.tx_date <= end)
    variable, others = spending_by_category(s, start, end)
    total = sum(a for _, a in variable)
    if not variable and not others:
        return f"Belum ada pengeluaran — {label}."
    if period == "last_cycle" and group_by != "top_items":
        return _last_cycle_report(s, label, variable, others, total)
    lines = [f"📊 {label}: pengeluaran {rp(total)}"]
    if group_by == "top_items":
        top = s.execute(
            select(Transaction.description, Transaction.amount, Transaction.tx_date)
            .join(Category, Transaction.category_id == Category.id)
            .where(_live_expense(), in_range, Category.kind == "variable")
            .order_by(Transaction.amount.desc(), Transaction.id.desc())
            .limit(5)
        ).all()
        lines.append("5 pengeluaran terbesar:")
        lines += [f"{i}. {d or '-'}: {rp(a)} ({tgl(t, False)})" for i, (d, a, t) in enumerate(top, 1)]
    else:
        lines += [f"{i}. {n}: {rp(a)} ({pct(a, total)})" for i, (n, a) in enumerate(variable, 1)]
    if others:
        lines.append("Di luar itu: " + ", ".join(f"{n} {rp(a)}" for n, a in others))
    return "\n".join(lines)


def spending_by_category(s: Session, start: date, end: date) -> tuple[list[tuple[str, int]], list[tuple[str, int]]]:
    """Pengeluaran hidup per kategori dalam rentang: (variabel, lainnya), terbesar dulu."""
    rows = s.execute(
        select(Category.name, Category.kind, func.sum(Transaction.amount))
        .join(Category, Transaction.category_id == Category.id)
        .where(_live_expense(), Transaction.tx_date >= start, Transaction.tx_date <= end)
        .group_by(Category.name, Category.kind)
        .order_by(func.sum(Transaction.amount).desc(), Category.name)
    ).all()
    variable = [(n, int(a)) for n, k, a in rows if k == "variable"]
    others = [(n, int(a)) for n, k, a in rows if k != "variable"]
    return variable, others


def cycle_report(s: Session, cyc: BudgetCycle, end: date, label: str) -> str:
    """Laporan satu siklus (tanggal mulai s.d. `end`) dibanding snapshot anggaran siklus itu."""
    variable, others = spending_by_category(s, cyc.start_date, end)
    return _last_cycle_report(s, label, variable, others, sum(a for _, a in variable), cyc)


def pos_income(s: Session, cycle: BudgetCycle) -> dict[int, int]:
    """Pemasukan tambahan yang diarahkan ke satu pos ("dapet 200rb @MKNMM"): menambah anggaran pos itu
    HANYA di siklus tersebut. Dihitung dari transaksi, jadi undo/hapus langsung berlaku."""
    q = select(Transaction.category_id, func.sum(Transaction.amount)).where(
        # pemasukan ke pos ('pos') ATAU tabungan yang dipindah ke pos itu ('loan' berkategori)
        ((Transaction.type == "income") & (Transaction.extra_alloc == "pos")) | (Transaction.type == "loan"),
        Transaction.deleted_at.is_(None),
        Transaction.category_id.is_not(None), Transaction.tx_date >= cycle.start_date,
    )
    if cycle.end_date is not None:
        q = q.where(Transaction.tx_date <= cycle.end_date)
    return {cid: int(a) for cid, a in s.execute(q.group_by(Transaction.category_id))}


def cycle_snapshot(s: Session, cycle_id: int) -> dict[str, int]:
    """Anggaran per kategori (nama -> nominal) SAAT siklus itu berjalan (tabel cycle_budgets),
    bukan anggaran sekarang: perbandingan siklus lalu tetap valid walau anggaran diubah."""
    rows = s.execute(
        select(Category.name, CycleBudget.amount)
        .join(Category, CycleBudget.category_id == Category.id)
        .where(CycleBudget.cycle_id == cycle_id)
    ).all()
    snap = {n: int(a) for n, a in rows}
    for cid, amount in pos_income(s, s.get(BudgetCycle, cycle_id)).items():
        name = s.get(Category, cid).name
        snap[name] = snap.get(name, 0) + amount
    return snap


def last_closed_cycle(s: Session) -> BudgetCycle | None:
    return s.scalar(
        select(BudgetCycle).where(BudgetCycle.end_date.is_not(None)).order_by(BudgetCycle.start_date.desc())
    )


def _last_cycle_report(s: Session, label: str, variable: list[tuple[str, int]], others: list[tuple[str, int]],
                       total: int, cyc: BudgetCycle | None = None) -> str:
    cyc = cyc if cyc is not None else last_closed_cycle(s)
    snap = cycle_snapshot(s, cyc.id) if cyc is not None else {}
    kinds = {c.name: c.kind for c in all_categories(s)}
    var_budget = sum(a for n, a in snap.items() if kinds.get(n) == "variable")
    head = f"📊 {label}: pengeluaran {rp(total)}"
    if var_budget:
        head += f" dari anggaran {rp(var_budget)} ({pct(total, var_budget)})"
    lines = [head]
    for i, (n, a) in enumerate(variable, 1):
        b = snap.get(n)
        tail = f" · anggaran {rp(b)} ({pct(a, b)}){' ⚠️' if a > b else ''}" if b else ""
        lines.append(f"{i}. {n}: {rp(a)} ({pct(a, total)}){tail}")
    if others:
        lines.append("Di luar itu: " + ", ".join(f"{n} {rp(a)}" for n, a in others))
    if cyc is not None:
        saved = dict(others).get(SAVING, 0)
        extra_spend = int(s.scalar(select(func.coalesce(func.sum(Transaction.amount), 0)).where(
            Transaction.type == "income", Transaction.deleted_at.is_(None), Transaction.extra_alloc == "spend",
            Transaction.tx_date >= cyc.start_date, Transaction.tx_date <= (cyc.end_date or date.max),
        )))
        cover = max(0, dict(variable).get(LAIN, 0) - snap.get(LAIN, 0) - extra_spend) if LAIN in snap else 0
        net = saved - cover
        lo, hi = cycle_target(cyc, "min"), cycle_target(cyc, "ideal")
        if lo == hi:
            target = f"target {rp(hi)}"
            mark = "✅ tercapai" if net >= hi else "❌ belum tercapai"
        else:
            target = f"target min {rp(lo)}, ideal {rp(hi)}"
            mark = "✅ ideal tercapai" if net >= hi else "✅ minimal tercapai" if net >= lo else "❌ di bawah minimal"
        used = f", dipakai nutup {LAIN} {rp(cover)} → bersih {rp(net)}" if cover else ""
        lines.append(f"💰 Tabungan {rp(saved)}{used} ({target}): {mark}")
    return "\n".join(lines)


# --- edit & hapus -----------------------------------------------------------------

_STOP = {
    "yang", "yg", "tadi", "td", "salah", "kemarin", "kemaren", "hari", "ini", "itu", "buat", "untuk",
    "harusnya", "seharusnya", "transaksi", "catatan", "terakhir", "last", "barusan", "aku", "nya",
}
_LAST = {"", "terakhir", "last", "yang terakhir", "barusan", "tadi", "yang tadi"}


def find_transaction(s: Session, target: str | None, today: date) -> Transaction | None:
    base = (
        select(Transaction)
        .where(Transaction.deleted_at.is_(None), Transaction.tx_date >= today - timedelta(days=30))
        .order_by(Transaction.created_at.desc(), Transaction.id.desc())
    )
    t = normalize(target or "")
    if t in _LAST:
        return s.scalar(base.limit(1))
    words = [w for w in re.findall(r"\w+", t) if len(w) >= 2 and w not in _STOP]
    if not words:
        return s.scalar(base.limit(1))
    hit = s.scalar(base.where(*[Transaction.description.icontains(w, autoescape=True) for w in words]).limit(1))
    if hit:  # semua kata cocok
        return hit
    for w in words:  # salah satu kata
        hit = s.scalar(base.where(Transaction.description.icontains(w, autoescape=True)).limit(1))
        if hit:
            return hit
    cat = resolve_category(s, t)
    if cat is not None:
        return s.scalar(base.where(Transaction.category_id == cat.id).limit(1))
    return None


@dataclass
class Changes:
    amount: int | None = None
    category: str | None = None
    description: str | None = None
    tx_date: date | None = None
    delete: bool = False

    def to_json(self) -> dict[str, Any]:
        d = asdict(self)
        d["tx_date"] = self.tx_date.isoformat() if self.tx_date else None
        return d

    @classmethod
    def from_json(cls, d: dict[str, Any]) -> "Changes":
        return cls(**{**d, "tx_date": date.fromisoformat(d["tx_date"]) if d.get("tx_date") else None})

    def empty(self) -> bool:
        return not (self.amount or self.category or self.description or self.tx_date or self.delete)


def _cat_name(s: Session, cat_id: int | None) -> str:
    if cat_id is None:
        return "-"
    c = s.get(Category, cat_id)
    return c.name if c else "-"


def edit_transaction(ctx: Ctx, target: str | None, ch: Changes, confirmed: bool = False,
                     tx_id: int | None = None) -> str:
    s = ctx.session
    tx = s.get(Transaction, tx_id) if tx_id else find_transaction(s, target, ctx.today)
    if tx is None or tx.deleted_at is not None:
        return f'Hmm, nggak nemu transaksi "{target}" dalam 30 hari terakhir. Sebut namanya lagi ya.'
    if ch.empty():
        return f'Mau diubah jadi apa? Mis. "yang {(tx.description or "itu").lower()} harusnya 15rb".'
    threshold = setting_int(s, "big_amount_threshold", 5_000_000)
    if ch.amount and ch.amount > threshold and not confirmed:
        set_pending(ctx, "big_edit", {"tx_id": tx.id, "changes": ch.to_json()})
        return f"⚠️ {tx.description}: {rp(int(tx.amount))} → {rp(ch.amount)} (di atas {rp(threshold)}). Yakin? (ya/batal)"

    before = tx_snapshot(tx)
    label = f"{tx.description} ({tgl(tx.tx_date)})"
    if ch.delete:
        tx.deleted_at = ctx.now
        s.flush()
        log_action(ctx, "transaction", tx.id, "update", before, tx_snapshot(tx))
        return f"🗑️ Dihapus: {tx.description} {rp(int(tx.amount))} ({tgl(tx.tx_date)}).\n{UNDO_HINT}"
    out = []
    if ch.amount and ch.amount != int(tx.amount):
        out.append(f"nominal {rp(int(tx.amount))} → {rp(ch.amount)}")
        tx.amount = ch.amount
    if ch.category and tx.type == "expense":
        cat = resolve_category(s, ch.category)
        if cat is None:
            return f'Kategori "{ch.category}" nggak ada.'
        if cat.id != tx.category_id:
            out.append(f"kategori {_cat_name(s, tx.category_id)} → {cat.name}")
            tx.category_id = cat.id
    if ch.description and ch.description != tx.description:
        out.append(f'nama "{tx.description}" → "{ch.description}"')
        tx.description = ch.description
    if ch.tx_date and ch.tx_date != tx.tx_date:
        out.append(f"tanggal {tgl(tx.tx_date)} → {tgl(ch.tx_date)}")
        tx.tx_date = ch.tx_date
    if not out:
        return f"{label} sudah begitu, nggak ada yang berubah."
    s.flush()
    log_action(ctx, "transaction", tx.id, "update", before, tx_snapshot(tx))
    lines = [f"✏️ Diubah: {label}"] + [f"• {o}" for o in out]
    if tx.type == "expense":
        lines += _after_expense(ctx, [tx])
    else:
        lines.append(_today_footer(ctx))
    lines.append(UNDO_HINT)
    return "\n".join(lines)


# --- anggaran ---------------------------------------------------------------------


def set_budget(ctx: Ctx, category: str, amount: int) -> str:
    s = ctx.session
    cat = resolve_category(s, category)
    if cat is None:
        names = ", ".join(c.name for c in all_categories(s))
        return f'Kategori "{category}" nggak ada. Pilihan: {names}.'
    old = int(cat.monthly_budget)
    cat.monthly_budget = amount
    log_action(ctx, "category", cat.id, "update", {"monthly_budget": old}, {"monthly_budget": amount})
    cycle = current_cycle(s)
    if cycle is not None:
        cb = s.get(CycleBudget, (cycle.id, cat.id))
        key = {"cycle_id": cycle.id, "category_id": cat.id}
        if cb is None:
            s.add(CycleBudget(cycle_id=cycle.id, category_id=cat.id, amount=amount))
            log_action(ctx, "cycle_budget", None, "create", None, {**key, "amount": amount})
        else:
            log_action(ctx, "cycle_budget", None, "update", {**key, "amount": int(cb.amount)},
                       {**key, "amount": amount})
            cb.amount = amount
        if cat.kind == "saving":
            _set_cycle_target(ctx, cycle, amount)
    s.flush()
    total = int(s.scalar(select(func.sum(Category.monthly_budget))) or 0)
    base_income = setting_int(s, "base_income", 5_729_000)
    scope = "siklus ini dan berikutnya" if cycle else "mulai siklus berikutnya"
    lines = [f"🎯 Anggaran {cat.name}: {rp(old)} → {rp(amount)} ({scope})."]
    note = f"Total semua anggaran: {rp(total)} (pemasukan dasar {rp(base_income)})"
    if total > base_income:
        note += f" ⚠️ lebih {rp(total - base_income)}"
    lines += [note, UNDO_HINT]
    return "\n".join(lines)


def _set_cycle_budget(ctx: Ctx, cycle: BudgetCycle, cat: Category, amount: int) -> None:
    """Ubah anggaran pos untuk siklus itu saja (anggaran bulanan kategori tidak disentuh), bisa di-undo."""
    s = ctx.session
    cb = s.get(CycleBudget, (cycle.id, cat.id))
    key = {"cycle_id": cycle.id, "category_id": cat.id}
    if cb is None:
        s.add(CycleBudget(cycle_id=cycle.id, category_id=cat.id, amount=amount))
        log_action(ctx, "cycle_budget", None, "create", None, {**key, "amount": amount})
        return
    log_action(ctx, "cycle_budget", None, "update", {**key, "amount": int(cb.amount)}, {**key, "amount": amount})
    cb.amount = amount


def _set_cycle_target(ctx: Ctx, cycle: BudgetCycle, amount: int) -> None:
    before = {"min": cycle_target(cycle, "min"), "ideal": cycle_target(cycle, "ideal")}
    cycle.savings_target_min = cycle.savings_target_ideal = amount
    log_action(ctx, "cycle_target", cycle.id, "update", before, {"min": amount, "ideal": amount})


def set_saving_target(ctx: Ctx, amount: int, pos: str | None = None) -> str:
    """"target tabungan 1,5jt": berlaku siklus ini saja. Selisihnya pindah ke (atau diambil dari) satu pos,
    bawaan Lain-lain, supaya jumlah semua pos tetap sama."""
    s = ctx.session
    cycle = current_cycle(s)
    if cycle is None:
        return "Belum ada siklus berjalan. Target tabungan bisa diubah setelah gaji dicatat."
    cats = {c.name: c for c in all_categories(s)}
    saving = next(c for c in cats.values() if c.kind == "saving")
    other = cats.get(pos or "") or cats[LAIN]
    if other.id == saving.id:
        other = cats[LAIN]
    snap = {cb.category_id: int(cb.amount) for cb in s.scalars(
        select(CycleBudget).where(CycleBudget.cycle_id == cycle.id))}
    old = cycle_target(cycle, "ideal")
    moved = old - amount
    if moved == 0:
        return f"Target tabungan siklus ini memang sudah {rp(amount)}."
    new_other = snap.get(other.id, 0) + moved
    if new_other < 0:
        return (f"Nggak bisa: {other.name} siklus ini cuma {rp(snap.get(other.id, 0))}, "
                f"kurang untuk menambah target {rp(-moved)}.")
    _set_cycle_target(ctx, cycle, amount)
    _set_cycle_budget(ctx, cycle, saving, amount)
    _set_cycle_budget(ctx, cycle, other, new_other)
    s.flush()
    verb = "pindah ke" if moved > 0 else "diambil dari"
    return "\n".join([
        f"🎯 Target tabungan siklus ini: {rp(old)} → {rp(amount)}.",
        f"{rp(abs(moved))} {verb} {other.name} (sekarang {rp(new_other)}).",
        f"Siklus berikutnya kembali {rp(int(saving.monthly_budget))}.",
        UNDO_HINT,
    ])


DAILY_KEY, DAILY_DEFAULT = "daily_allowance", 50_000  # jatah makan per hari (keputusan pengguna 17 Des)


def set_daily_allowance(ctx: Ctx, amount: int) -> str:
    s = ctx.session
    old = setting_int(s, DAILY_KEY, DAILY_DEFAULT)
    set_setting(s, DAILY_KEY, str(amount))
    log_action(ctx, "daily_allowance", None, "update", {"value": old}, {"value": amount})
    return "\n".join([f"🍚 Jatah makan harian: {rp(old)} → {rp(amount)}.", UNDO_HINT])


# --- pemasukan tambahan -----------------------------------------------------------

_ALLOC = {
    "saving": {"tabungan", "nabung", "tabung", "ke tabungan", "saving", "cadangan", "ke cadangan", "dana darurat"},
    "spend": {"jatah", "jatah biasa", "biasa", "pakai", "dipakai", "belanja", "spend", "ke jatah biasa",
              "lain lain", "lainnya"},
}


def parse_alloc(text: str) -> str | None:
    t = normalize(text)
    for key, words in _ALLOC.items():
        if t in words:
            return key
    return None


def set_extra_alloc(ctx: Ctx, tx_ids: list[int], alloc: str) -> str:
    label = {"saving": "tabungan", "spend": "jatah biasa (menambah jatah fleksibel)"}[alloc]
    for tx_id in tx_ids:
        tx = ctx.session.get(Transaction, tx_id)
        if tx is None or tx.deleted_at is not None:
            continue
        before = tx_snapshot(tx)
        tx.extra_alloc = alloc
        ctx.session.flush()
        log_action(ctx, "transaction", tx.id, "update", before, tx_snapshot(tx))
    extra = "\n" + saving_line(ctx) if alloc == "saving" else ""
    return f"👍 Pemasukan tambahan masuk ke {label}.{extra}\n{UNDO_HINT}"


# --- undo -------------------------------------------------------------------------


def undo_last(ctx: Ctx) -> str:
    s = ctx.session
    last = s.scalar(select(ActionLog).where(ActionLog.undone_at.is_(None)).order_by(ActionLog.id.desc()))
    if last is None:
        return "Nggak ada yang bisa di-undo."
    group_filter = (
        ActionLog.source_msg_id == last.source_msg_id if last.source_msg_id is not None
        else ActionLog.id == last.id
    )
    group = list(s.scalars(
        select(ActionLog).where(ActionLog.undone_at.is_(None), group_filter).order_by(ActionLog.id.desc())
    ))
    lines: list[str] = []
    for a in group:
        line = _revert(s, a, ctx.now)
        a.undone_at = ctx.now
        s.flush()
        if line:
            lines.append(line)
    clear_pending(ctx)
    lines = list(dict.fromkeys(lines))  # tugas berulang: satu baris per seri
    shown = lines[:MAX_UNDO_LINES]
    if len(lines) > len(shown):
        shown.append(f"…dan {len(lines) - len(shown)} lagi")
    return "\n".join(["↩️ Dibatalkan:", *shown])


def _revert(s: Session, a: ActionLog, now: datetime) -> str | None:
    before = a.before_json or {}
    if a.entity == "task":
        from app.tasks.service import revert_task  # impor lambat: tasks.service memakai modul ini

        return revert_task(s, a)
    if a.entity == "task_attachment":
        name = (a.after_json or {}).get("file_name", "berkas")
        s.execute(delete(TaskAttachment).where(TaskAttachment.id == a.entity_id))
        return f"• Lampiran dilepas: {name}"
    if a.entity in ("job_listing", "job_profile"):
        from app.jobs.service import revert_job  # impor lambat: jobs.service memakai modul ini

        return revert_job(s, a)
    if a.entity == "saving_opening":
        from app.finance.debt import OPENING_KEY

        set_setting(s, OPENING_KEY, str(before["value"]))
        return f"• Saldo awal tabungan kembali {rp(before['value'])}"
    if a.entity == "daily_allowance":
        set_setting(s, DAILY_KEY, str(before["value"]))
        return f"• Jatah makan harian kembali {rp(before['value'])}"
    if a.entity == "cycle_target":
        cycle = s.get(BudgetCycle, a.entity_id)
        if cycle is None:
            return None
        cycle.savings_target_min, cycle.savings_target_ideal = before["min"], before["ideal"]
        return f"• Target tabungan kembali {rp(before['ideal'])}"
    if a.entity == "transaction":
        tx = s.get(Transaction, a.entity_id)
        if tx is None:
            return None
        if a.action == "create":
            tx.deleted_at = now
            sign = "+" if tx.type == "income" else ""
            return f"• Catatan dihapus: {tx.description} {sign}{rp(int(tx.amount))}"
        for col, value in before.items():
            if col == "tx_date" and value:
                value = date.fromisoformat(value)
            elif col == "deleted_at" and value:
                value = datetime.fromisoformat(value)
            setattr(tx, col, value)
        return f"• {tx.description} dikembalikan: {rp(int(tx.amount))} ({_cat_name(s, tx.category_id)})"
    if a.entity == "category":
        cat = s.get(Category, a.entity_id)
        if cat is None:
            return None
        cat.monthly_budget = before["monthly_budget"]
        return f"• Anggaran {cat.name} kembali {rp(before['monthly_budget'])}"
    if a.entity == "cycle_budget":
        key = a.before_json if a.action == "update" else a.after_json
        cb = s.get(CycleBudget, (key["cycle_id"], key["category_id"]))
        if cb is not None:
            if a.action == "create":
                s.delete(cb)
            else:
                cb.amount = before["amount"]
        return None
    if a.entity == "budget_alert":
        key = a.after_json or {}
        s.execute(delete(BudgetAlert).where(
            BudgetAlert.cycle_id == key.get("cycle_id"), BudgetAlert.category_id == key.get("category_id"),
            BudgetAlert.level == key.get("level"),
        ))
        return None
    if a.entity == "bill_payment":
        s.execute(delete(BillPayment).where(BillPayment.id == a.entity_id))
        return None
    if a.entity == "cycle":
        cyc = s.get(BudgetCycle, a.entity_id)
        if cyc is None:
            return None
        if a.action == "create":
            s.execute(delete(BudgetAlert).where(BudgetAlert.cycle_id == cyc.id))
            s.execute(delete(CycleBudget).where(CycleBudget.cycle_id == cyc.id))
            s.delete(cyc)
            return f"• Siklus mulai {tgl(cyc.start_date)} dibatalkan"
        cyc.end_date = None
        return f"• Siklus mulai {tgl(cyc.start_date)} berjalan lagi"
    return None


# --- konfirmasi yang tertunda ----------------------------------------------------


@dataclass
class PendingOutcome:
    handled: bool
    intent: str = ""
    reply: str = ""
    dropped: bool = False  # ada pertanyaan tertunda yang dianggap batal


_COMBINE_RE = re.compile(
    r"(?<!\w)(?:(?:di)?gabung(?:in|kan)?|semua(?:nya)?|total(?:nya)?|jadi\s+satu)(?!\w)", re.I)


def _combined(drafts: list[Draft], amount: int) -> Draft:
    named = next((d.category for d in drafts if d.category and d.category != DEFAULT_CATEGORY), drafts[0].category)
    name = ", ".join(d.description for d in drafts)[:100]
    return Draft("expense", amount, name, named, drafts[0].tx_date)


def resolve_pending(ctx: Ctx, text: str) -> PendingOutcome:
    pending = get_pending(ctx)
    if pending is None:
        return PendingOutcome(False)
    kind, payload = pending["kind"], pending["payload"]
    answer = yes_no(text)
    clear_pending(ctx)

    if kind.startswith("task_"):
        from app.tasks.service import resolve_task_pending

        return resolve_task_pending(ctx, kind, payload, text)

    if kind == "receipt":
        from app.finance.receipt import resolve_receipt

        return resolve_receipt(ctx, payload, text)

    if kind == "clarify_amount":
        drafts = [Draft.from_json(d) for d in payload["drafts"]]
        plain = strip_codes(text)
        coded = plain != text
        if coded and parse_amount(plain) is None:  # "kopi 5rb @LAIN" = perintah baru, bukan jawaban nominal
            return PendingOutcome(False, dropped=True)
        amounts = find_amounts(plain)
        amount = parse_amount(plain) or (amounts[0].value if len(amounts) == 1 else None)
        if len(drafts) > 1 and _COMBINE_RE.search(plain) and all(d.type == "expense" for d in drafts):
            priced = [d.amount for d in drafts if d.amount is not None]
            total = amount if amount is not None else priced[0] if len(priced) == 1 else None
            if total is not None:  # "semuanya digabung jadi 17k" = satu catatan
                return PendingOutcome(True, "add_transactions", propose_transactions(ctx, [_combined(drafts, total)]))
        if amount is not None:
            drafts[payload["index"]].amount = amount
            if coded and drafts[payload["index"]].type == "expense" and code_category(text):
                drafts[payload["index"]].category = code_category(text)
            return PendingOutcome(True, "add_transactions", propose_transactions(ctx, drafts))
        if answer == "no":
            return PendingOutcome(True, "cancel", "Oke, nggak jadi dicatat.")
        return PendingOutcome(False, dropped=True)

    if kind in ("cycle_start", "big_amount"):
        if answer is None:
            return PendingOutcome(False, dropped=True)
        if answer == "no":
            return PendingOutcome(True, "cancel", "Oke, batal. Nggak ada yang dicatat.")
        drafts = [Draft.from_json(d) for d in payload["drafts"]]
        start = kind == "cycle_start" and answer == "yes"
        return PendingOutcome(True, "start_cycle" if start else "add_transactions",
                              commit_transactions(ctx, drafts, start_cycle=start))

    if kind == "big_edit":
        if answer is None:
            return PendingOutcome(False, dropped=True)
        if answer == "no":
            return PendingOutcome(True, "cancel", "Oke, nggak jadi diubah.")
        ch = Changes.from_json(payload["changes"])
        return PendingOutcome(True, "edit_transaction",
                              edit_transaction(ctx, None, ch, confirmed=True, tx_id=payload["tx_id"]))

    if kind == "extra_alloc":
        alloc = parse_alloc(text)
        if alloc is None:
            return PendingOutcome(False, dropped=True)
        return PendingOutcome(True, "extra_alloc", set_extra_alloc(ctx, payload["tx_ids"], alloc))

    return PendingOutcome(False)
