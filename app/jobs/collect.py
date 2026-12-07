"""Pengumpulan lowongan di tick (berbasis jatuh tempo, idempoten).

Urutan per tick (setelah pesan proaktif dikirim, jadi pengingat tidak tertunda):
1. Gmail label "Lowongan": paling banyak sekali per jam (kunci job_runs `gmail:<YYYYMMDDHH WIB>`),
   email baru disimpan ke job_emails (status pending).
2. Remotive dan Jooble: sekali sehari (`remotive:<tgl>`, `jooble:<tgl>`). Gagal = dicoba besok.
3. Ekstraksi: SATU email pending per tick lewat LLM (hemat 8.000 token/menit Groq gratis). LLM gagal ->
   dicoba tick berikutnya; setelah 3 kali -> cadangan heuristik.
4. Skor: satu batch (6) lowongan stage 'new' per tick lewat LLM; LLM gagal 2 kali -> skor kode.
Langkah LLM dilewati bila tick sudah berjalan lebih dari budget detik.
Error sumber (login Gmail salah, API mati) dikembalikan sebagai error job -> error_log + tick 500.
"""

import logging
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

import httpx
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.finance.fmt import WIB, today_wib
from app.jobs.extract import extract_heuristic, extract_with_llm
from app.jobs.profile import get_profile
from app.jobs.score import BATCH, Item, score_by_code, score_with_llm
from app.jobs.service import add_listings
from app.jobs.sources import MailSource, fetch_jooble, fetch_remotive, platform_of
from app.llm.base import LLMError, LLMProvider
from app.models import JobEmail, JobListing, JobRun

log = logging.getLogger("assistant")

GMAIL_LOOKBACK_DAYS = 3
GMAIL_LIMIT = 10
EMAIL_ATTEMPTS = 3
SCORE_ATTEMPTS = 2
CODE_SCORE_MAX = 30  # tanpa LLM: skor kode sekaligus banyak (murah)


@dataclass
class JobSearch:
    llm: LLMProvider | None = None
    mail: MailSource | None = None
    http: httpx.Client | None = None
    jooble_key: str = ""
    jooble_host: str = "id.jooble.org"
    remotive: bool = True
    budget_seconds: float = 40.0
    clock: Callable[[], float] = field(default=time.perf_counter)

    def sources(self) -> dict[str, bool]:
        return {"Gmail": self.mail is not None, "Remotive": self.remotive and self.http is not None,
                "Jooble": bool(self.jooble_key) and self.http is not None}


def claim_run(s: Session, key: str) -> bool:
    """True bila kunci ini belum pernah dijalankan (lalu tercatat)."""
    stmt = pg_insert(JobRun.__table__).values(key=key).on_conflict_do_nothing().returning(JobRun.key)
    return s.execute(stmt).first() is not None


def _note_run(s: Session, key: str, found: int | None, note: str | None = None) -> None:
    run = s.get(JobRun, key)
    if run is not None:
        run.found, run.note = found, note


def fetch_gmail(s: Session, now: datetime, js: JobSearch) -> None:
    if js.mail is None:
        return
    key = f"gmail:{now.astimezone(WIB):%Y%m%d%H}"
    if not claim_run(s, key):
        return
    s.commit()  # klaim dulu: tick yang tumpang tindih tidak membuka IMAP dua kali
    since = today_wib(now) - timedelta(days=GMAIL_LOOKBACK_DAYS)
    seen = lambda mid: s.get(JobEmail, mid) is not None  # noqa: E731
    try:
        emails = js.mail.fetch(since, seen, GMAIL_LIMIT)
    except Exception as exc:
        _note_run(s, key, None, f"error: {type(exc).__name__}")
        s.commit()
        raise
    for e in emails:
        s.execute(pg_insert(JobEmail.__table__).values(
            message_id=e.message_id[:300], sender=e.sender, subject=e.subject, received_at=e.received_at,
            body=e.body, links=e.links, status="pending",
        ).on_conflict_do_nothing())
    _note_run(s, key, len(emails))


def fetch_apis(s: Session, now: datetime, js: JobSearch) -> None:
    if js.http is None:
        return
    today = today_wib(now)
    errors: list[Exception] = []
    for name, enabled, fetch in (
        ("remotive", js.remotive, lambda: fetch_remotive(js.http)),
        ("jooble", bool(js.jooble_key), lambda: fetch_jooble(js.http, js.jooble_host, js.jooble_key)),
    ):
        key = f"{name}:{today.isoformat()}"
        if not enabled or not claim_run(s, key):
            continue
        s.commit()
        try:
            items = fetch()
        except Exception as exc:
            _note_run(s, key, None, f"error: {type(exc).__name__}")
            s.commit()
            errors.append(exc)
            continue
        counts = add_listings(s, items, today)
        _note_run(s, key, len(items), f"baru {counts['new']}, ditolak {counts['filtered']}, dobel {counts['dup']}")
        s.commit()
    if errors:
        raise errors[0]


def extract_emails(s: Session, now: datetime, js: JobSearch) -> None:
    e = s.scalar(select(JobEmail).where(JobEmail.status == "pending").order_by(JobEmail.received_at, JobEmail.created_at))
    if e is None:
        return
    day = today_wib(e.received_at) if e.received_at else today_wib(now)
    body, links = e.body or "", list(e.links or [])
    source = f"email:{platform_of(e.sender or '', links)}"
    items = None
    if js.llm is not None:
        try:
            items = extract_with_llm(js.llm, e.subject or "", body, links, source, day)
        except LLMError as exc:
            e.attempts += 1
            e.last_error = str(exc)[:300]
            log.warning("ekstraksi email gagal (%s/%s): %s", e.attempts, EMAIL_ATTEMPTS, exc)
            if e.attempts < EMAIL_ATTEMPTS:
                return
    if not items:  # LLM gagal 3x, atau mengembalikan kosong (kadang terjadi): cadangan heuristik
        items = extract_heuristic(body, links, source, day)
    counts = add_listings(s, items, today_wib(now))
    e.status, e.n_found, e.processed_at = "done", counts["new"] + counts["filtered"], now
    e.body, e.links = None, None  # isi email tidak disimpan lebih lama dari perlu


def _item(j: JobListing) -> Item:
    return Item(j.id, j.title, j.company, j.location, j.work_mode, j.salary, j.snippet)


def score_new(s: Session, now: datetime, js: JobSearch) -> None:
    limit = BATCH if js.llm is not None else CODE_SCORE_MAX
    rows = list(s.scalars(select(JobListing).where(JobListing.stage == "new")
                          .order_by(JobListing.found_at, JobListing.id).limit(limit)))
    if not rows:
        return
    profile = get_profile(s)
    scores = {}
    if js.llm is not None:
        try:
            scores = score_with_llm(js.llm, profile, [_item(j) for j in rows])
        except LLMError as exc:
            log.warning("skor LLM gagal: %s", exc)
    for j in rows:
        sc, by = scores.get(j.id), "llm"
        if sc is None:
            j.score_attempts += 1
            if js.llm is not None and j.score_attempts < SCORE_ATTEMPTS:
                continue
            sc, by = score_by_code(profile, _item(j)), "code"
        j.match_score, j.match_reason, j.score_by = sc.score, sc.reason, by
        j.stage, j.scored_at = "scored", now


STEPS = [("jobs_gmail", fetch_gmail, False), ("jobs_api", fetch_apis, False),
         ("jobs_extract", extract_emails, True), ("jobs_score", score_new, True)]


def collect(s: Session, now: datetime, js: JobSearch) -> list[tuple[str, Exception]]:
    t0 = js.clock()
    errors: list[tuple[str, Exception]] = []
    for name, step, uses_llm in STEPS:
        if uses_llm and js.llm is not None and js.clock() - t0 > js.budget_seconds:
            continue  # tick sudah lama: sisanya tick berikutnya
        try:
            step(s, now if now.tzinfo else now.replace(tzinfo=UTC), js)
            s.commit()
        except Exception as exc:
            s.rollback()
            errors.append((name, exc))
    return errors
