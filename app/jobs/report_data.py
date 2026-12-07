"""Angka lowongan untuk dashboard (hanya SELECT, tanpa HTML).

Corong memakai status TERAKHIR tiap lowongan (riwayat status tidak disimpan di tabel). Isi email dan CV
tidak dibaca di sini. Tautan hanya lewat `clean_url` (http/https tanpa parameter tracking).
"""

from dataclasses import dataclass
from datetime import date, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.finance.fmt import WIB, today_wib
from app.jobs.score import KEEP_MIN, SEND_MIN
from app.jobs.urls import clean_url
from app.models import ErrorLog, JobEmail, JobListing, JobRun, Task

PERIODS = (7, 30, 0)  # 0 = semua
TREND_DAYS = 14
MAX_BOARD = 50
MAX_MATCHES = 10
MATCH_DAYS = 14
MAX_ROWS = 20_000
TOP_SOURCES = 3
SCORE_BINS = ((0, KEEP_MIN - 1), (KEEP_MIN, SEND_MIN - 1), (SEND_MIN, 84), (85, 100))
_SAVED = {"saved", "applied", "interview", "rejected"}
_APPLIED = {"applied", "interview", "rejected"}


@dataclass
class Listing:
    id: int
    title: str
    company: str
    location: str
    score: int | None
    reason: str
    status: str
    url: str | None
    status_day: date | None = None
    deadline: str = ""  # "tenggat 15 Des" / "wawancara 18 Des 10.00" dari to-do J-10
    deadline_day: date | None = None


@dataclass
class SourceStat:
    source: str
    found: int = 0
    passed: int = 0
    good: int = 0


@dataclass
class Health:
    last_runs: list[tuple[str, datetime, int | None]]  # (sumber, kapan, jumlah ditemukan)
    emails_pending: int
    emails_error: int
    waiting_score: int
    errors_24h: int


@dataclass
class JobData:
    days: int
    funnel: list[tuple[str, int]]
    matches: list[Listing]
    mid_count: int  # skor 50-69 yang belum ditindaklanjuti
    board: dict[str, list[Listing]]  # interview | applied | saved | rejected
    trend_days: list[date]
    trend: list[tuple[str, list[int]]]  # (sumber atau "lainnya", jumlah per hari)
    sources: list[SourceStat]
    score_bins: list[tuple[str, int]]
    filter_reasons: list[tuple[str, int]]
    health: Health

    @property
    def found(self) -> int:
        return self.funnel[0][1]


_BRANDS = {"linkedin": "LinkedIn", "jobstreet": "JobStreet"}


def source_label(source: str) -> str:
    name = source.removeprefix("email:")
    label = _BRANDS.get(name, name.capitalize())
    return f"{label} (email)" if source.startswith("email:") else label


def _listing(j: JobListing) -> Listing:
    return Listing(
        j.id, j.title, j.company or "?", j.location or "", j.match_score, j.match_reason or "", j.status,
        clean_url(j.url), j.status_at.astimezone(WIB).date() if j.status_at else None,
    )


def _attach_deadlines(s: Session, rows: list[Listing]) -> None:
    """To-do J-10 menyimpan tautan lowongan di `notes`."""
    urls = [r.url for r in rows if r.url]
    if not urls:
        return
    found: dict[str, Task] = {}
    for t in s.scalars(select(Task).where(Task.status == "open", Task.notes.in_(urls))
                       .order_by(Task.due_date.asc().nulls_last(), Task.id)):
        if t.title.startswith(("Tenggat lamaran:", "Wawancara:")):
            found.setdefault(t.notes, t)
    for r in rows:
        t = found.get(r.url or "")
        if t is None or t.due_date is None:
            continue
        kind = "wawancara" if t.title.startswith("Wawancara:") else "tenggat"
        clock = f" {t.due_at.astimezone(WIB):%H.%M}" if t.due_at else ""
        r.deadline, r.deadline_day = f"{kind}{clock}", t.due_date


def job_data(s: Session, now: datetime, days: int = 30) -> JobData:
    days = days if days in PERIODS else 30
    today = today_wib(now)
    since = now - timedelta(days=days) if days else None
    trend_days = [today - timedelta(days=TREND_DAYS - 1 - i) for i in range(TREND_DAYS)]

    query = select(
        JobListing.source, JobListing.stage, JobListing.status, JobListing.match_score, JobListing.digest_date,
        JobListing.filter_reason, JobListing.found_at,
    ).order_by(JobListing.id.desc()).limit(MAX_ROWS)
    if since is not None:
        query = query.where(JobListing.found_at >= min(since, now - timedelta(days=TREND_DAYS)))
    everything = s.execute(query).all()
    rows = [r for r in everything if since is None or r.found_at >= since]

    funnel = [
        ("Ditemukan", len(rows)),
        ("Lolos filter", sum(r.stage != "filtered" for r in rows)),
        ("Sudah dinilai", sum(r.stage == "scored" for r in rows)),
        (f"Skor {SEND_MIN}+", sum((r.match_score or 0) >= SEND_MIN for r in rows)),
        ("Masuk digest", sum(r.digest_date is not None for r in rows)),
        ("Disimpan", sum(r.status in _SAVED for r in rows)),
        ("Dilamar", sum(r.status in _APPLIED for r in rows)),
        ("Wawancara", sum(r.status == "interview" for r in rows)),
    ]

    stats: dict[str, SourceStat] = {}
    reasons: dict[str, int] = {}
    bins = [0] * len(SCORE_BINS)
    for r in rows:
        st = stats.setdefault(r.source, SourceStat(r.source))
        st.found += 1
        st.passed += r.stage != "filtered"
        st.good += (r.match_score or 0) >= SEND_MIN
        if r.stage == "filtered" and r.filter_reason:
            reasons[r.filter_reason] = reasons.get(r.filter_reason, 0) + 1
        if r.stage == "scored" and r.match_score is not None:
            for i, (lo, hi) in enumerate(SCORE_BINS):
                if lo <= r.match_score <= hi:
                    bins[i] += 1
    sources = sorted(stats.values(), key=lambda x: (-x.found, x.source))

    # Tren 14 hari: tiga sumber terbanyak, sisanya digabung (warna tidak diputar-putar).
    recent = [(r.source, r.found_at.astimezone(WIB).date()) for r in everything]
    recent = [(src, d) for src, d in recent if d >= trend_days[0]]
    totals: dict[str, int] = {}
    for src, _ in recent:
        totals[src] = totals.get(src, 0) + 1
    top = sorted(totals, key=lambda x: (-totals[x], x))[:TOP_SOURCES]
    names = sorted(top) + (["lainnya"] if len(totals) > len(top) else [])
    series = {name: [0] * TREND_DAYS for name in names}
    for src, d in recent:
        index = (d - trend_days[0]).days
        if 0 <= index < TREND_DAYS:
            series[src if src in top else "lainnya"][index] += 1

    matches = [_listing(j) for j in s.scalars(
        select(JobListing).where(
            JobListing.stage == "scored", JobListing.status == "new", JobListing.match_score >= SEND_MIN,
            JobListing.found_at >= now - timedelta(days=MATCH_DAYS),
        ).order_by(JobListing.match_score.desc(), JobListing.id.desc()).limit(MAX_MATCHES))]
    mid_count = s.scalar(select(func.count()).select_from(JobListing).where(
        JobListing.stage == "scored", JobListing.status == "new", JobListing.match_score >= KEEP_MIN,
        JobListing.match_score < SEND_MIN, JobListing.found_at >= now - timedelta(days=MATCH_DAYS)))

    tracked = [_listing(j) for j in s.scalars(
        select(JobListing).where(JobListing.status.in_(_SAVED))
        .order_by(JobListing.status_at.desc().nulls_last(), JobListing.id.desc()).limit(MAX_BOARD))]
    _attach_deadlines(s, tracked)
    board = {status: [r for r in tracked if r.status == status]
             for status in ("interview", "applied", "saved", "rejected")}

    return JobData(
        days=days, funnel=funnel, matches=matches, mid_count=mid_count, board=board, trend_days=trend_days,
        trend=list(series.items()), sources=sources,
        score_bins=[(f"{lo}-{hi}", n) for (lo, hi), n in zip(SCORE_BINS, bins, strict=True)],
        filter_reasons=sorted(reasons.items(), key=lambda x: (-x[1], x[0]))[:8], health=_health(s, now),
    )


def _health(s: Session, now: datetime) -> Health:
    last: dict[str, tuple[datetime, int | None]] = {}
    for key, ran_at, found in s.execute(
        select(JobRun.key, JobRun.ran_at, JobRun.found).order_by(JobRun.ran_at.desc()).limit(100)
    ):
        last.setdefault(key.split(":")[0], (ran_at, found))
    emails = dict(s.execute(select(JobEmail.status, func.count()).group_by(JobEmail.status)).tuples().all())
    return Health(
        last_runs=[(name, ran_at, found) for name, (ran_at, found) in sorted(last.items())],
        emails_pending=emails.get("pending", 0), emails_error=emails.get("error", 0),
        waiting_score=s.scalar(select(func.count()).select_from(JobListing).where(JobListing.stage == "new")),
        errors_24h=s.scalar(select(func.count()).select_from(ErrorLog).where(
            ErrorLog.where_.like("tick:jobs%"), ErrorLog.created_at >= now - timedelta(hours=24))),
    )
