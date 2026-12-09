"""Cari & saring di dashboard + grafik yang bisa diketuk (hanya baca, tanpa JavaScript)."""

import re
from datetime import UTC, date, datetime, timedelta
from html import unescape

import pytest
from sqlalchemy import select

from app.finance.fmt import today_wib
from app.models import Category, JobListing, Task, Transaction
from app.web import charts, search_data
from tests.test_web import https, seed, sign_in

EVIL = '"><script>alert(9)</script>'


@pytest.fixture
def web(make_client, session_factory):
    client = https(make_client(public_base_url="https://bot.example.test"))
    seed(session_factory)  # siklus berjalan + 1 transaksi, 1 tugas, 1 lowongan
    sign_in(client, session_factory)
    return client


def add_data(session_factory) -> date:
    now = datetime.now(UTC)
    today = today_wib(now)
    with session_factory() as s:
        cats = {c.name: c.id for c in s.scalars(select(Category))}
        makan, lain, kos = cats["Makan & Minum"], cats["Lain-lain"], cats["Kos & Tempat Tinggal"]

        def tx(desc, amount, cat, days=0, kind="expense", **kw):
            s.add(Transaction(type=kind, amount=amount, category_id=cat, description=desc,
                              tx_date=today - timedelta(days=days), **kw))

        tx("Kopi susu", 18_000, lain, 1)
        tx("Kopi hitam", 9_000, lain, 2)
        tx("Bayar kos", 1_550_000, kos, 1)
        tx("Nasi padang", 30_000, makan, 1)
        tx("Kopi dibatalkan", 99_000, lain, 1, deleted_at=now)
        tx("Gaji", 5_729_000, None, 3, kind="income", income_kind="base")
        tx("100% jus", 12_000, lain, 1)
        s.add_all([
            Task(title="Ujian sertifikasi", status="open", priority=1, due_date=today + timedelta(days=2)),
            Task(title="Setor laporan", status="done", priority=2, due_date=today - timedelta(days=1)),
            Task(title="Tugas terhapus", status="cancelled", priority=2, due_date=today),
            JobListing(source="email:jobstreet", title="Staff Gudang", company="PT Contoh", stage="filtered",
                       filter_reason="bukan peran data", found_at=now),
            JobListing(source="email:linkedin", title="BI Analyst", company="PT Maju", location="Bekasi",
                       stage="scored", match_score=60, status="saved", found_at=now),
        ])
        s.commit()
    return today


def results(html: str) -> str:
    """Bagian kartu Hasil saja (form saringan tidak ikut)."""
    return html.split(">Hasil</h2>", 1)[1]


# --- fungsi murni -------------------------------------------------------------------


def test_parameter_rusak_diabaikan():
    f = search_data.TxFilter.parse({"dari": "besok", "sampai": "2026-13-01", "kategori": "1 or 1=1",
                                    "jenis": "semua", "hal": "-3", "q": "x" * 500})
    assert (f.start, f.end, f.category, f.kind, f.page, len(f.q)) == (None, None, None, "", 1, 60)
    j = search_data.JobFilter.parse({"skor_min": "999", "status": "drop table", "hal": "99999"})
    assert (j.score_min, j.status, j.page) == (None, "", 1)


def test_query_string_membuang_yang_kosong():
    assert search_data.query_string({"q": "", "dari": date(2026, 12, 1), "kategori": None, "jenis": "expense"}) \
        == "dari=2026-12-01&jenis=expense"


def test_grafik_dengan_tautan_bisa_diketuk_dan_di_escape():
    html = charts.daily_columns([("1", 5000), ("2", None)], hrefs=['/x?a="1', None])
    assert html.count("<a ") == 1 and 'class="hit"' in html and 'href="/x?a=&quot;1"' in html
    assert 'role="group"' in html
    assert "<a " not in charts.daily_columns([("1", 5000)]) and 'role="img"' in charts.daily_columns([("1", 1)])
    assert charts.meter("Makan", 1, 10, "/x?a=1&b=2").startswith('<a class="tap" href="/x?a=1&amp;b=2">')
    stacked = charts.stacked_columns([("a", [1, 2])], [("x", "c1"), ("y", "c2")], hrefs=["/y"])
    assert stacked.count("<a ") == 1


# --- halaman ------------------------------------------------------------------------


def test_cari_transaksi_kata_kunci_dan_total(web, session_factory):
    add_data(session_factory)
    html = results(web.get("/dashboard/keuangan/cari?q=kopi").text)
    assert "Kopi susu" in html and "Kopi hitam" in html and "dibatalkan" not in html
    assert "2 transaksi · keluar Rp27.000" in html


def test_saring_tanggal_kategori_dan_variabel(web, session_factory):
    today = add_data(session_factory)
    yesterday = (today - timedelta(days=1)).isoformat()
    day = results(web.get(f"/dashboard/keuangan/cari?dari={yesterday}&sampai={yesterday}&variabel=1").text)
    assert "Nasi padang" in day and "Kopi susu" in day
    assert "Bayar kos" not in day and "Kopi hitam" not in day
    with session_factory() as s:
        makan = s.scalar(select(Category.id).where(Category.name == "Makan & Minum"))
    only = results(web.get(f"/dashboard/keuangan/cari?kategori={makan}").text)
    assert "Nasi padang" in only and "Kopi" not in only
    income = results(web.get("/dashboard/keuangan/cari?jenis=income").text)
    assert "+Rp5.729.000" in income and "masuk Rp5.729.000" in income


def test_urut_terbesar_dan_wildcard_diperlakukan_sebagai_teks(web, session_factory):
    add_data(session_factory)
    big = results(web.get("/dashboard/keuangan/cari?urut=besar&jenis=expense").text)
    assert big.index("Bayar kos") < big.index("Nasi padang") < big.index("Kopi hitam")
    percent = results(web.get("/dashboard/keuangan/cari?q=%25").text)
    assert "100% jus" in percent and "Kopi susu" not in percent


def test_halaman_berikutnya(web, session_factory, monkeypatch):
    add_data(session_factory)
    monkeypatch.setattr(search_data, "PAGE_SIZE", 2)
    first = web.get("/dashboard/keuangan/cari?q=kopi&hal=1").text
    assert "Berikutnya" not in first
    all_rows = web.get("/dashboard/keuangan/cari?jenis=expense").text
    assert "Berikutnya (4 lagi)" in all_rows and "hal=2" in all_rows
    second = web.get("/dashboard/keuangan/cari?jenis=expense&hal=2").text
    assert "Sebelumnya" in second


def test_cari_tugas(web, session_factory):
    add_data(session_factory)
    everything = results(web.get("/dashboard/tugas/cari").text)
    assert "Ujian sertifikasi" in everything and "Setor laporan" in everything
    assert "terhapus" not in everything
    done = results(web.get("/dashboard/tugas/cari?status=done").text)
    assert "Setor laporan" in done and "Ujian" not in done
    assert "Ujian" in results(web.get("/dashboard/tugas/cari?q=ujian").text)


def test_cari_lowongan_menyembunyikan_yang_ditolak_filter(web, session_factory):
    add_data(session_factory)
    default = results(web.get("/dashboard/lowongan/cari").text)
    assert "BI Analyst" in default and "Staff Gudang" not in default
    assert "Staff Gudang" in results(web.get("/dashboard/lowongan/cari?ditolak_filter=1").text)
    reason = results(web.get("/dashboard/lowongan/cari?alasan=bukan+peran+data").text)
    assert "Staff Gudang" in reason and "BI Analyst" not in reason
    assert "BI Analyst" in results(web.get("/dashboard/lowongan/cari?q=bekasi&status=saved").text)
    assert "BI Analyst" not in results(web.get("/dashboard/lowongan/cari?skor_min=70").text)
    assert "BI Analyst" in results(web.get("/dashboard/lowongan/cari?skor_min=50&skor_max=69").text)


@pytest.mark.parametrize("path", ["/dashboard/keuangan/cari", "/dashboard/tugas/cari", "/dashboard/lowongan/cari"])
def test_masukan_jahat_di_escape(web, path):
    response = web.get(path, params={"q": EVIL, "alasan": EVIL})
    assert response.status_code == 200 and "<script>" not in response.text
    assert "default-src 'none'" in response.headers["content-security-policy"]


def test_semua_tautan_ketuk_mengarah_ke_halaman_yang_hidup(web, session_factory):
    add_data(session_factory)
    seen = 0
    for page in ("/dashboard/keuangan", "/dashboard/tugas", "/dashboard/lowongan"):
        html = web.get(page).text
        assert "/cari" in html and "<script" not in html
        for href in {unescape(h) for h in re.findall(r'href="(/dashboard/[^"]*cari[^"]*)"', html)}:
            assert web.get(href).status_code == 200, href
            seen += 1
    assert seen >= 10
