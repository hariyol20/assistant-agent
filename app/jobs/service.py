"""Operasi lowongan di database: simpan + dedup + filter, digest 08.00, status pilihan pengguna, daftar,
dan undo (action_log entity job_listing / job_profile)."""

import re
from datetime import date, datetime, timedelta
from typing import TYPE_CHECKING, Any

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.finance.fmt import WIB, tgl, today_wib
from app.finance.service import UNDO_HINT, Ctx, log_action
from app.jobs.filter import Candidate, check
from app.jobs.profile import Profile, get_profile
from app.jobs.score import DIGEST_MIN, KEEP_MIN, SEND_MIN
from app.jobs.sources import NewListing
from app.jobs.urls import clean_url, dedup_key, normalize_url
from app.models import ActionLog, JobListing, JobProfile

if TYPE_CHECKING:
    from app.when import When

DIGEST_SIZE = 5
SNIPPET_CHARS = 600
STATUS_LABEL = {
    "new": "baru", "saved": "tersimpan", "applied": "dilamar", "interview": "wawancara",
    "rejected": "ditolak", "ignored": "diabaikan",
}
_REQ_RE = re.compile(r"requirement|qualification|kualifikasi|persyaratan|syarat|what you|you have|you will need|"
                     r"must have|we are looking|kriteria", re.I)


# --- simpan -------------------------------------------------------------------------


def make_snippet(text: str, n: int = SNIPPET_CHARS) -> str | None:
    t = " ".join((text or "").split())
    m = _REQ_RE.search(t)
    start = m.start() if m and m.start() > 150 else 0  # deskripsi panjang: ambil bagian syarat
    return t[start: start + n] or None


def add_listing(s: Session, nl: NewListing, profile: Profile, today: date) -> str:
    """Masukkan satu lowongan. 'new' (menunggu skor) | 'filtered' | 'dup' (sudah ada)."""
    posted = nl.posted_at or nl.email_date
    reason = check(Candidate(nl.title, nl.company, nl.location, nl.work_mode, nl.job_type, nl.salary,
                             nl.text, posted), profile, today)
    values: dict[str, Any] = {
        "source": nl.source, "external_id": nl.external_id, "title": nl.title[:200],
        "company": nl.company, "location": nl.location, "work_mode": nl.work_mode, "job_type": nl.job_type,
        "salary": nl.salary, "url": nl.url, "url_normalized": normalize_url(nl.url),
        "dedup_key": dedup_key(nl.company, nl.title, nl.location), "posted_at": nl.posted_at,
        "email_date": nl.email_date, "snippet": make_snippet(nl.text),
        "stage": "filtered" if reason else "new", "filter_reason": reason,
    }
    if values["url_normalized"] is None and values["dedup_key"] is None:
        return "dup"  # tanpa tautan dan tanpa perusahaan: tidak bisa didedup/ditampilkan, lewati
    # Tanpa index_elements: ON CONFLICT DO NOTHING berlaku untuk SEMUA indeks unik
    # (url_normalized dan dedup_key), jadi lowongan yang sama dari sumber lain tidak masuk dua kali.
    stmt = pg_insert(JobListing.__table__).values(**values).on_conflict_do_nothing().returning(JobListing.id)
    if s.execute(stmt).first() is None:
        return "dup"
    return "filtered" if reason else "new"


def add_listings(s: Session, items: list[NewListing], today: date) -> dict[str, int]:
    profile = get_profile(s)
    counts = {"new": 0, "filtered": 0, "dup": 0}
    for nl in items:
        counts[add_listing(s, nl, profile, today)] += 1
    s.flush()
    return counts


# --- tampilan -----------------------------------------------------------------------


def _posted_label(j: JobListing) -> str:
    if j.posted_at:
        return f"diposting {tgl(j.posted_at, False)}"
    if j.email_date:
        return f"email {tgl(j.email_date, False)}"
    return f"ditemukan {tgl(j.found_at.date(), False)}"


def listing_block(j: JobListing, label: str) -> str:
    via = " (via Remotive)" if j.source == "remotive" else " (via Jooble)" if j.source == "jooble" else ""
    head = f"{label}. {j.title} — {j.company or 'perusahaan ?'}{via}"
    where = " · ".join(x for x in (j.location or "lokasi ?", j.work_mode, j.salary) if x)
    meta = _posted_label(j) + (f" · skor {j.match_score}" if j.match_score is not None else "")
    if j.status != "new":
        meta += f" · {STATUS_LABEL.get(j.status, j.status)}"
    lines = [head, f"   📍 {where}", f"   🗓️ {meta}"]
    if j.match_reason:
        lines.append(f"   💬 {j.match_reason}")
    lines.append(f"   🔗 {clean_url(j.url) or j.url or '-'}")
    return "\n".join(lines)


def _fresh(s: Session, today: date, profile: Profile) -> Any:
    max_age = int(profile.pref("max_age_days") or 14)
    oldest = today - timedelta(days=max_age)
    posted = func.coalesce(JobListing.posted_at, JobListing.email_date, func.date(JobListing.found_at))
    return posted >= oldest


def _candidates(s: Session, today: date, lo: int, hi: int | None, limit: int) -> list[JobListing]:
    q = select(JobListing).where(
        JobListing.stage == "scored", JobListing.status == "new", JobListing.digest_date.is_(None),
        JobListing.match_score >= lo, _fresh(s, today, get_profile(s)),
    )
    if hi is not None:
        q = q.where(JobListing.match_score < hi)
    q = q.order_by(JobListing.match_score.desc(), JobListing.posted_at.desc().nulls_last(), JobListing.id)
    return list(s.scalars(q.limit(limit)))


def build_digest(s: Session, now: datetime) -> str | None:
    """J-07: top 5 skor >= DIGEST_MIN (60) yang belum pernah dikirim. Menandai digest_date/digest_no.
    None bila tidak ada yang cocok (pesan "belum ada" disusun terpisah oleh no_match_text)."""
    today = today_wib(now)
    picks = _candidates(s, today, DIGEST_MIN, None, DIGEST_SIZE)
    if not picks:
        return None
    for i, j in enumerate(picks, 1):
        j.digest_date, j.digest_no = today, i
    s.flush()
    more = len(_candidates(s, today, KEEP_MIN, SEND_MIN, 100))  # sisa 50-69 yang belum dikirim
    lines = [f"💼 Lowongan cocok buat kamu ({len(picks)})", ""]
    lines += [listing_block(j, str(j.digest_no)) + "\n" for j in picks]
    lines.append('Balas "simpan 2", "lamar 1", atau "abaikan 3". Draf surat: "cover letter 1", saran CV: "saran cv 1".')
    if more:
        lines.append(f'Ada {more} lagi dengan skor 50-69: ketik "lowongan lain".')
    return "\n".join(lines)


def no_match_text(s: Session, now: datetime) -> str:
    """Pengganti digest saat tidak ada lowongan cocok: supaya diam berarti "memang belum ada", bukan "bot rusak".
    Yang dihitung hanya calon yang belum pernah dikirim (syarat sama dengan digest), supaya lowongan kemarin
    tidak muncul lagi sebagai "skor tertinggi" di atas batas kirim."""
    since = now - timedelta(hours=24)
    scored, best = s.execute(
        select(func.count(), func.max(JobListing.match_score)).where(
            JobListing.stage == "scored", JobListing.found_at >= since, JobListing.status == "new",
            JobListing.digest_date.is_(None), _fresh(s, today_wib(now), get_profile(s)))
    ).one()
    filtered = s.scalar(select(func.count()).select_from(JobListing).where(
        JobListing.stage == "filtered", JobListing.found_at >= since)) or 0
    if scored:
        detail = f"{scored} lowongan dinilai, skor tertinggi {best} (batas kirim {DIGEST_MIN})"
    else:
        detail = "belum ada lowongan baru yang lolos saringan"
    if filtered:
        detail += f"; {filtered} lain disaring (bukan peran data, terlalu senior, dll.)"
    return (f"💼 Belum ada lowongan baru yang cocok. 24 jam terakhir: {detail}.\n"
            'Kalau siang nanti ada yang masuk, tetap saya kabari. Cek sumber: "cek lowongan".')


def latest_digest_date(s: Session) -> date | None:
    return s.scalar(select(func.max(JobListing.digest_date)))


def digest_view(s: Session, now: datetime) -> str:
    d = latest_digest_date(s)
    today = today_wib(now)
    waiting = len(_candidates(s, today, DIGEST_MIN, None, 100))
    if d is None:
        msg = "Belum ada digest lowongan."
        if waiting:
            msg += f" {waiting} lowongan cocok menunggu digest berikutnya (Senin-Sabtu 08.00)."
        return msg + '\nCek sumber: "cek lowongan". Skor 50-69: "lowongan lain".'
    rows = list(s.scalars(select(JobListing).where(JobListing.digest_date == d).order_by(JobListing.digest_no)))
    lines = [f"💼 Digest {tgl(d)} ({len(rows)})", ""]
    lines += [listing_block(j, str(j.digest_no)) + "\n" for j in rows]
    if waiting:
        lines.append(f"{waiting} lowongan cocok lain menunggu digest berikutnya.")
    lines.append('Balas "simpan 2" / "lamar 1" / "abaikan 3". Skor 50-69: "lowongan lain".')
    return "\n".join(lines)


def others_view(s: Session, now: datetime) -> str:
    rows = _candidates(s, today_wib(now), KEEP_MIN, SEND_MIN, 10)
    if not rows:
        return "Nggak ada lowongan skor 50-69 yang belum dilihat."
    lines = [f"📂 Lowongan skor 50-69 ({len(rows)})", ""]
    lines += [listing_block(j, f"#{j.id}") + "\n" for j in rows]
    lines.append('Balas pakai nomor #, mis. "simpan #12" atau "abaikan #12".')
    return "\n".join(lines)


def saved_view(s: Session) -> str:
    rows = list(s.scalars(select(JobListing).where(JobListing.status.in_(("saved", "applied", "interview")))
                          .order_by(JobListing.status_at.desc().nulls_last()).limit(20)))
    if not rows:
        return 'Belum ada lowongan yang disimpan/dilamar. Dari digest, balas mis. "simpan 2".'
    lines = [f"🗂️ Daftar lamaran ({len(rows)})", ""]
    for status in ("interview", "applied", "saved"):
        group = [j for j in rows if j.status == status]
        if group:
            lines.append(f"[{STATUS_LABEL[status]}]")
            lines += [f"#{j.id} {j.title} — {j.company or '?'}\n   🔗 {clean_url(j.url) or j.url or '-'}" for j in group]
    lines.append('\nUbah: "wawancara #12", "ditolak #12", "lamar #12".')
    return "\n".join(lines)


def stats_view(s: Session, now: datetime, sources: dict[str, bool]) -> str:
    from app.models import JobEmail, JobRun

    since = now - timedelta(days=7)
    rows = s.execute(select(JobListing.source, JobListing.stage, func.count())
                     .where(JobListing.found_at >= since).group_by(JobListing.source, JobListing.stage)).all()
    per: dict[str, dict[str, int]] = {}
    for src, stage, n in rows:
        per.setdefault(src, {})[stage] = n
    lines = ["🔎 Sumber lowongan (7 hari)"]
    lines.append("Aktif: " + ", ".join(f"{k} {'✅' if v else '❌'}" for k, v in sources.items()))
    if per:
        for src, st in sorted(per.items()):
            lines.append(f"• {src}: {sum(st.values())} baru (lolos filter {st.get('new', 0) + st.get('scored', 0)}, "
                         f"ditolak {st.get('filtered', 0)})")
    else:
        lines.append("Belum ada lowongan masuk.")
    waiting = s.scalar(select(func.count()).select_from(JobListing).where(JobListing.stage == "new")) or 0
    pending = s.scalar(select(func.count()).select_from(JobEmail).where(JobEmail.status == "pending")) or 0
    errors = s.scalar(select(func.count()).select_from(JobEmail).where(JobEmail.status == "error")) or 0
    last_gmail = s.scalar(select(func.max(JobRun.ran_at)).where(JobRun.key.like("gmail:%")))
    lines.append(f"Menunggu skor: {waiting} · email antre: {pending}" + (f" · email gagal: {errors}" if errors else ""))
    if last_gmail is not None:
        lines.append(f"Gmail terakhir dicek: {today_wib(last_gmail).strftime('%d/%m')} {_wib_hm(last_gmail)} WIB")
    return "\n".join(lines)


def _wib_hm(dt: datetime) -> str:
    from app.finance.fmt import WIB

    return dt.astimezone(WIB).strftime("%H.%M")


# --- status pilihan pengguna (J-08) ---------------------------------------------------


def resolve_refs(s: Session, refs: list[str]) -> tuple[list[JobListing], list[str]]:
    """'2' = nomor di digest terakhir; '#12' = id lowongan. Mengembalikan (lowongan, ref tak dikenal)."""
    d = latest_digest_date(s)
    found: list[JobListing] = []
    bad: list[str] = []
    for ref in refs:
        j = None
        if ref.startswith("#"):
            j = s.get(JobListing, int(ref[1:]))
        elif d is not None:
            j = s.scalar(select(JobListing).where(JobListing.digest_date == d, JobListing.digest_no == int(ref)))
        if j is None:
            bad.append(ref)
        elif j not in found:
            found.append(j)
    return found, bad


def set_status(ctx: Ctx, refs: list[str], status: str, when: "When | None" = None) -> str:
    """J-08 + J-10: ubah status; bila ada tanggal (tenggat/wawancara), buat to-do per lowongan (satu grup undo)."""
    s = ctx.session
    jobs, bad = resolve_refs(s, refs)
    if not jobs:
        hint = "Nomor itu nggak ada di digest terakhir." if latest_digest_date(s) else "Belum ada digest lowongan."
        return f'{hint} Untuk lowongan di luar digest pakai #id, mis. "simpan #12" (lihat "lowongan lain").'
    lines = []
    for j in jobs:
        before = {"status": j.status, "status_at": j.status_at.isoformat() if j.status_at else None}
        j.status, j.status_at = status, ctx.now
        log_action(ctx, "job_listing", j.id, "update", before, {"status": status})
        lines.append(f"• {j.title} — {j.company or '?'}")
    s.flush()
    icon = {"saved": "📌", "applied": "📨", "interview": "🗣️", "rejected": "🙏", "ignored": "🙈"}[status]
    out = [f"{icon} {STATUS_LABEL[status].capitalize()}:", *lines]
    if bad:
        out.append(f"(Nggak ketemu: {', '.join(bad)})")
    if when is not None and status in ("rejected", "ignored"):
        out.append("(Tanggalnya kuabaikan: lowongan ini nggak dilanjutkan.)")
        when = None
    if when is not None:
        return "\n".join(out) + "\n\n" + deadline_tasks(ctx, jobs, status, when)
    if status == "applied":
        out.append('Semoga lolos! Kalau dipanggil, balas "wawancara <nomor> <tanggal jam>".')
    elif status == "saved":
        out.append('Mau diingatkan tenggatnya? Balas mis. "simpan <nomor> tenggat 15 Des".')
    out.append(UNDO_HINT)
    return "\n".join(out)


def deadline_tasks(ctx: Ctx, jobs: list[JobListing], status: str, when: "When") -> str:
    """J-10: tenggat lamaran / jadwal wawancara -> to-do (muncul di ringkasan pagi; berjam -> pengingat)."""
    from app.tasks.parsing import TaskDraft, default_date_for_time
    from app.tasks.service import add_tasks

    day = when.date
    if day is None and when.time is not None:
        day = default_date_for_time(when.time, ctx.now.astimezone(WIB), when.day_shift)
    if day is not None and day < ctx.today:
        return f"⚠️ Tanggal {tgl(day)} sudah lewat, jadi nggak kubikin to-do. {UNDO_HINT}"
    prefix = "Wawancara" if status == "interview" else "Tenggat lamaran"
    drafts = [TaskDraft(f"{prefix}: {j.title} — {j.company or '?'}"[:150], day, when.time,
                        notes=clean_url(j.url) or None) for j in jobs]
    return add_tasks(ctx, drafts)


# --- undo ---------------------------------------------------------------------------


def revert_job(s: Session, a: ActionLog) -> str | None:
    before = a.before_json or {}
    if a.entity == "job_listing":
        j = s.get(JobListing, a.entity_id)
        if j is None:
            return None
        j.status = before.get("status") or "new"
        j.status_at = datetime.fromisoformat(before["status_at"]) if before.get("status_at") else None
        return f"• Lowongan {j.title}: status kembali {STATUS_LABEL.get(j.status, j.status)}"
    if a.entity == "job_profile":
        row = s.get(JobProfile, 1)
        if a.before_json is None:
            if row is not None:
                s.delete(row)
            return "• Profil kerja kembali ke bawaan"
        if row is None:
            row = JobProfile(id=1)
            s.add(row)
        row.summary = before.get("summary") or None
        row.skills = before.get("skills")
        row.target_roles = before.get("target_roles")
        row.preferences = before.get("preferences")
        return "• Profil kerja dikembalikan"
    return None
