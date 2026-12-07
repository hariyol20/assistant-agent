"""K-09 fase B3: angka dan halaman Lowongan (Postgres dev)."""

from datetime import UTC, date, datetime, time, timedelta

from app.finance.fmt import WIB
from app.jobs.report_data import job_data, source_label
from app.models import ErrorLog, JobEmail, JobListing, JobRun, Task
from app.web import charts
from app.web.modules import jobs as page

from .conftest import DEFAULT_NOW
from .test_web import sign_in, web  # noqa: F401  (fixture `web`)

NOW = DEFAULT_NOW  # 17 Des 2026 10.00 WIB
TODAY = date(2026, 12, 17)
LINK = "https://www.linkedin.com/jobs/view/111"


def listing(title, now, days_ago=0, source="email:linkedin", **extra) -> JobListing:
    return JobListing(source=source, title=title, found_at=now - timedelta(days=days_ago), **extra)


def seed(session_factory, now: datetime = NOW) -> None:
    with session_factory() as s:
        s.add_all([
            listing("Data Analyst", now, company="PT Maju", stage="scored", match_score=88, status="new",
                    match_reason="SQL cocok", url="https://www.linkedin.com/jobs/view/222/?trackingId=zz"),
            listing("BI Analyst", now, 1, stage="scored", match_score=75, status="saved", digest_date=TODAY,
                    status_at=now, url=LINK + "?utm_source=x", company="PT Satu"),
            listing("Research Analyst", now, 2, "email:jobstreet", stage="scored", match_score=60, status="new"),
            listing("Data Scientist", now, 3, "remotive", stage="scored", match_score=90, status="applied",
                    status_at=now - timedelta(days=1)),
            listing("Senior Analyst", now, 3, "remotive", stage="filtered", filter_reason="level senior/manajerial"),
            listing("Intern Data", now, 4, "jooble", stage="filtered", filter_reason="magang"),
            listing("Lead Data", now, 5, "email:glints", stage="filtered", filter_reason="level senior/manajerial"),
            listing("Antre Skor", now, 0, stage="new"),
            listing("Lama", now, 20, stage="scored", match_score=95, status="new"),
            listing("Jebakan", now, 40, stage="scored", match_score=40, status="interview", status_at=now,
                    url="javascript:alert(1)"),
            Task(title="Tenggat lamaran: BI Analyst — PT Satu", notes=LINK, status="open", priority=2,
                 due_date=TODAY + timedelta(days=3),
                 due_at=datetime.combine(TODAY + timedelta(days=3), time(17), tzinfo=WIB).astimezone(UTC)),
            Task(title="Baca ulang CV", notes=LINK, status="open", priority=2, due_date=TODAY),
            JobRun(key="gmail:2026121709", ran_at=now - timedelta(hours=1), found=3),
            JobRun(key="gmail:2026121609", ran_at=now - timedelta(days=1), found=9),
            JobRun(key="remotive:2026-12-17", ran_at=now - timedelta(hours=2), found=15),
            JobEmail(message_id="a", status="pending"),
            JobEmail(message_id="b", status="error"),
            ErrorLog(where_="tick:jobs_gmail", message="gmail: login ditolak", created_at=now),
            ErrorLog(where_="agent", message="lain", created_at=now),
        ])
        s.commit()


def load(session_factory, days: int = 30):
    with session_factory() as s:
        return job_data(s, NOW, days)


def test_corong_30_hari_7_hari_dan_semua(session_factory):
    seed(session_factory)
    funnel = dict(load(session_factory).funnel)
    assert funnel == {"Ditemukan": 9, "Lolos filter": 6, "Sudah dinilai": 5, "Skor 70+": 4, "Masuk digest": 1,
                      "Disimpan": 2, "Dilamar": 1, "Wawancara": 0}
    assert dict(load(session_factory, 7).funnel)["Ditemukan"] == 8  # "Lama" (20 hari) di luar
    assert dict(load(session_factory, 0).funnel)["Ditemukan"] == 10
    assert load(session_factory, 999).days == 30


def test_cocok_dan_papan_lamaran(session_factory):
    seed(session_factory)
    d = load(session_factory)
    assert [j.title for j in d.matches] == ["Data Analyst"]  # "Lama" > 14 hari
    assert d.matches[0].url == "https://www.linkedin.com/jobs/view/222"  # tanpa tracking
    assert d.mid_count == 1
    assert [j.title for j in d.board["saved"]] == ["BI Analyst"]
    assert [j.title for j in d.board["applied"]] == ["Data Scientist"]
    assert [j.title for j in d.board["interview"]] == ["Jebakan"]  # papan tidak dibatasi periode
    saved = d.board["saved"][0]
    assert (saved.deadline, saved.deadline_day) == ("tenggat 17.00", TODAY + timedelta(days=3))
    assert d.board["interview"][0].url is None  # javascript: ditolak


def test_tenggat_dari_perintah_bot_tampil_di_papan(talk, session_factory):
    with session_factory() as s:
        job = listing("ML Analyst", NOW, company="PT Dua", stage="scored", match_score=80,
                      url="https://www.linkedin.com/jobs/view/333/?trackingId=abc")
        s.add(job)
        s.commit()
        job_id = job.id
    talk(f"simpan #{job_id} tenggat 20 Des")
    (saved,) = load(session_factory).board["saved"]
    assert (saved.deadline, saved.deadline_day) == ("tenggat", date(2026, 12, 20))


def test_sumber_tren_skor_alasan_kondisi(session_factory):
    seed(session_factory)
    d = load(session_factory)
    assert d.sources[0].source == "email:linkedin" and d.sources[0].found == 4
    assert d.score_bins == [("0-49", 0), ("50-69", 1), ("70-84", 1), ("85-100", 3)]
    assert d.filter_reasons == [("level senior/manajerial", 2), ("magang", 1)]
    assert len(d.trend_days) == 14 and d.trend_days[-1] == TODAY
    names = [name for name, _ in d.trend]
    assert names[-1] == "lainnya" and len(names) == 4
    assert sum(sum(values) for _, values in d.trend) == 8
    assert [(name, found) for name, _, found in d.health.last_runs] == [("gmail", 3), ("remotive", 15)]
    h = d.health
    assert (h.emails_pending, h.emails_error, h.waiting_score, h.errors_24h) == (1, 1, 1, 1)
    assert source_label("email:jobstreet") == "JobStreet (email)" and source_label("remotive") == "Remotive"
    assert source_label("email:linkedin") == "LinkedIn (email)" and source_label("email:glints") == "Glints (email)"


def test_tanpa_data(session_factory):
    d = load(session_factory)
    assert d.found == 0 and d.matches == [] and d.trend == []
    html = page.render(page.View(d, {"Gmail": False}))
    assert "Belum ada lowongan masuk" in html and "Gmail ❌" in html and "Belum pernah dicek" in html


def test_hbar_aman():
    assert "width:0.0%" in charts.hbar("x", 0, 0)
    assert "<b>" not in charts.hbar("<i>x</i>", 1, 2).replace("<b>1</b>", "")
    assert "<i>" not in charts.hbar("<i>x</i>", 1, 2)


def test_halaman_lowongan_dan_escape(web, session_factory):  # noqa: F811
    now = datetime.now(UTC)
    seed(session_factory, now)
    with session_factory() as s:
        s.add(listing('<script>alert(1)</script>', now, company='"><img src=x>', stage="scored", match_score=99,
                      url='https://contoh.test/a"onmouseover="x'))
        s.commit()
    assert web.get("/dashboard/lowongan").status_code == 401
    sign_in(web, session_factory)
    response = web.get("/dashboard/lowongan")
    assert response.status_code == 200
    for part in ("Cocok, belum ditindaklanjuti", "Papan lamaran", "Corong", "Sebaran skor", "Kondisi sumber",
                 "Unduh CSV lowongan"):
        assert part in response.text
    text = response.text
    assert "<script" not in text and "<img" not in text and 'href="javascript' not in text
    assert 'onmouseover="x' not in text
    assert 'rel="noopener noreferrer"' in text
    assert web.get("/dashboard/lowongan?hari=abc").status_code == 200
    assert web.get("/dashboard/lowongan?hari=0").status_code == 200
    assert 'href="/dashboard/lowongan"' in web.get("/dashboard").text
