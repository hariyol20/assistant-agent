"""Email alert JobStreet, Glints, Kalibrr, Indeed (selain LinkedIn): aturan URL per situs, tautan navigasi dibuang,
deteksi platform, validasi ekstraksi. Semua contoh SINTETIS (bukan email asli); fungsi murni tanpa database.
Format email asli belum terverifikasi: lihat docs/HANDOFF.md 11e (catatan situs lowongan Gmail)."""

from datetime import date

import pytest

from app.jobs.extract import compact_lines, posted_from_text, validate_items
from app.jobs.sources import platform_of
from app.jobs.text import html_to_text, plain_with_refs
from app.jobs.urls import clean_url, dedup_key, normalize_url

TODAY = date(2026, 12, 7)

JOBSTREET = """<html><body><p>Lowongan baru untuk "data analyst" di Jakarta Raya</p><table>
<tr><td><a href="https://id.jobstreet.com/id/job/81234567?type=standard&ref=email-alert&origin=jobalert">Data Analyst</a><br>
PT Maju Jaya<br>Jakarta Selatan, Jakarta Raya<br>Rp 6.000.000 – Rp 8.000.000 per bulan<br>Diposting 2h lalu</td></tr>
<tr><td><a href="https://id.jobstreet.com/id/job/81234999?type=standard&ref=email-alert">Junior Business Intelligence Analyst</a><br>
Startup Kita<br>Bekasi, Jawa Barat<br>Diposting 1h lalu</td></tr>
</table>
<a href="https://id.jobstreet.com/id/data-analyst-jobs?ref=email">Lihat semua lowongan</a>
<a href="https://id.jobstreet.com/id/career-advice/cv-tips">Tips karier</a>
<a href="https://id.jobstreet.com/id/job-alerts/manage?token=x">Kelola job alert</a>
<a href="https://click.e.jobstreet.com/unsub?qs=abc">Berhenti berlangganan</a>
<a href="https://click.e.jobstreet.com/privacy?qs=abd">Kebijakan Privasi</a>
</body></html>"""

GLINTS = """<html><body><h3>Lowongan baru yang cocok untukmu</h3>
<a href="https://glints.com/id/opportunities/jobs/2f8d3c7a-1b2c-4d5e-8f90-123456789abc?utm_referrer=email&traceInfo=abc">Data Analyst</a>
<br>PT Maju Jaya · Jakarta Selatan, DKI Jakarta · Rp 5.000.000 - Rp 7.000.000
<br><a href="https://glints.com/id/companies/pt-maju-jaya/11111111-2222-3333-4444-555555555555">PT Maju Jaya</a>
<hr><a href="https://glints.com/id/opportunities/jobs/9a1b2c3d-0000-4000-8000-0123456789ab?utm_referrer=email">Data Scientist</a>
<br>Startup Kita · Bekasi
<a href="https://glints.com/id/opportunities/jobs/explore?keyword=data+analyst&utm_source=email">Lihat lowongan lainnya</a>
<a href="https://glints.com/id/settings/notifications">Atur preferensi notifikasi</a>
<a href="https://apps.apple.com/id/app/glints/id123">App Store</a>
</body></html>"""

KALIBRR = """<html><body><p>5 lowongan baru sesuai alert "Data Analyst"</p>
<a href="https://www.kalibrr.com/c/pt-maju-jaya/jobs/123456/data-analyst?utm_source=email&utm_medium=alert">Data Analyst</a><br>
<a href="https://www.kalibrr.com/c/pt-maju-jaya">PT Maju Jaya</a><br>Jakarta Selatan, Indonesia<br>
<a href="https://www.kalibrr.com/id-ID/c/startup-kita/jobs/654321/junior-data-scientist">Junior Data Scientist</a><br>
<a href="https://www.kalibrr.com/c/startup-kita">Startup Kita</a><br>Bekasi
<a href="https://www.kalibrr.com/id-ID/job-board/te/data-analyst">Lihat semua lowongan</a>
<a href="https://www.kalibrr.com/settings/notifications">Kelola notifikasi</a>
</body></html>"""

INDEED = """<html><body><p>Lowongan baru: data analyst - Jakarta</p>
<a href="https://id.indeed.com/rc/clk?jk=a1b2c3d4e5f60789&fccid=ff&vjs=3&from=alert">Data Analyst</a><br>
PT Maju Jaya - Jakarta Selatan<br>Rp 6.000.000 - Rp 8.000.000 per bulan<br>Dipublikasikan 3 hari yang lalu<br>
<a href="https://id.indeed.com/pagead/clk?mo=r&ad=-6NYlbfkN0AB&xkcb=1">Junior Data Scientist</a><br>
Startup Kita - Bekasi<br>Disponsori<br>
<a href="https://id.indeed.com/jobs?q=data+analyst&l=Jakarta">Lihat semua lowongan</a>
<a href="https://id.indeed.com/account/view">Akun saya</a>
<a href="https://cts.indeed.com/v3/H4sIAAAA">Berhenti berlangganan</a>
</body></html>"""


# --- URL per situs ---------------------------------------------------------------------


@pytest.mark.parametrize("url, cleaned, key", [
    ("https://id.jobstreet.com/id/job/81234567?type=standard&ref=email-alert",
     "https://id.jobstreet.com/id/job/81234567", "id.jobstreet.com/job/81234567"),
    ("https://id.jobstreet.com/job/81234567/?utm_source=x",
     "https://id.jobstreet.com/job/81234567", "id.jobstreet.com/job/81234567"),
    ("https://glints.com/id/opportunities/jobs/2f8d3c7a-1b2c-4d5e-8f90-123456789abc?utm_referrer=email&traceInfo=abc",
     "https://glints.com/id/opportunities/jobs/2f8d3c7a-1b2c-4d5e-8f90-123456789abc",
     "glints.com/opportunities/jobs/2f8d3c7a-1b2c-4d5e-8f90-123456789abc"),
    ("https://glints.com/opportunities/jobs/data-analyst/2F8D3C7A-1B2C-4D5E-8F90-123456789ABC",
     "https://glints.com/opportunities/jobs/data-analyst/2F8D3C7A-1B2C-4D5E-8F90-123456789ABC",
     "glints.com/opportunities/jobs/2f8d3c7a-1b2c-4d5e-8f90-123456789abc"),
    ("https://www.kalibrr.com/c/pt-maju-jaya/jobs/123456/data-analyst?utm_source=email",
     "https://www.kalibrr.com/c/pt-maju-jaya/jobs/123456/data-analyst", "kalibrr.com/c/pt-maju-jaya/jobs/123456"),
    ("https://www.kalibrr.com/id-ID/c/PT-Maju-Jaya/jobs/123456",
     "https://www.kalibrr.com/id-ID/c/PT-Maju-Jaya/jobs/123456", "kalibrr.com/c/pt-maju-jaya/jobs/123456"),
    ("https://id.indeed.com/rc/clk?jk=a1b2c3d4e5f60789&fccid=ff&vjs=3&from=alert",
     "https://id.indeed.com/viewjob?jk=a1b2c3d4e5f60789", "indeed.com/viewjob?jk=a1b2c3d4e5f60789"),
    ("https://id.indeed.com/m/viewjob?jk=a1b2c3d4e5f60789&tk=1",
     "https://id.indeed.com/viewjob?jk=a1b2c3d4e5f60789", "indeed.com/viewjob?jk=a1b2c3d4e5f60789"),
])
def test_site_job_urls_clean_and_key(url, cleaned, key):
    assert clean_url(url) == cleaned
    assert normalize_url(url) == key


def test_same_job_different_locale_slug_host_same_key():
    assert normalize_url("https://www.kalibrr.com/c/pt-a/jobs/9/data-analyst?utm_source=a") == \
        normalize_url("https://kalibrr.com/id-ID/c/PT-A/jobs/9")
    assert normalize_url("https://glints.com/id/opportunities/jobs/2f8d3c7a-1b2c-4d5e-8f90-123456789abc") == \
        normalize_url("https://glints.com/en/opportunities/jobs/some-slug/2f8d3c7a-1b2c-4d5e-8f90-123456789abc?x=1")
    assert normalize_url("https://id.indeed.com/viewjob?jk=abc") == normalize_url("https://indeed.com/rc/clk?jk=abc&q=1")


def test_redirect_links_stay_intact():
    # Redirect email tidak diikuti dan tidak diubah: tujuan ada di path/parameter.
    for u in ("https://id.indeed.com/pagead/clk?ad=-6NYlbfkN0AB&mo=r&xkcb=1",
              "https://cts.indeed.com/v3/H4sIAAAA",
              "https://u123.ct.sendgrid.net/ls/click?upn=abc",
              "https://click.e.jobstreet.com/?qs=abcdef",
              "https://email.glints.com/c/eJxLy"):
        assert clean_url(u) == u
    assert clean_url("https://id.indeed.com/pagead/clk?mo=r&ad=-6NYlbfkN0AB&xkcb=1") == \
        "https://id.indeed.com/pagead/clk?ad=-6NYlbfkN0AB&mo=r&xkcb=1"  # urutan parameter saja yang berubah
    # dua iklan sponsor berbeda tidak boleh dianggap satu tautan
    assert normalize_url("https://id.indeed.com/pagead/clk?ad=A") != normalize_url("https://id.indeed.com/pagead/clk?ad=B")


def test_jobstreet_redirect_cards_end_to_end():
    """Email JobStreet asli memakai tautan redirect url.jobstreet.com/uni/ss/c/... (kartu: judul, perusahaan, lokasi)."""
    r1 = "https://url.jobstreet.com/uni/ss/c/AbC123/h001.YzmUcrB8sTPFTQnz2TYz8O05SD6BDMR2W641ZVcKehM"
    r2 = "https://url.jobstreet.com/uni/ss/c/DeF456/h002.QnZ2TYz8O05SD6BDMR2W641ZVcKehMYzmUcrB8sTPFT"
    html = (f'<div><a href="{r1}">Business Analyst</a><p>PT Karya Solusi Prima Sejahtera</p><p>Jakarta Raya</p></div>'
            f'<div><a href="{r2}">CRM Acquisition Specialist – SMB Accounts</a><p>PT Hubexo Asia Indonesia</p>'
            '<p>Jakarta Selatan, Jakarta Raya</p></div>'
            '<a href="https://url.jobstreet.com/uni/ss/c/Unsub9/h003.zzz">Berhenti berlangganan</a>')
    assert clean_url(r1) == r1 and normalize_url(r1) != normalize_url(r2)  # redirect utuh, dua lowongan tak runtuh
    body, links = html_to_text(html)
    assert links == [r1, r2]
    out = validate_items([{"title": "Business Analyst", "company": "PT Karya Solusi Prima Sejahtera",
                           "location": "Jakarta Raya", "link": "L2"}], body, links, "email:jobstreet", TODAY)
    assert out[0].url == r1 and out[0].location == "Jakarta Raya"  # tautan di judul menang atas pilihan LLM yang keliru


def test_non_job_page_on_known_site_keeps_non_tracking_params():
    assert clean_url("https://glints.com/id/opportunities/jobs/explore?keyword=data+analyst&utm_source=email") == \
        "https://glints.com/id/opportunities/jobs/explore?keyword=data+analyst"


def test_dedup_key_across_sites():
    assert dedup_key("PT Maju Jaya", "Data Analyst", "Jakarta Selatan, DKI Jakarta") == \
        dedup_key("Maju Jaya", "Data Analyst ", "Jakarta Selatan, DKI Jakarta")


# --- tautan navigasi dibuang -------------------------------------------------------------


def _hosts_paths(links):
    return " ".join(links)


@pytest.mark.parametrize("html, n_jobs, gone", [
    (JOBSTREET, 2, ("data-analyst-jobs", "career-advice", "job-alerts", "unsub", "privacy")),
    (GLINTS, 2, ("explore", "settings", "apps.apple", "/companies/")),
    (KALIBRR, 2, ("job-board", "settings", "pt-maju-jaya\n")),
    (INDEED, 2, ("/jobs?", "/account", "cts.indeed.com")),
])
def test_site_nav_links_dropped(html, n_jobs, gone):
    body, links = html_to_text(html)
    joined = " ".join(links) + "\n"
    for frag in gone:
        assert frag not in joined, frag
    assert len(links) == n_jobs, links


def test_kalibrr_company_link_dropped_but_job_kept():
    _, links = html_to_text(KALIBRR)
    assert links == ["https://www.kalibrr.com/c/pt-maju-jaya/jobs/123456/data-analyst?utm_source=email&utm_medium=alert",
                     "https://www.kalibrr.com/id-ID/c/startup-kita/jobs/654321/junior-data-scientist"]


def test_unsubscribe_redirect_dropped_by_anchor_text():
    html = ('<a href="https://u9.ct.sendgrid.net/ls/click?upn=job1">Data Analyst</a>'
            '<a href="https://u9.ct.sendgrid.net/ls/click?upn=unsub">Berhenti berlangganan</a>'
            '<a href="https://u9.ct.sendgrid.net/ls/click?upn=all">Lihat semua lowongan &raquo;</a>'
            '<a href="https://u9.ct.sendgrid.net/ls/click?upn=app">Unduh aplikasi Kalibrr</a>'
            '<a href="https://u9.ct.sendgrid.net/ls/click?upn=job2"><b>Data Scientist</b></a>')
    body, links = html_to_text(html)
    assert links == ["https://u9.ct.sendgrid.net/ls/click?upn=job1", "https://u9.ct.sendgrid.net/ls/click?upn=job2"]
    assert "Data Analyst [L1]" in body and "Data Scientist [L2]" in body


def test_job_titles_never_dropped_by_anchor_text():
    for title in ("Data Analyst", "Settings Data Engineer", "Help Desk Data Analyst", "View Data Analyst",
                  "Lihat Data Analyst", "Manager Data", "Business Intelligence Analyst"):
        _, links = html_to_text(f'<a href="https://id.jobstreet.com/id/job/81234567">{title}</a>')
        assert len(links) == 1, title


def test_plain_text_email_with_site_links():
    body, links = plain_with_refs(
        "Data Analyst\nPT Maju Jaya - Jakarta\nhttps://www.kalibrr.com/c/pt-maju-jaya/jobs/123456/data-analyst?utm_source=e\n"
        "Berhenti: https://www.kalibrr.com/settings/notifications\n")
    assert links == ["https://www.kalibrr.com/c/pt-maju-jaya/jobs/123456/data-analyst?utm_source=e"]


# --- ekstraksi (validasi output LLM tiruan) -------------------------------------------------


def test_validate_jobstreet_email():
    body, links = html_to_text(JOBSTREET)
    items = [
        {"title": "Data Analyst", "company": "PT Maju Jaya", "location": "Jakarta Selatan, Jakarta Raya",
         "salary": "Rp 6.000.000 – Rp 8.000.000 per bulan", "posted_text": "Diposting 2h lalu", "link": "L2"},
        {"title": "Junior Business Intelligence Analyst", "company": "Startup Kita", "location": "Bekasi, Jawa Barat",
         "posted_text": "Diposting 1h lalu", "link": "L1"},
        {"title": "Chief Data Officer", "link": "L1"},  # judul karangan LLM
    ]
    out = validate_items(items, body, links, "email:jobstreet", TODAY)
    assert [o.title for o in out][:2] == ["Data Analyst", "Junior Business Intelligence Analyst"]
    # penanda yang menempel di judul menang atas pilihan LLM yang tertukar (L2 <-> L1)
    assert normalize_url(out[0].url) == "id.jobstreet.com/job/81234567"
    assert normalize_url(out[1].url) == "id.jobstreet.com/job/81234999"
    assert out[0].posted_at == date(2026, 12, 5) and out[1].posted_at == date(2026, 12, 6)  # "h lalu" = hari
    assert out[0].salary and out[0].source == "email:jobstreet"
    assert "Chief Data Officer" not in [o.title for o in out]


def test_validate_glints_kalibrr_indeed_emails():
    for html, source, title, key in (
        (GLINTS, "email:glints", "Data Scientist", "glints.com/opportunities/jobs/9a1b2c3d-0000-4000-8000-0123456789ab"),
        (KALIBRR, "email:kalibrr", "Junior Data Scientist", "kalibrr.com/c/startup-kita/jobs/654321"),
        (INDEED, "email:indeed", "Data Analyst", "indeed.com/viewjob?jk=a1b2c3d4e5f60789"),
    ):
        body, links = html_to_text(html)
        out = validate_items([{"title": title, "company": "Startup Kita", "link": "L1"}], body, links, source, TODAY)
        assert len(out) == 1 and out[0].title == title
        assert normalize_url(out[0].url) == key, (source, out[0].url)


def test_indeed_sponsored_link_not_collapsed():
    body, links = html_to_text(INDEED)
    out = validate_items([{"title": "Junior Data Scientist", "company": "Startup Kita", "location": "Bekasi", "link": "L1"}],
                         body, links, "email:indeed", TODAY)
    assert out[0].url.startswith("https://id.indeed.com/pagead/clk?") and "ad=" in out[0].url
    assert out[0].company == "Startup Kita" and out[0].location == "Bekasi"


def test_compact_lines_keeps_markers_and_short_lines():
    long = "Deskripsi " * 40 + "[L7] selesai"
    out = compact_lines("Data Analyst [L1]\n" + long)
    first, second = out.splitlines()
    assert first == "Data Analyst [L1]"
    assert len(second) < 230 and second.endswith("[L7]") and "…" in second and "[L" not in second[:-5]


def test_posted_from_text_site_formats():
    assert posted_from_text("Diposting 2h lalu", TODAY) == date(2026, 12, 5)   # Indonesia: h = hari
    assert posted_from_text("Dipublikasikan 3 hari yang lalu", TODAY) == date(2026, 12, 4)
    assert posted_from_text("Posted 3h ago", TODAY) == TODAY                    # Inggris: h = jam
    assert posted_from_text("Posted 2d ago", TODAY) == date(2026, 12, 5)
    assert posted_from_text("Just posted", TODAY) == TODAY
    assert posted_from_text("30+ days ago", TODAY) == date(2026, 11, 7)
    assert posted_from_text("Baru diposting", TODAY) == TODAY
    assert posted_from_text("5j lalu", TODAY) == TODAY


# --- platform pengirim -----------------------------------------------------------------------


@pytest.mark.parametrize("sender, links, platform", [
    ("LinkedIn Job Alerts <jobalerts-noreply@linkedin.com>", None, "linkedin"),
    ("JobStreet <noreply@mail.jobstreet.com>", None, "jobstreet"),
    ("Lowongan <jobmail@s.seek.com.au>", None, "jobstreet"),
    ("Glints <no-reply@glints.com>", None, "glints"),
    ("Kalibrr <hello@kalibrr.com>", None, "kalibrr"),
    ("Indeed <alert@indeed.com>", None, "indeed"),
    ("Indeed Job Alert <donotreply@jobalert.indeed.com>", None, "indeed"),
    ("Notifikasi <noreply@mailer.example.com>", ["https://click.mailer.example.com/x", "https://www.kalibrr.com/c/a/jobs/1"],
     "kalibrr"),
    ("Teman <teman@gmail.com>", None, "lain"),
    ("", None, "lain"),
])
def test_platform_of(sender, links, platform):
    assert platform_of(sender, links) == platform
