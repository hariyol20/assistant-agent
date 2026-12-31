"""Beranda: kotak-kotak "bento" yang merangkum tiga modul (uang, tugas, lowongan) dalam satu pandang."""

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from html import escape

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.finance.bills import bill_lines
from app.finance.cycle import cycle_days
from app.finance.debt import Debt, debt, next_due
from app.finance.fmt import WIB, rp, rp_round, tgl, today_wib
from app.finance.report_data import POS_ORDER, TodayFigures, recent_spending, today_figures
from app.finance.service import compute_status, current_cycle, cycle_target, money_now, setting_int
from app.models import JobListing, Task
from app.tasks.service import pinned_tasks
from app.web.charts import compact
from app.web.layout import empty, icon, item, item_list, more
from app.web.modules.debt import debt_body
from app.web.modules.search import TX_PATH, link

MAX_TASKS = 10
DAY_SHORT = ("Sen", "Sel", "Rab", "Kam", "Jum", "Sab", "Min")


@dataclass
class Money:
    income: int
    out: int
    saved: int
    day_no: int
    total_days: int
    next_start: date


@dataclass
class Pos:
    name: str
    kind: str  # variable | fixed | saving
    spent: int
    budget: int  # untuk Tabungan: target ideal siklus ini


@dataclass
class View:
    date_label: str
    finance: TodayFigures | None
    bills: list[str]
    tasks_today: list[tuple[str, str]]  # (jam, judul)
    tasks_today_total: int
    overdue: int
    jobs_new: int
    jobs_saved: int
    jobs_applied: int
    jobs_interview: int
    greeting: str = "Hari ini"
    time_label: str = ""
    debt: Debt | None = None
    debt_due: date | None = None
    pinned: list[tuple[str, str]] = field(default_factory=list)  # (judul, kapan)
    money: Money | None = None
    pos: list[Pos] = field(default_factory=list)
    week: list[tuple[date, int]] = field(default_factory=list)


def greeting_for(hour: int) -> str:
    return ("Selamat pagi" if 4 <= hour < 11 else "Selamat siang" if 11 <= hour < 15
            else "Selamat sore" if 15 <= hour < 18 else "Selamat malam")


def _cycle_figures(s: Session, today: date) -> tuple[Money | None, list[Pos], TodayFigures | None]:
    cycle = current_cycle(s)
    if cycle is None:
        return None, [], None
    st = compute_status(s, cycle, today)
    income, out, saved = money_now(s, cycle, st)
    days = cycle_days(cycle.start_date, today, setting_int(s, "expected_cycle_day", 17))
    money = Money(income, out, saved, days.day_no, days.total, days.next_start)
    order = {name: i for i, name in enumerate(POS_ORDER)}
    pos = [
        Pos(c.name, c.kind, st.spent.get(c.id, 0),
            cycle_target(cycle, "ideal") if c.kind == "saving" else st.budget.get(c.id, 0))
        for c in sorted(st.cats, key=lambda c: order.get(c.name, len(order)))
        if c.kind == "saving" or st.budget.get(c.id, 0) or st.spent.get(c.id, 0)
    ]
    return money, pos, today_figures(s, cycle, today)


def load(s: Session, now: datetime) -> View:
    today = today_wib(now)
    tasks = list(s.scalars(
        select(Task).where(Task.status == "open", Task.due_date == today)
        .order_by(Task.due_at.asc().nulls_last(), Task.priority, Task.id)
    ))
    overdue = s.scalar(
        select(func.count()).select_from(Task).where(
            Task.status == "open", Task.due_date < today, Task.due_date >= today - timedelta(days=7))
    )
    jobs = dict(s.execute(
        select(JobListing.status, func.count())
        .where(JobListing.status.in_(["saved", "applied", "interview"]))
        .group_by(JobListing.status)
    ).tuples().all())
    jobs_new = s.scalar(
        select(func.count()).select_from(JobListing).where(
            JobListing.status == "new", JobListing.match_score >= 70,
            JobListing.found_at >= now - timedelta(days=7))
    )
    money, pos, figures = _cycle_figures(s, today)
    return View(
        date_label=tgl(today), finance=figures,
        bills=bill_lines(s, today),
        tasks_today=[(t.due_at.astimezone(WIB).strftime("%H.%M") if t.due_at else "", t.title)
                     for t in tasks[:MAX_TASKS]],
        tasks_today_total=len(tasks), overdue=overdue, jobs_new=jobs_new,
        jobs_saved=jobs.get("saved", 0), jobs_applied=jobs.get("applied", 0),
        jobs_interview=jobs.get("interview", 0), greeting=greeting_for(now.astimezone(WIB).hour),
        time_label=f"{now.astimezone(WIB):%H.%M} WIB",
        debt=debt(s), debt_due=next_due(s, today),
        pinned=[(t.title, tgl(t.due_date, False) if t.due_date else "tanpa tanggal") for t in pinned_tasks(s)],
        money=money, pos=pos, week=recent_spending(s, today),
    )


def _left(amount: float) -> str:
    return rp_round(amount) if amount >= 0 else f"lebih {rp_round(-amount)}"


def _sentence(v: View) -> str:
    """Satu kalimat ringkas dari angka hari ini (disusun kode, bukan LLM)."""
    parts = [f"{v.tasks_today_total} tugas terbuka hari ini" if v.tasks_today_total
             else "Tidak ada tugas terbuka hari ini"]
    if v.overdue:
        parts.append(f"{v.overdue} tugas lewat jadwal")
    if v.bills:
        parts.append(f"{len(v.bills)} tagihan menunggu perhatian")
    if v.debt and v.debt.remaining:
        parts.append(f"utang ke tabungan {rp(v.debt.remaining)}")
    return ", ".join(parts) + "."


def _box(cls: str, inner: str) -> str:
    return f'<section class="card {cls}">{inner}</section>'


def _top(title: str, href: str = "", text: str = "", symbol: str = "") -> str:
    tail = f'<a href="{escape(href)}">{escape(text)}{icon("arrow")}</a>' if href else (icon(symbol) if symbol else "")
    return f'<div class="top-line"><h2>{escape(title)}</h2>{tail}</div>'


def _greeting(v: View) -> str:
    stamp = " · ".join(x for x in (v.date_label, v.time_label) if x)
    return (f'<div class="greet"><div class="stamp">{escape(stamp)}</div><h1>{escape(v.greeting)}</h1>'
            f"<p>{escape(_sentence(v))}</p></div>")


def _money_box(v: View) -> str:
    m = v.money
    if m is None:
        return _box("money p-mint b-money wide", '<p>Belum ada siklus berjalan</p>'
                    "<p>Catat gaji lewat bot untuk memulai siklus.</p>")
    left = m.income - m.out
    value = ("-" if left < 0 else "") + rp(abs(left))
    share = min(100.0, 100 * m.day_no / m.total_days) if m.total_days else 0
    split = "".join(f"<div><span>{label}</span><b>{compact(amount)}</b></div>"
                    for label, amount in (("Masuk", m.income), ("Terpakai", m.out), ("Ditabung", m.saved)))
    return _box("money b-money wide", (
        f'<div class="money-top"><p>Uang saat ini</p><a href="/dashboard/keuangan">Keuangan{icon("arrow")}</a></div>'
        f'<b class="big">{escape(value)}</b>'
        f"<p>Hari ke-{m.day_no} dari {m.total_days} · gajian lagi {escape(tgl(m.next_start, False))}</p>"
        f'<div class="cyc"><i style="width:{share:.1f}%"></i></div><div class="split">{split}</div>'
    ))


def _ring_box(v: View) -> str:
    t = v.finance
    if t is None:
        return ""
    left = t.day_allowance - t.day_spent
    share = max(0.0, min(100.0, 100 * left / t.day_allowance)) if t.day_allowance > 0 else 0.0
    ring = (f"conic-gradient(var(--accent) 0 {share:.1f}%,var(--track) 0)" if left >= 0
            else "conic-gradient(var(--crit) 0 100%,var(--track) 0)")
    lain = f'<span class="sub muted">Sisa Lain-lain {escape(_left(t.lain_left))}</span>' if t.lain_left is not None else ""
    return _box("ringbox p-mint b-ring", (
        _top("Sisa jatah makan hari ini")
        + f'<div class="ring" style="background:{ring}"><div><b>Rp{compact(abs(left))}</b>'
        + f'<span>{"tersisa" if left >= 0 else "lewat jatah"}</span></div></div>'
        + f'<span class="sub muted">Terpakai {rp(t.day_spent)} dari jatah {rp(t.day_allowance)}</span>{lain}'
    ))


def _tasks_box(v: View) -> str:
    """Hanya di HP: jumlah tugas hari ini terlihat di layar pertama."""
    clock = next((c for c, _ in v.tasks_today if c), "")
    note = f"berikutnya {clock}" if clock else "hari ini" if v.tasks_today_total else "tidak ada"
    return _box("stat b-tasks", (
        _top("Tugas", symbol="check") + f'<b class="num">{v.tasks_today_total}</b>'
        f'<span class="sub muted">{escape(note)}</span>'
    ))


def _jobs_box(v: View) -> str:
    board = " · ".join(f"{n} {label}" for n, label in (
        (v.jobs_saved, "disimpan"), (v.jobs_applied, "dilamar"), (v.jobs_interview, "wawancara")) if n)
    return _box("stat accent p-lavender b-jobs", (
        _top("Lowongan", "/dashboard/lowongan", "Lihat") + f'<b class="num">{v.jobs_new}</b>'
        f'<span class="sub muted">baru, skor 70+{" · " + board if board else ""}</span>'
    ))


def _debt_box(v: View) -> str:
    if not (v.debt and v.debt.remaining):
        return ""
    return _box("b-debt wide", debt_body(v.debt, v.debt_due, limit=3))


def _bills_box(v: View) -> str:
    if not v.bills:
        return ""
    rows = item_list([item(escape(line)) for line in v.bills])
    return _box("b-bills wide", _top("Tagihan", symbol="calendar") + rows)


def _week_box(v: View) -> str:
    top = max((amount for _, amount in v.week), default=0)
    today = v.week[-1][0] if v.week else None
    cols = []
    for day, amount in v.week:
        now = day == today
        label = compact(amount) if amount and (now or amount == top) else ""
        height = max(4, round(84 * amount / top)) if amount else 2
        cols.append(
            f'<a{" class=\"now\"" if now else ""} href="{escape(link(TX_PATH, dari=day, sampai=day, variabel="1"))}" '
            f'aria-label="{escape(tgl(day))}: {rp(amount)}" title="{escape(tgl(day))}: {rp(amount)}">'
            f'<em>{label}</em><i style="height:{height}px"></i><small>{DAY_SHORT[day.weekday()]}</small></a>')
    return _box("b-week wide", (
        _top("Pengeluaran 7 hari", "/dashboard/analitik", "Analitik")
        + '<p class="muted small">Makan dan lain-lain</p>' + f'<div class="week">{"".join(cols)}</div>'
    ))


def _todo_box(v: View) -> str:
    if v.tasks_today:
        rows = item_list([
            item(escape(text), lead_html=f'<span class="lead">{escape(clock or "hari ini")}</span>')
            for clock, text in v.tasks_today
        ])
        if v.tasks_today_total > len(v.tasks_today):
            rows += f'<p class="muted small">…dan {v.tasks_today_total - len(v.tasks_today)} lagi.</p>'
    else:
        rows = empty("Tidak ada tugas terbuka hari ini.")
    if v.overdue:
        rows += f'<div class="notice">⚠️ {v.overdue} tugas lewat jadwal (7 hari terakhir).</div>'
    if v.pinned:  # sematan selalu terlihat di Beranda, di bawah tugas hari ini dengan judulnya sendiri
        pins = item_list([item(escape(title), when) for title, when in v.pinned[:MAX_TASKS]])
        rows += f'<div class="pin-head">{icon("pin")}Disematkan</div>{pins}'
    return _box("p-butter b-todo wide", _top("To-Do hari ini", "/dashboard/tugas", "Semua") + rows)


def _pos_box(v: View) -> str:
    if not v.pos:
        return ""
    rows = []
    for p in v.pos:
        share = min(100.0, 100 * p.spent / p.budget) if p.budget else 100.0 if p.spent else 0.0
        state = ""
        if p.kind == "saving":
            note = f"disetor {compact(p.spent)} dari {compact(p.budget)}"
        elif p.spent > p.budget:
            note, state = f"lewat {rp(p.spent - p.budget)}", " over"
        elif p.kind == "fixed" and p.budget and p.spent == p.budget:
            note, state = "lunas", " done"
        else:
            note = f"sisa {rp(p.budget - p.spent)}"
        rows.append(f'<a class="pos-row" href="/dashboard/keuangan"><span><b>{escape(p.name)}</b>'
                    f'<span class="muted">{escape(note)}</span></span>'
                    f'<span class="track"><span class="fill{state}" style="width:{share:.1f}%;height:100%"></span></span></a>')
    flex = ""
    if v.finance:
        flex = f'<p class="muted small">Sisa anggaran fleksibel {escape(_left(v.finance.flex_left_cycle))}.</p>'
    return _box("p-mint b-pos wide", _top("Anggaran siklus", "/dashboard/keuangan", "Keuangan") + "".join(rows) + flex)


def render(v: View) -> str:
    side = _jobs_box(v) + _debt_box(v) + _bills_box(v)
    boxes = (_money_box(v) + _ring_box(v) + _tasks_box(v) + _week_box(v) + _todo_box(v) + _pos_box(v)
             + f'<div class="side">{side}</div>')
    return _greeting(v) + f'<div class="bento">{boxes}</div>' + more("/dashboard/analitik", "Lihat analitik lengkap")
