"""Angka to-do untuk dashboard (hanya SELECT, tanpa HTML). Tugas yang dihapus ('cancelled') tidak dihitung.

Catatan: tugas berulang dibuat di muka (14/8/6 kejadian), jadi yang dihitung per minggu adalah tanggal
JATUH TEMPO, bukan tanggal dibuat.
"""

from dataclasses import dataclass, field
from datetime import date, timedelta

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.finance.fmt import WIB
from app.models import Task, TaskAttachment
from app.tasks.attachments import attachments_for
from app.tasks.service import CARRY_DAYS, due_time, hhmm, pinned_tasks
from app.when import rule_label

AGENDA_DAYS = 7  # hari ini + 7 hari ke depan
WEEKS = 8
MAX_UNDATED = 20


@dataclass
class FileRef:
    id: int
    name: str
    kind: str  # photo | document
    mime: str
    size: int | None


@dataclass
class TaskRow:
    day: date | None
    clock: str
    title: str
    high: bool
    recurring: bool
    notes: str = ""  # link/catatan tugas
    files: list[FileRef] = field(default_factory=list)


@dataclass
class WeekRow:
    monday: date
    on_time: int = 0
    late: int = 0
    missed: int = 0  # masih terbuka padahal tanggalnya sudah lewat
    upcoming: int = 0  # masih terbuka, belum lewat

    @property
    def total(self) -> int:
        return self.on_time + self.late + self.missed + self.upcoming


@dataclass
class SeriesRow:
    title: str
    rule: str
    next_day: date
    remaining: int


@dataclass
class TaskData:
    today: date
    agenda: list[tuple[date, list[TaskRow]]]  # hari ini selalu ada; hari lain hanya bila berisi
    overdue: list[TaskRow]
    overdue_older: int
    undated: list[TaskRow]
    undated_total: int
    load: list[tuple[date, int]]  # Senin pekan ini s.d. Minggu pekan depan
    weeks: list[WeekRow]  # lama -> baru
    series: list[SeriesRow]
    priority: dict[int, int]  # tugas terbuka s.d. 7 hari ke depan + tanpa tanggal
    pinned: list[TaskRow] = field(default_factory=list)  # disematkan, tanggal berapa pun

    @property
    def today_count(self) -> int:
        return len(self.agenda[0][1])

    @property
    def upcoming_count(self) -> int:
        return sum(len(rows) for day, rows in self.agenda if day > self.today)

    @property
    def on_time_share(self) -> int | None:
        """Persen tepat waktu dari tugas yang sudah jatuh tempo/selesai dalam WEEKS minggu."""
        good = sum(w.on_time for w in self.weeks)
        closed = good + sum(w.late + w.missed for w in self.weeks)
        return round(100 * good / closed) if closed else None


def file_refs(atts: list[TaskAttachment] | None) -> list[FileRef]:
    return [FileRef(a.id, a.file_name, a.kind, a.mime or "", a.size) for a in atts or []]


def _row(t: Task, atts: dict[int, list[TaskAttachment]] | None = None) -> TaskRow:
    return TaskRow(t.due_date, hhmm(due_time(t)), t.title, t.priority == 1, bool(t.recurrence),
                   t.notes or "", file_refs((atts or {}).get(t.id)))


def pinned_rows(s: Session) -> list[TaskRow]:
    tasks = pinned_tasks(s)
    atts = attachments_for(s, [t.id for t in tasks])
    return [_row(t, atts) for t in tasks]


def _order(t: Task) -> tuple:
    tm = due_time(t)
    return (t.due_date or date.max, tm is None, tm.isoformat() if tm else "", t.priority, t.id)


def task_data(s: Session, today: date) -> TaskData:
    horizon = today + timedelta(days=AGENDA_DAYS)
    oldest_overdue = today - timedelta(days=CARRY_DAYS)

    open_tasks = sorted(s.scalars(select(Task).where(
        Task.status == "open", or_(Task.due_date.is_(None), Task.due_date.between(oldest_overdue, horizon)),
    )), key=_order)
    by_day: dict[date, list[TaskRow]] = {today: []}
    overdue, undated = [], []
    priority = {1: 0, 2: 0, 3: 0}
    atts = attachments_for(s, [t.id for t in open_tasks])
    for t in open_tasks:
        priority[t.priority] = priority.get(t.priority, 0) + 1
        if t.due_date is None:
            undated.append(_row(t, atts))
        elif t.due_date < today:
            overdue.append(_row(t, atts))
        else:
            by_day.setdefault(t.due_date, []).append(_row(t, atts))
    overdue_older = s.scalar(select(func.count()).select_from(Task).where(
        Task.status == "open", Task.due_date < oldest_overdue))

    monday = today - timedelta(days=today.weekday())
    first = monday - timedelta(weeks=WEEKS - 1)
    last = monday + timedelta(days=13)
    weeks = [WeekRow(first + timedelta(weeks=i)) for i in range(WEEKS)]
    load = {monday + timedelta(days=i): 0 for i in range(14)}
    dated = s.execute(select(Task.due_date, Task.status, Task.completed_at).where(
        Task.status.in_(["open", "done"]), Task.due_date.between(first, last))).all()
    for due, status, completed in dated:
        if due in load:
            load[due] += 1
        index = (due - first).days // 7
        if index >= WEEKS:
            continue
        week = weeks[index]
        if status == "done":
            if completed is not None and completed.astimezone(WIB).date() > due:
                week.late += 1
            else:
                week.on_time += 1
        elif due < today:
            week.missed += 1
        else:
            week.upcoming += 1
    while len(weeks) > 1 and not weeks[0].total:
        weeks.pop(0)

    recurring = s.scalars(select(Task).where(
        Task.status == "open", Task.series_id.is_not(None), Task.due_date >= today,
    ).order_by(Task.due_date, Task.id))
    series: dict[int, SeriesRow] = {}
    for t in recurring:
        if t.series_id in series:
            series[t.series_id].remaining += 1
        else:
            series[t.series_id] = SeriesRow(t.title, rule_label(t.recurrence) if t.recurrence else "berulang",
                                            t.due_date, 1)

    return TaskData(
        today=today, agenda=sorted(by_day.items()), overdue=overdue, overdue_older=overdue_older,
        undated=undated[:MAX_UNDATED], undated_total=len(undated), load=sorted(load.items()), weeks=weeks,
        series=sorted(series.values(), key=lambda r: (r.next_day, r.title)), priority=priority,
        pinned=pinned_rows(s),
    )
