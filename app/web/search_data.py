"""Pencarian dan saringan dashboard (hanya SELECT, tanpa HTML).

Semua nilai dari URL dibersihkan di sini: tanggal/angka yang tidak sah diabaikan, kata kunci dipotong
dan karakter wildcard SQL di-escape.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from urllib.parse import urlencode

from sqlalchemy import ColumnElement, func, or_, select
from sqlalchemy.orm import Session

from app.finance.fmt import WIB
from app.models import Category, JobListing, Task, Transaction

PAGE_SIZE = 50
MAX_QUERY = 60
MAX_PAGE = 200

TASK_STATUSES = {"open": "Belum selesai", "done": "Selesai"}
JOB_STATUSES = {"new": "Belum ditandai", "saved": "Disimpan", "applied": "Dilamar", "interview": "Wawancara",
                "rejected": "Ditolak", "ignored": "Diabaikan"}


def _text(params: Mapping[str, str], key: str, limit: int = MAX_QUERY) -> str:
    return (params.get(key) or "").strip()[:limit]


def _date(params: Mapping[str, str], key: str) -> date | None:
    try:
        value = date.fromisoformat(_text(params, key))
    except ValueError:
        return None
    return value if 2000 <= value.year <= 2100 else None


def _int(params: Mapping[str, str], key: str, low: int, high: int) -> int | None:
    raw = _text(params, key)
    if not raw.isdigit() or len(raw) > 9:
        return None
    return int(raw) if low <= int(raw) <= high else None


def _choice(params: Mapping[str, str], key: str, allowed) -> str:
    value = _text(params, key)
    return value if value in allowed else ""


def _contains(column, needle: str) -> ColumnElement[bool]:
    escaped = needle.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return column.ilike(f"%{escaped}%", escape="\\")


def query_string(values: Mapping[str, object]) -> str:
    """Parameter URL tanpa yang kosong (tanggal ditulis ISO)."""
    return urlencode({k: str(v) for k, v in values.items() if v not in (None, "", False)})


# --- transaksi ----------------------------------------------------------------------


@dataclass(frozen=True)
class TxFilter:
    q: str = ""
    start: date | None = None
    end: date | None = None
    category: int | None = None
    kind: str = ""  # "" | expense | income
    variable_only: bool = False  # sama dengan cakupan grafik harian
    biggest_first: bool = False
    page: int = 1

    @classmethod
    def parse(cls, p: Mapping[str, str]) -> "TxFilter":
        return cls(
            q=_text(p, "q"), start=_date(p, "dari"), end=_date(p, "sampai"),
            category=_int(p, "kategori", 1, 10**8), kind=_choice(p, "jenis", ("expense", "income")),
            variable_only=_text(p, "variabel") == "1", biggest_first=_text(p, "urut") == "besar",
            page=_int(p, "hal", 1, MAX_PAGE) or 1,
        )

    def params(self) -> dict[str, object]:
        return {"q": self.q, "dari": self.start, "sampai": self.end, "kategori": self.category,
                "jenis": self.kind, "variabel": "1" if self.variable_only else "",
                "urut": "besar" if self.biggest_first else ""}


@dataclass
class TxResult:
    rows: list[tuple[date, str, str, str, int]]  # (tanggal, jenis, kategori, deskripsi, nominal)
    count: int
    spent: int
    earned: int


def search_transactions(s: Session, f: TxFilter) -> TxResult:
    where = [Transaction.deleted_at.is_(None)]
    if f.q:
        where.append(_contains(Transaction.description, f.q))
    if f.start:
        where.append(Transaction.tx_date >= f.start)
    if f.end:
        where.append(Transaction.tx_date <= f.end)
    if f.category:
        where.append(Transaction.category_id == f.category)
    if f.kind:
        where.append(Transaction.type == f.kind)
    if f.variable_only:
        where.append(Transaction.type == "expense")
        where.append(Transaction.category_id.in_(select(Category.id).where(Category.kind == "variable")))
    totals = dict(s.execute(
        select(Transaction.type, func.coalesce(func.sum(Transaction.amount), 0)).where(*where)
        .group_by(Transaction.type)).tuples().all())
    count = s.scalar(select(func.count()).select_from(Transaction).where(*where)) or 0
    first = (Transaction.amount.desc(), Transaction.id.desc()) if f.biggest_first else (
        Transaction.tx_date.desc(), Transaction.id.desc())
    found = s.execute(
        select(Transaction, Category.name).outerjoin(Category, Transaction.category_id == Category.id)
        .where(*where).order_by(*first).limit(PAGE_SIZE).offset((f.page - 1) * PAGE_SIZE)).all()
    return TxResult(
        [(t.tx_date, t.type, name or "-", t.description or "-", int(t.amount)) for t, name in found],
        count, int(totals.get("expense", 0)), int(totals.get("income", 0)),
    )


# --- tugas --------------------------------------------------------------------------


@dataclass(frozen=True)
class TaskFilter:
    q: str = ""
    status: str = ""
    start: date | None = None
    end: date | None = None
    page: int = 1

    @classmethod
    def parse(cls, p: Mapping[str, str]) -> "TaskFilter":
        return cls(q=_text(p, "q"), status=_choice(p, "status", TASK_STATUSES), start=_date(p, "dari"),
                   end=_date(p, "sampai"), page=_int(p, "hal", 1, MAX_PAGE) or 1)

    def params(self) -> dict[str, object]:
        return {"q": self.q, "status": self.status, "dari": self.start, "sampai": self.end}


def search_tasks(s: Session, f: TaskFilter) -> tuple[list[Task], int]:
    where = [Task.status != "cancelled"]
    if f.q:
        where.append(_contains(Task.title, f.q))
    if f.status:
        where.append(Task.status == f.status)
    if f.start:
        where.append(Task.due_date >= f.start)
    if f.end:
        where.append(Task.due_date <= f.end)
    count = s.scalar(select(func.count()).select_from(Task).where(*where)) or 0
    # Yang belum selesai: terdekat dulu. Selain itu: terbaru dulu.
    day = Task.due_date.asc() if f.status == "open" else Task.due_date.desc()
    rows = list(s.scalars(select(Task).where(*where).order_by(day.nulls_last(), Task.due_at, Task.id)
                          .limit(PAGE_SIZE).offset((f.page - 1) * PAGE_SIZE)))
    return rows, count


# --- lowongan -------------------------------------------------------------------------


@dataclass(frozen=True)
class JobFilter:
    q: str = ""
    status: str = ""
    score_min: int | None = None
    score_max: int | None = None
    reason: str = ""  # alasan ditolak filter
    include_filtered: bool = False
    start: date | None = None  # tanggal ditemukan (WIB)
    end: date | None = None
    page: int = 1

    @classmethod
    def parse(cls, p: Mapping[str, str]) -> "JobFilter":
        return cls(
            q=_text(p, "q"), status=_choice(p, "status", JOB_STATUSES), score_min=_int(p, "skor_min", 0, 100),
            score_max=_int(p, "skor_max", 0, 100), reason=_text(p, "alasan", 120),
            include_filtered=_text(p, "ditolak_filter") == "1", start=_date(p, "dari"), end=_date(p, "sampai"),
            page=_int(p, "hal", 1, MAX_PAGE) or 1,
        )

    def params(self) -> dict[str, object]:
        return {"q": self.q, "status": self.status, "skor_min": self.score_min, "skor_max": self.score_max,
                "alasan": self.reason, "ditolak_filter": "1" if self.include_filtered else "",
                "dari": self.start, "sampai": self.end}


def search_jobs(s: Session, f: JobFilter) -> tuple[list[JobListing], int]:
    where = []
    if f.reason:
        where += [JobListing.stage == "filtered", JobListing.filter_reason == f.reason]
    elif not f.include_filtered:
        where.append(JobListing.stage != "filtered")
    if f.q:
        where.append(or_(_contains(JobListing.title, f.q), _contains(JobListing.company, f.q),
                         _contains(JobListing.location, f.q)))
    if f.status:
        where.append(JobListing.status == f.status)
    if f.score_min is not None:
        where.append(JobListing.match_score >= f.score_min)
    if f.score_max is not None:
        where.append(JobListing.match_score <= f.score_max)
    if f.start:
        where.append(JobListing.found_at >= datetime.combine(f.start, time(0), tzinfo=WIB))
    if f.end:
        where.append(JobListing.found_at < datetime.combine(f.end + timedelta(days=1), time(0), tzinfo=WIB))
    count = s.scalar(select(func.count()).select_from(JobListing).where(*where)) or 0
    rows = list(s.scalars(select(JobListing).where(*where)
                          .order_by(JobListing.found_at.desc(), JobListing.match_score.desc().nulls_last(),
                                    JobListing.id.desc())
                          .limit(PAGE_SIZE).offset((f.page - 1) * PAGE_SIZE)))
    return rows, count
