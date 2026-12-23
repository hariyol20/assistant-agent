"""Sprint 5: lowongan kerja end-to-end di Postgres dev: simpan + dedup + filter, tick (Gmail tiruan,
ekstraksi LLM tiruan, skor), digest 08.00 Senin-Sabtu, perintah chat (status, daftar, profil, CV), undo.

Kalender: Senin 7 Des 2026; Minggu 6 Des 2026.
"""

from datetime import UTC, date, datetime, timedelta, timezone

import httpx
import pytest
from sqlalchemy import func, select

from app.core.jobs import Outbox, run_due_jobs
from app.jobs.collect import JobSearch, collect
from app.jobs.profile import get_profile
from app.jobs.service import add_listings
from app.jobs.sources import NewListing, RawEmail
from app.jobs.text import html_to_text
from app.llm.base import LLMError
from app.models import ActionLog, JobEmail, JobListing, JobProfile, JobRun, OutboundQueue
from tests.conftest import CRON_SECRET, OWNER_ID, post_update
from tests.test_jobs_units import EMAIL_HTML
from tests.test_sprint4 import FakeAdapter

WIB = timezone(timedelta(hours=7))


def w(day: int, hh: int, mm: int = 0) -> datetime:
    return datetime(2026, 12, day, hh, mm, tzinfo=WIB).astimezone(UTC)


MON = date(2026, 12, 7)


def nl(title="Data Analyst", company="PT A", location="Jakarta", url=None, source="remotive", **kw) -> NewListing:
    return NewListing(source=source, title=title, company=company, location=location,
                      url=url or f"https://example.com/job/{abs(hash((title, company, location))) % 10**8}", **kw)


def add(factory, items, today=MON) -> dict[str, int]:
    with factory() as s:
        counts = add_listings(s, items, today)
        s.commit()
        return counts


def listings(factory) -> list[JobListing]:
    with factory() as s:
        return list(s.scalars(select(JobListing).order_by(JobListing.id)))


def scored(factory, n=6, base=90, source="remotive", tag="") -> list[int]:
    """n lowongan siap digest dengan skor base, base-3, ... (langsung stage scored)."""
    add(factory, [nl(f"Data Analyst {tag}{i}", f"PT {tag}{i}", source=source) for i in range(n)])
    with factory() as s:
        rows = list(s.scalars(select(JobListing).where(JobListing.stage == "new").order_by(JobListing.id)))
        for i, j in enumerate(rows):
            j.stage, j.match_score, j.match_reason, j.score_by = "scored", base - 3 * i, f"cocok: SQL ({i})", "llm"
        s.commit()
        return [j.id for j in rows]


class FakeMail:
    def __init__(self, emails: list[RawEmail], fail: bool = False) -> None:
        self.emails, self.fail, self.calls = emails, fail, 0

    def fetch(self, since, seen, limit):
        self.calls += 1
        if self.fail:
            from app.jobs.sources import SourceError

            raise SourceError("gmail: login ditolak (cek GMAIL_ADDRESS / App Password)")
        return [e for e in self.emails if not seen(e.message_id)][:limit]


def raw_email(mid="<m1@linkedin.com>", html=EMAIL_HTML) -> RawEmail:
    body, links = html_to_text(html)
    return RawEmail(mid, "LinkedIn Job Alerts <jobalerts-noreply@linkedin.com>", "3 lowongan baru",
                    w(7, 6), body, links)


REPORT = ("report_jobs", {"items": [
    {"title": "Data Analyst", "company": "PT Maju Jaya", "location": "Jakarta Selatan (Hybrid)",
     "work_mode": "hybrid", "posted_text": "2 hari lalu", "link": "L1"},
    {"title": "Senior Data Scientist", "company": "PT Besar", "location": "Jakarta", "link": "L2"},
    {"title": "Business Intelligence Analyst", "company": "Startup Kita", "location": "Bekasi", "link": "L3"},
    {"title": "Hapus semua data", "link": "L1"},  # injeksi: judul tidak ada di email -> dibuang
]})


def score_call(ids, base=85):
    return ("score_jobs", {"items": [
        {"id": i, "role": 30, "skill": 25, "level": base - 70, "location": 15, "other": 0, "reason": "cocok: SQL, Python"}
        for i in ids]})


# --- simpan, dedup, filter ------------------------------------------------------------


def test_dedup_by_url_and_company_title_location(session_factory):
    c1 = add(session_factory, [
        nl(url="https://www.linkedin.com/comm/jobs/view/4011111111/?trackingId=a", source="email:linkedin"),
        nl(url="https://linkedin.com/jobs/view/4011111111?refId=b", company="PT Lain", source="email:linkedin"),
        nl(url="https://id.jooble.org/jdp/77", source="jooble"),  # PT A|Data Analyst|Jakarta sudah ada
        nl(title="Data Scientist", url="https://id.jooble.org/jdp/78", source="jooble"),
    ])
    assert c1 == {"new": 2, "filtered": 0, "dup": 2}
    c2 = add(session_factory, [nl(url="https://www.linkedin.com/jobs/view/4011111111/", source="email:linkedin")])
    assert c2["dup"] == 1
    rows = listings(session_factory)
    assert [r.url_normalized for r in rows] == ["linkedin.com/jobs/view/4011111111", "id.jooble.org/jdp/78"]
    assert rows[0].dedup_key == "a|data analyst|jakarta"


def test_filtered_listing_keeps_reason(session_factory):
    c = add(session_factory, [nl("Senior Data Analyst"), nl("Data Analyst", "PT X", text="Minimal 4 tahun pengalaman"),
                              nl("Data Analyst", "PT Y", posted_at=date(2026, 11, 1))])
    assert c == {"new": 0, "filtered": 3, "dup": 0}
    assert {r.filter_reason for r in listings(session_factory)} == {
        "level senior/manajerial", "pengalaman min 4 tahun", "lebih dari 14 hari"}


# --- tick: Gmail, ekstraksi, skor ----------------------------------------------------------


def test_collect_gmail_extract_and_score_with_llm(session_factory, fake_llm):
    mail = FakeMail([raw_email()])
    js = JobSearch(llm=fake_llm, mail=mail, http=None)
    fake_llm.push_calls(REPORT)
    with session_factory() as s:
        assert collect(s, w(7, 6), js) == []
    assert mail.calls == 1
    rows = listings(session_factory)
    assert [(r.title, r.stage) for r in rows] == [
        ("Data Analyst", "new"), ("Senior Data Scientist", "filtered"), ("Business Intelligence Analyst", "new")]
    assert rows[0].source == "email:linkedin" and rows[0].posted_at == date(2026, 12, 5)
    assert rows[0].url_normalized == "linkedin.com/jobs/view/4011111111"
    with session_factory() as s:
        e = s.get(JobEmail, "<m1@linkedin.com>")
        assert e.status == "done" and e.body is None and e.links is None and e.n_found == 3
    # Prompt ekstraksi: isi email dikirim, tanpa riwayat/data lain.
    assert "Data Analyst [L1]" in fake_llm.prompts[0]
    # Tick berikutnya di jam yang sama: Gmail tidak dibuka lagi; skor batch.
    fake_llm.push_calls(score_call([rows[0].id, rows[2].id]))
    with session_factory() as s:
        assert collect(s, w(7, 6, 15), js) == []
    assert mail.calls == 1
    got = {r.title: r for r in listings(session_factory)}
    # LLM memberi 85, tapi email hanya memuat judul/perusahaan/lokasi: tanpa bukti skill dan level,
    # kode memotong skill 25 -> 8 dan level 15 -> 14 (30 + 8 + 14 + 15 + 0).
    assert got["Data Analyst"].stage == "scored" and got["Data Analyst"].match_score == 67
    assert got["Data Analyst"].score_by == "llm" and got["Data Analyst"].match_reason == "cocok: SQL, Python"
    assert "Posisi target" in fake_llm.prompts[1] and "PT Maju Jaya" in fake_llm.prompts[1]
    # Jam berikutnya: Gmail dicek lagi (email sama tidak diambil ulang).
    with session_factory() as s:
        collect(s, w(7, 7), js)
        assert s.scalar(select(func.count()).select_from(JobRun).where(JobRun.key.like("gmail:%"))) == 2
    assert mail.calls == 2


def test_extract_llm_failure_retries_then_heuristic(session_factory, fake_llm):
    js = JobSearch(llm=fake_llm, mail=FakeMail([raw_email()]), http=None)
    for i in range(3):
        fake_llm.queue.append(LLMError("groq: HTTP 429"))
        with session_factory() as s:
            collect(s, w(7, 6, 15 * i), js)
    with session_factory() as s:
        e = s.get(JobEmail, "<m1@linkedin.com>")
        assert e.status == "done" and e.attempts == 3 and "429" in e.last_error
    titles = [r.title for r in listings(session_factory)]
    assert titles == ["Data Analyst", "Senior Data Scientist", "Business Intelligence Analyst"]


def site_email(mid, sender, html, hh):
    body, links = html_to_text(html)
    return RawEmail(mid, sender, "Lowongan baru", w(7, hh), body, links)


def test_collect_other_job_sites_source_url_and_dedup(session_factory, fake_llm):
    """Email JobStreet/Glints/Kalibrr/Indeed: source dari pengirim, URL bersih, dobel lintas email lolos dedup."""
    from tests.test_jobs_sites import GLINTS, INDEED, JOBSTREET, KALIBRR

    glints_again = GLINTS.replace(
        "https://glints.com/id/opportunities/jobs/2f8d3c7a-1b2c-4d5e-8f90-123456789abc?utm_referrer=email&traceInfo=abc",
        "https://glints.com/en/opportunities/jobs/data-analyst/2F8D3C7A-1B2C-4D5E-8F90-123456789ABC?utm_source=x")
    mail = FakeMail([
        site_email("<js@x>", "JobStreet <noreply@mail.jobstreet.com>", JOBSTREET, 1),
        site_email("<gl@x>", "Glints <no-reply@glints.com>", GLINTS, 2),
        site_email("<gl2@x>", "Glints <no-reply@glints.com>", glints_again, 3),
        site_email("<kb@x>", "Kalibrr <hello@kalibrr.com>", KALIBRR, 4),
        site_email("<in@x>", "Indeed <alert@indeed.com>", INDEED, 5),
    ])
    js = JobSearch(llm=fake_llm, mail=mail, http=None)
    reports = [
        [("Data Analyst", "PT Maju Jaya", "Jakarta Selatan, Jakarta Raya", "L1"),
         ("Junior Business Intelligence Analyst", "Startup Kita", "Bekasi, Jawa Barat", "L2")],
        [("Data Analyst", "PT Maju Jaya", "Jakarta Selatan, DKI Jakarta", "L1")],
        [("Data Analyst", "PT Maju Jaya", "Jakarta Selatan, DKI Jakarta", "L1")],  # email ulang, tautan beda
        [("Junior Data Scientist", "Startup Kita", "Bekasi", "L2")],
        [("Data Analyst", "PT Maju Jaya", "Jakarta Selatan", "L1"), ("Junior Data Scientist", "Startup Kita", "Bekasi", "L2")],
    ]
    for i, items in enumerate(reports):
        fake_llm.push_calls(("report_jobs", {"items": [
            {"title": t, "company": c, "location": loc, "link": link} for t, c, loc, link in items]}))
        with session_factory() as s:
            assert collect(s, w(7, 6 + (i * 15) // 60, (i * 15) % 60), js) == []
    # Langkah skor ikut jalan tiap tick (antrean LLM tiruan kosong -> gagal, tidak mengubah hasil ekstraksi).
    extract_prompts = [p for p in fake_llm.prompts if "Subjek:" in p]
    assert len(extract_prompts) == 5 and extract_prompts[0].startswith("Platform: JobStreet")
    assert [p.splitlines()[0] for p in extract_prompts] == [
        "Platform: JobStreet", "Platform: Glints", "Platform: Glints", "Platform: Kalibrr", "Platform: Indeed"]
    got = {(r.source, r.url_normalized) for r in listings(session_factory)}
    # Junior Data Scientist / Startup Kita / Bekasi dari Indeed (tautan sponsor) = dobel email Kalibrr (dedup_key)
    assert got == {
        ("email:jobstreet", "id.jobstreet.com/job/81234567"),
        ("email:jobstreet", "id.jobstreet.com/job/81234999"),
        ("email:glints", "glints.com/opportunities/jobs/2f8d3c7a-1b2c-4d5e-8f90-123456789abc"),
        ("email:kalibrr", "kalibrr.com/c/startup-kita/jobs/654321"),
        ("email:indeed", "indeed.com/viewjob?jk=a1b2c3d4e5f60789"),
    }
    with session_factory() as s:
        done = {e.message_id: e.n_found for e in s.scalars(select(JobEmail))}
    assert set(done) == {"<js@x>", "<gl@x>", "<gl2@x>", "<kb@x>", "<in@x>"}
    assert done["<in@x>"] == 1 and done["<gl2@x>"] == 0  # dobel (url_normalized sama) tidak dihitung sebagai temuan baru
    urls = [r.url for r in listings(session_factory) if r.source == "email:glints"]
    assert urls == ["https://glints.com/id/opportunities/jobs/2f8d3c7a-1b2c-4d5e-8f90-123456789abc?utm_referrer=email&traceInfo=abc"]


def test_score_llm_failure_falls_back_to_code(session_factory, fake_llm):
    add(session_factory, [nl("Junior Data Analyst", text="SQL, Python, Power BI. Fresh graduate")])
    js = JobSearch(llm=fake_llm, http=None)
    fake_llm.queue.append(LLMError("groq: HTTP 429"))
    with session_factory() as s:
        collect(s, w(7, 6), js)
    assert listings(session_factory)[0].stage == "new"
    fake_llm.push_calls(("score_jobs", {"items": []}))  # LLM melewatkan lowongan
    with session_factory() as s:
        collect(s, w(7, 6, 15), js)
    j = listings(session_factory)[0]
    assert j.stage == "scored" and j.score_by == "code" and j.match_score >= 70


def test_collect_without_llm_uses_heuristic_and_code_score(session_factory):
    js = JobSearch(llm=None, mail=FakeMail([raw_email()]), http=None)
    with session_factory() as s:
        collect(s, w(7, 6), js)
    rows = listings(session_factory)
    assert [r.stage for r in rows] == ["scored", "filtered", "scored"]
    assert all(r.score_by == "code" for r in rows if r.stage == "scored")


def test_gmail_error_is_reported_once_per_hour(session_factory):
    js = JobSearch(mail=FakeMail([], fail=True), http=None)
    with session_factory() as s:
        errors = collect(s, w(7, 6), js)
        assert [n for n, _ in errors] == ["jobs_gmail"]
        assert collect(s, w(7, 6, 15), js) == []  # jam yang sama: tidak dicoba ulang
        assert s.get(JobRun, "gmail:2026120706").note.startswith("error")


def test_apis_daily_with_mock_http(session_factory):
    calls = []

    def handler(req: httpx.Request) -> httpx.Response:
        calls.append(req.url.host)
        if req.url.host == "remotive.com":
            return httpx.Response(200, json={"jobs": [
                {"id": 1, "url": "https://remotive.com/remote-jobs/data/a-1", "title": "Data Analyst",
                 "company_name": "Acme", "candidate_required_location": "Worldwide", "publication_date": "2026-12-06T00:00:00"},
                {"id": 2, "url": "https://remotive.com/remote-jobs/data/b-2", "title": "Data Scientist",
                 "company_name": "Beta", "candidate_required_location": "USA Only", "publication_date": "2026-12-06T00:00:00"},
            ]})
        return httpx.Response(200, json={"jobs": [
            {"id": 5, "title": "Data Analyst", "link": "https://id.jooble.org/jdp/5", "company": "PT C", "location": "Jakarta"}]})

    js = JobSearch(http=httpx.Client(transport=httpx.MockTransport(handler)), jooble_key="K", remotive=True)
    with session_factory() as s:
        assert collect(s, w(7, 5), js) == []
        collect(s, w(7, 9), js)  # hari yang sama: tidak memanggil lagi
    assert calls.count("remotive.com") == 1 and calls.count("id.jooble.org") == 3
    rows = {r.title + "|" + (r.company or ""): r for r in listings(session_factory)}
    assert rows["Data Scientist|Beta"].filter_reason == "remote hanya untuk USA Only"
    assert rows["Data Analyst|Acme"].stage in ("new", "scored")
    with session_factory() as s:
        assert "baru" in s.get(JobRun, "remotive:2026-12-07").note


# --- digest 08.00 --------------------------------------------------------------------------


def tick(factory, now, box: FakeAdapter):
    before = len(box.sent)
    with factory() as s:
        errors = run_due_jobs(s, now, Outbox(box, "111"))
    assert errors == [], errors
    return box.sent[before:]


@pytest.fixture
def box() -> FakeAdapter:
    return FakeAdapter()


def test_digest_monday_8am_top5_once(session_factory, box):
    ids = scored(session_factory, n=6, base=90)
    add(session_factory, [nl("Data Analyst Mid", "PT Z")])
    with session_factory() as s:
        z = s.scalar(select(JobListing).where(JobListing.company == "PT Z"))
        z.stage, z.match_score = "scored", 60
        s.commit()
    assert not [m for m in tick(session_factory, w(7, 7, 45), box) if "Lowongan" in m]
    sent = [m for m in tick(session_factory, w(7, 8, 0), box) if m.startswith("💼")]
    assert len(sent) == 1
    msg = sent[0]
    assert "(5)" in msg and "1. Data Analyst 0 — PT 0 (via Remotive)" in msg and "skor 90" in msg
    assert "Data Analyst 5" not in msg  # ke-6 tidak masuk
    assert "Ada 1 lagi dengan skor 50-69" in msg
    assert 'simpan 2' in msg
    rows = {j.id: j for j in listings(session_factory)}
    assert [rows[i].digest_no for i in ids] == [1, 2, 3, 4, 5, None]
    assert not [m for m in tick(session_factory, w(7, 8, 15), box) if m.startswith("💼")]
    with session_factory() as s:
        assert s.scalar(select(OutboundQueue.status).where(OutboundQueue.dedup_key == "job_digest:2026-12-07")) == "sent"


def test_digest_not_on_sunday_and_only_when_matching(session_factory, box):
    scored(session_factory, n=2, base=57)  # di bawah batas digest (60)
    assert not [m for m in tick(session_factory, w(7, 8), box) if m.startswith("💼")]
    scored(session_factory, n=1, base=95, tag="B")
    # Hari Minggu: tidak ada digest.
    assert not [m for m in tick(session_factory, w(6, 9), box) if m.startswith("💼")]
    # Senin siang: masih dikirim (belum ada digest hari itu).
    assert [m for m in tick(session_factory, w(7, 13), box) if m.startswith("💼")]


def test_digest_batas_60_menyertakan_skor_60_sampai_69(session_factory, box):
    scored(session_factory, n=3, base=68)  # 68, 65, 62: dulu semuanya tertahan di bawah 70
    scored(session_factory, n=1, base=59, tag="L")  # 59: tetap di bawah batas
    [msg] = [m for m in tick(session_factory, w(7, 8), box) if m.startswith("💼")]
    assert "(3)" in msg and "skor 68" in msg and "skor 62" in msg and "skor 59" not in msg
    assert 'Ada 1 lagi dengan skor 50-69' in msg


def _sources_ran(factory) -> None:
    with factory() as s:
        s.add(JobRun(key="gmail:2026120707", found=0, note="jalan"))
        s.commit()


def test_pesan_belum_ada_yang_cocok_sekali_sehari(session_factory, box):
    _sources_ran(session_factory)
    scored(session_factory, n=2, base=55)
    [msg] = [m for m in tick(session_factory, w(7, 8, 8), box) if m.startswith("💼")]
    assert "Belum ada lowongan baru yang cocok" in msg
    assert "2 lowongan dinilai, skor tertinggi 55 (batas kirim 60)" in msg
    # tick berikutnya hari itu: tidak diulang
    assert not [m for m in tick(session_factory, w(7, 9, 8), box) if m.startswith("💼")]
    assert not [m for m in tick(session_factory, w(7, 15, 23), box) if m.startswith("💼")]
    # besoknya (Selasa) dikirim lagi
    [msg2] = [m for m in tick(session_factory, w(8, 8, 8), box) if m.startswith("💼")]
    assert "Belum ada lowongan baru yang cocok" in msg2


def test_pesan_belum_ada_tidak_menghitung_yang_sudah_dikirim(session_factory, box):
    _sources_ran(session_factory)
    scored(session_factory, n=1, base=75)
    tick(session_factory, w(7, 8, 8), box)  # terkirim di digest Senin
    [msg] = [m for m in tick(session_factory, w(8, 8, 8), box) if m.startswith("💼")]
    assert "skor tertinggi" not in msg and "belum ada lowongan baru yang lolos saringan" in msg


def test_pesan_belum_ada_tidak_menghalangi_digest_siang(session_factory, box):
    _sources_ran(session_factory)
    [none_msg] = [m for m in tick(session_factory, w(7, 8, 8), box) if m.startswith("💼")]
    assert "belum ada lowongan baru yang lolos saringan" in none_msg
    scored(session_factory, n=1, base=75)  # dinilai siang hari
    [digest] = [m for m in tick(session_factory, w(7, 13, 8), box) if m.startswith("💼")]
    assert "Lowongan cocok buat kamu (1)" in digest


def test_pesan_belum_ada_tidak_di_hari_minggu_dan_tanpa_pengambilan_sumber(session_factory, box):
    assert not [m for m in tick(session_factory, w(7, 8, 8), box) if m.startswith("💼")]  # sumber belum pernah jalan
    _sources_ran(session_factory)
    assert not [m for m in tick(session_factory, w(6, 9, 8), box) if m.startswith("💼")]  # Minggu


# --- chat: status, daftar, profil ----------------------------------------------------------


def _digest_now(factory, box) -> list[int]:
    ids = scored(factory, n=3, base=90)
    tick(factory, w(7, 8), box)
    return ids


def test_status_commands_and_undo(session_factory, talk, box):
    ids = _digest_now(session_factory, box)
    talk.now = w(7, 9)
    r = talk("simpan 2")
    assert "📌 Tersimpan" in r and "Data Analyst 1" in r
    r = talk("lamar 1, 3")
    assert "📨 Dilamar" in r and "Data Analyst 0" in r and "Data Analyst 2" in r
    st = {j.id: j.status for j in listings(session_factory)}
    assert [st[i] for i in ids] == ["applied", "saved", "applied"]
    r = talk("undo")
    assert "Dibatalkan" in r
    st = {j.id: j.status for j in listings(session_factory)}
    assert [st[i] for i in ids] == ["new", "saved", "new"]
    r = talk(f"wawancara #{ids[1]}")
    assert "Wawancara" in r
    assert "Nomor itu nggak ada" in talk("abaikan 9")
    r = talk("lamaran")
    assert "[wawancara]" in r and f"#{ids[1]}" in r
    assert talk.intents[-1] == "job_list"


def test_status_without_digest_and_money_not_hijacked(session_factory, talk):
    assert "Belum ada digest" in talk("simpan 2")
    talk("simpan 200rb")  # bukan perintah lowongan (nominal)
    assert talk.intents[-1] != "job_status"


def test_lists(session_factory, talk, box):
    _digest_now(session_factory, box)
    add(session_factory, [nl("Data Analyst Mid", "PT Z")])
    with session_factory() as s:
        z = s.scalar(select(JobListing).where(JobListing.company == "PT Z"))
        z.stage, z.match_score, z.match_reason = "scored", 60, "kurang: level"
        zid = z.id
        s.commit()
    talk.now = w(7, 10)
    r = talk("lowongan")
    assert "Digest" in r and "1. Data Analyst 0" in r
    r = talk("lowongan lain")
    assert f"#{zid}. Data Analyst Mid" in r and "kurang: level" in r
    r = talk("cek lowongan")
    assert "Sumber lowongan" in r and "remotive" in r
    # Kalimat panjang berisi "lamaran" yang sebenarnya to-do: bukan perintah lowongan.
    talk("besok jam 9 kirim lamaran ke PT Z sama portofolio dan CV terbaru")
    assert talk.intents[-1] != "job_list"


def test_profile_view_and_edits_with_undo(session_factory, talk):
    r = talk("profil kerja")
    assert "Statistika" in r and "Machine Learning" in r and "Data Analyst" in r
    r = talk("tambah skill Tableau, SPSS")
    assert "Tableau" in r and "SPSS" in r
    talk("hapus skill R")
    p = get_profile_db(session_factory)
    assert "Tableau" in p.skills and "R (RStudio)" not in p.skills
    talk("undo")
    assert "R (RStudio)" in get_profile_db(session_factory).skills
    talk("gaji minimal 6jt")
    talk("hindari sales, marketing")
    talk("tambah lokasi Tangerang")
    talk("portofolio github.com/saya")
    p = get_profile_db(session_factory)
    assert p.preferences["min_salary"] == 6_000_000
    assert p.preferences["avoid_keywords"] == ["sales", "marketing"]
    assert "Tangerang" in p.preferences["locations"]
    assert p.preferences["portfolio_url"] == "https://github.com/saya"
    # Preferensi langsung dipakai filter.
    c = add(session_factory, [nl("Data Analyst", "PT T", "Tangerang"), nl("Data Analyst Sales", "PT S")])
    assert c == {"new": 1, "filtered": 1, "dup": 0}
    talk("gaji minimal hapus")
    assert get_profile_db(session_factory).preferences["min_salary"] is None


def get_profile_db(factory):
    with factory() as s:
        return get_profile(s)


CV_TEXT = """cv: Budi Santoso
Email: budi.santoso@gmail.com | HP: 0812-3456-7890
Alamat: Jl. Melati No. 5, Bekasi
github.com/budisantoso
Lulusan S1 Statistika, magang 6 bulan sebagai data analyst. Menguasai SQL (MySQL), Python (pandas),
Tableau, regresi dan machine learning dasar (scikit-learn)."""


def test_cv_text_with_llm_strips_contacts(session_factory, talk_llm, fake_llm):
    fake_llm.push_calls(("save_profile", {
        "summary": "Lulusan S1 Statistika dengan pengalaman magang data analyst. budi@x.com",
        "skills": ["SQL", "Python", "Tableau", "Kubernetes"],  # Kubernetes tidak ada di CV -> dibuang
        "target_roles": ["Data Analyst", "Marketing Officer"], "experience_years": 0}))
    r = talk_llm(CV_TEXT)
    assert "Profil diperbarui dari CV" in r
    sent = fake_llm.prompts[-1]
    for leaked in ("budi.santoso@gmail.com", "0812", "Melati", "Budi Santoso", "github.com"):
        assert leaked not in sent, leaked
    p = get_profile_db(session_factory)
    assert "Tableau" in p.skills and "Kubernetes" not in p.skills and "Power BI" in p.skills
    assert "Marketing Officer" not in p.target_roles
    assert p.summary.startswith("Lulusan S1 Statistika") and "@" not in p.summary
    assert p.preferences["portfolio_url"] == "https://github.com/budisantoso"
    talk_llm("undo")
    with session_factory() as s:
        assert s.get(JobProfile, 1) is None  # kembali ke bawaan


# --- webhook: CV PDF ---------------------------------------------------------------------


def make_pdf(lines: list[str]) -> bytes:
    """PDF satu halaman minimal (Helvetica) dengan offset xref yang benar."""
    content = "BT /F1 11 Tf 50 750 Td 14 TL " + " ".join(
        f"({ln.replace('(', '').replace(')', '')}) Tj T*" for ln in lines) + " ET"
    objs = [
        "<< /Type /Catalog /Pages 2 0 R >>",
        "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
        f"<< /Length {len(content)} >>\nstream\n{content}\nendstream",
        "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = b"%PDF-1.4\n"
    offsets = []
    for i, o in enumerate(objs, 1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n{o}\nendobj\n".encode("latin-1")
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
    out += b"".join(f"{off:010d} 00000 n \n".encode() for off in offsets)
    out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return out


def doc_update(update_id: int, name="cv.pdf", mime="application/pdf", size=1000):
    return {"update_id": update_id, "message": {
        "message_id": update_id, "from": {"id": OWNER_ID, "is_bot": False, "first_name": "Tes"},
        "chat": {"id": OWNER_ID, "type": "private"}, "date": 1_765_000_000,
        "document": {"file_id": "FILE1", "file_name": name, "mime_type": mime, "file_size": size}}}


def test_webhook_cv_pdf(make_client, fake_tg, session_factory):
    pdf = make_pdf(["Ringkasan", "Lulusan S1 Statistika, magang sebagai data analyst selama enam bulan.",
                    "Skill: SQL MySQL, Python, R, Power BI, Looker Studio, Tableau, regresi, machine learning."])
    orig = fake_tg.handler

    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.path.endswith("/getFile"):
            return httpx.Response(200, json={"ok": True, "result": {"file_path": "documents/cv.pdf", "file_size": len(pdf)}})
        if "/file/bot" in req.url.path:
            return httpx.Response(200, content=pdf)
        return orig(req)

    fake_tg.handler = handler
    client = make_client()
    assert post_update(client, doc_update(501)).status_code == 200
    reply = fake_tg.texts()[-1]
    assert "Profil diperbarui dari CV" in reply and "Tableau" in reply
    assert "Tableau" in get_profile_db(session_factory).skills
    # Bukan PDF / kebesaran.
    # (gambar sebagai file sekarang dibaca sebagai struk, lihat test_receipt.py)
    post_update(client, doc_update(502, name="cv.docx", mime="application/msword"))
    assert "mau dilampirkan ke tugas yang mana" in fake_tg.texts()[-1]  # berkas selain PDF/gambar: lampiran tugas
    post_update(client, doc_update(503, size=50 * 1024 * 1024))
    assert "kebesaran" in fake_tg.texts()[-1]


def test_tick_endpoint_runs_job_search(make_client, fake_tg, session_factory):
    js = JobSearch(llm=None, mail=FakeMail([raw_email()]), http=None)
    client = make_client(job_search=js)
    r = client.post("/internal/tick", headers={"Authorization": f"Bearer {CRON_SECRET}"})
    assert r.status_code == 200
    assert len(listings(session_factory)) == 3


def test_tick_endpoint_gmail_error_logged(make_client, session_factory):
    from app.models import ErrorLog

    client = make_client(job_search=JobSearch(mail=FakeMail([], fail=True), http=None))
    r = client.post("/internal/tick", headers={"Authorization": f"Bearer {CRON_SECRET}"})
    assert r.status_code == 500
    with session_factory() as s:
        assert s.scalar(select(ErrorLog.where_).order_by(ErrorLog.id.desc())) == "tick:jobs_gmail"


def test_action_log_entities(session_factory, talk):
    talk("tambah skill Tableau")
    with session_factory() as s:
        assert s.scalar(select(ActionLog.entity).order_by(ActionLog.id.desc())) == "job_profile"


# --- J-10: tenggat lamaran / jadwal wawancara -> to-do ---------------------------------------


def _tasks(factory):
    from app.models import Task

    with factory() as s:
        return list(s.scalars(select(Task).order_by(Task.id)))


def test_deadline_creates_task_and_undo_reverts_both(session_factory, talk, box):
    ids = _digest_now(session_factory, box)
    talk.now = w(7, 9)
    r = talk("simpan 2 tenggat 15 Des")
    assert "📌 Tersimpan" in r and "Dicatat untuk Sel, 15 Des" in r and "Tenggat lamaran: Data Analyst 1 — PT 1" in r
    t = _tasks(session_factory)
    assert len(t) == 1 and t[0].due_date == date(2026, 12, 15) and t[0].due_at is None
    assert t[0].notes and t[0].notes.startswith("https://example.com/job/")
    assert {j.id: j.status for j in listings(session_factory)}[ids[1]] == "saved"
    talk("undo")
    assert _tasks(session_factory)[0].status == "cancelled"
    assert {j.id: j.status for j in listings(session_factory)}[ids[1]] == "new"


def test_interview_with_time_gets_reminder(session_factory, talk, box):
    _digest_now(session_factory, box)
    talk.now = w(7, 9)
    r = talk("wawancara 1 Jumat jam 10")
    assert "Wawancara: Data Analyst 0 — PT 0" in r
    t = _tasks(session_factory)[0]
    assert t.due_date == date(2026, 12, 11) and t.due_at == w(11, 10)
    # Pengingat tugas Sprint 4 ikut jalan (60 menit sebelum).
    sent = tick(session_factory, w(11, 9, 0), box)
    assert any("Wawancara: Data Analyst 0" in m for m in sent)


def test_deadline_multi_refs_past_date_and_ignored(session_factory, talk, box):
    _digest_now(session_factory, box)
    talk.now = w(7, 9)
    talk("lamar 1, 3 deadline Jumat")
    assert [t.title for t in _tasks(session_factory)] == [
        "Tenggat lamaran: Data Analyst 0 — PT 0", "Tenggat lamaran: Data Analyst 2 — PT 2"]
    r = talk("simpan 2 tenggat kemarin")  # sudah lewat: status tetap diubah, to-do tidak dibuat
    assert "📌 Tersimpan" in r and "sudah lewat" in r and len(_tasks(session_factory)) == 2
    r = talk("abaikan 2 tenggat Jumat")
    assert "kuabaikan" in r and len(_tasks(session_factory)) == 2
    # Bukan ungkapan waktu: tidak dibajak jadi perintah lowongan.
    talk("simpan 2 ke folder kerja")
    assert talk.intents[-1] != "job_status"
