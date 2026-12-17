"""Rute /dashboard dan perintah bot (Postgres dev). Rute memakai jam nyata, jadi data relatif hari ini."""

import re
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from sqlalchemy import select

import app.web.routes as routes
from app.finance.fmt import today_wib
from app.models import BudgetCycle, Category, CycleBudget, ErrorLog, JobListing, MessageLog, Task, Transaction
from app.web import auth, layout

from .conftest import post_update, tg_update

BASE = "https://bot.example.test"
PASSWORD = "sandi-panjang-sekali"
EVIL = "<script>alert(1)</script>"
COOKIE = routes.COOKIE


def https(client):
    client.base_url = httpx.URL("https://testserver")
    return client


@pytest.fixture
def web(make_client):
    return https(make_client(public_base_url=BASE))


def seed(session_factory) -> None:
    now = datetime.now(UTC)
    today = today_wib(now)
    with session_factory() as s:
        cats = list(s.scalars(select(Category)))
        cycle = BudgetCycle(start_date=today - timedelta(days=3), income_amount=5_729_000)
        s.add(cycle)
        s.flush()
        s.add_all([CycleBudget(cycle_id=cycle.id, category_id=c.id, amount=c.monthly_budget) for c in cats])
        makan = next(c for c in cats if c.name == "Makan & Minum")
        s.add(Transaction(type="expense", amount=25_000, category_id=makan.id, description=EVIL, tx_date=today))
        s.add(Task(title="<img src=x onerror=alert(2)>", status="open", priority=2, due_date=today))
        s.add(JobListing(source="remotive", title="Data Analyst", stage="scored", match_score=88, found_at=now))
        s.commit()


def sign_in(web, session_factory) -> None:
    with session_factory() as s:
        token = auth.issue_link(s, datetime.now(UTC))
        s.commit()
    response = web.post(f"/dashboard/masuk/{token}", follow_redirects=False)
    assert response.status_code == 303 and response.headers["location"] == "/dashboard"


# --- tanpa sesi ---------------------------------------------------------------------

def test_semua_rute_data_menolak_tanpa_sesi(web, session_factory):
    seed(session_factory)
    open_paths = {"/dashboard/login", "/dashboard/masuk/{token}", "/dashboard/tema/{mode}", "/dashboard/font/{name}", "/dashboard/app/{name}"}
    checked = 0
    for route in routes.router.routes:
        if route.path in open_paths:
            continue
        for method in route.methods:
            for cookies in ({}, {COOKIE: "x" * 43}):
                web.cookies.clear()
                for k, v in cookies.items():
                    web.cookies.set(k, v)
                response = web.request(method, route.path, follow_redirects=False)
                assert response.status_code == 401, (method, route.path)
                assert "alert(" not in response.text and "25.000" not in response.text
                checked += 1
    assert checked >= 14  # 7 rute data x 2


def test_header_keamanan(web):
    response = web.get("/dashboard")
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["x-robots-tag"] == "noindex"
    assert "default-src 'none'" in response.headers["content-security-policy"]
    assert "script" not in response.headers["content-security-policy"]


def test_dimatikan(make_client, fake_tg):
    client = https(make_client(public_base_url=BASE, dashboard_enabled=False))
    for path in ("/dashboard", "/dashboard/login", "/dashboard/keuangan", "/dashboard/masuk/" + "a" * 43):
        assert client.get(path).status_code == 404
    post_update(client, tg_update(1, "dashboard"))
    assert fake_tg.texts() == ["Dashboard lagi dimatikan."]


# --- masuk lewat bot ----------------------------------------------------------------

def test_alur_tautan_dari_bot(web, fake_tg, session_factory):
    post_update(web, tg_update(1, "Dashboard"))
    reply = fake_tg.texts()[0]
    token = re.search(rf"{BASE}/dashboard/masuk/([A-Za-z0-9_-]+)", reply).group(1)
    with session_factory() as s:
        out = s.scalar(select(MessageLog).where(MessageLog.direction == "out"))
        assert out.body == "[tautan dashboard dikirim]" and out.intent == "web_link"

    # GET (mis. pratinjau Telegram) tidak menghabiskan tautan.
    for _ in range(2):
        page = web.get(f"/dashboard/masuk/{token}")
        assert page.status_code == 200 and "Buka dashboard" in page.text
        assert COOKIE not in page.headers.get("set-cookie", "")

    response = web.post(f"/dashboard/masuk/{token}", follow_redirects=False)
    assert response.status_code == 303
    cookie = response.headers["set-cookie"].lower()
    for flag in ("httponly", "secure", "samesite=lax", "path=/dashboard", "max-age=2592000"):
        assert flag in cookie
    assert web.get("/dashboard").status_code == 200

    web.cookies.clear()
    again = web.post(f"/dashboard/masuk/{token}", follow_redirects=False)
    assert again.status_code == 401 and "sudah dipakai" in again.text


def test_tanpa_public_base_url(make_client, fake_tg):
    client = make_client(public_base_url="")
    post_update(client, tg_update(1, "dashboard"))
    assert "PUBLIC_BASE_URL" in fake_tg.texts()[0]


def test_keluar_semua_lewat_bot(web, fake_tg, session_factory):
    sign_in(web, session_factory)
    post_update(web, tg_update(1, "keluar semua dashboard"))
    assert "1 perangkat" in fake_tg.texts()[0]
    assert web.get("/dashboard").status_code == 401


@pytest.mark.parametrize("text", ["bikin dashboard penjualan besok", "update dashboard kantor jam 3"])
def test_kalimat_biasa_bukan_perintah(web, fake_tg, session_factory, text):
    post_update(web, tg_update(1, text))
    assert "/dashboard/masuk/" not in fake_tg.texts()[0]


# --- halaman ------------------------------------------------------------------------

def test_halaman_dan_escape(web, session_factory):
    seed(session_factory)
    sign_in(web, session_factory)
    home = web.get("/dashboard")
    assert home.status_code == 200 and "Sisa jatah makan hari ini" in home.text and "Diperbarui" in home.text
    assert "&lt;img src=x" in home.text and "<img src=x" not in home.text
    money = web.get("/dashboard/keuangan")
    assert money.status_code == 200 and "Anggaran per kategori" in money.text and "Rp25.000" in money.text
    assert "&lt;script&gt;" in money.text and EVIL not in money.text and "<script" not in money.text
    assert web.get("/dashboard/keuangan?c=abc").status_code == 200
    assert web.get("/dashboard/keuangan?c=99999999999999999999").status_code == 200
    assert web.get("/dashboard/akun").status_code == 200


def test_halaman_tanpa_data(web, session_factory):
    sign_in(web, session_factory)
    assert "Belum ada siklus" in web.get("/dashboard/keuangan").text
    assert web.get("/dashboard").status_code == 200


def test_data_berubah_langsung_tampil(web, session_factory, fake_tg):
    seed(session_factory)
    sign_in(web, session_factory)
    assert "Rp18.000" not in web.get("/dashboard/keuangan").text
    post_update(web, tg_update(5, "kopi 18rb"))
    assert "Rp18.000" in web.get("/dashboard/keuangan").text


def test_unduh_csv(web, session_factory):
    seed(session_factory)
    sign_in(web, session_factory)
    response = web.get("/dashboard/export.csv?modul=finance&cakupan=all")
    assert response.status_code == 200 and response.content.startswith(b"\xef\xbb\xbfid;tanggal")
    assert response.headers["content-disposition"].startswith('attachment; filename="transaksi_semua_')
    assert response.headers["cache-control"] == "no-store"
    assert web.get("/dashboard/export.csv?modul=tasks").content.startswith(b"\xef\xbb\xbfid;judul")
    assert "Belum ada siklus yang sudah selesai" in web.get("/dashboard/export.csv?cakupan=last_cycle").text
    assert web.get("/dashboard/export.csv?modul=settings").status_code == 404


def test_cabut_perangkat_dan_keluar(web, session_factory):
    sign_in(web, session_factory)
    with session_factory() as s:
        other = auth.create_session(s, datetime.now(UTC), "Mozilla/5.0 (Windows) Firefox")
        s.commit()
    assert "Windows · Firefox" in web.get("/dashboard/akun").text
    web.post("/dashboard/akun/cabut", content=f"id={auth.token_hash(other)}")
    assert "Windows · Firefox" not in web.get("/dashboard/akun").text
    response = web.post("/dashboard/logout", follow_redirects=False)
    assert response.status_code == 303
    assert web.get("/dashboard").status_code == 401


def test_post_dari_situs_lain_ditolak(web, session_factory):
    sign_in(web, session_factory)
    for path in ("/dashboard/akun/keluar-semua", "/dashboard/logout", "/dashboard/akun/cabut"):
        for origin in ("https://evil.example", "null"):
            assert web.post(path, headers={"Origin": origin}).status_code == 403
    assert web.get("/dashboard").status_code == 200
    ok = web.post("/dashboard/akun/keluar-semua", headers={"Origin": "https://testserver"}, follow_redirects=False)
    assert ok.status_code == 303


def test_error_halaman_dicatat(web, session_factory, monkeypatch):
    sign_in(web, session_factory)

    def boom(*args, **kwargs):
        raise RuntimeError("query gagal")

    monkeypatch.setattr(routes.home, "load", boom)
    response = web.get("/dashboard")
    assert response.status_code == 500 and "query gagal" not in response.text
    with session_factory() as s:
        assert s.scalars(select(ErrorLog.where_)).all() == ["web:home"]


# --- tema ---------------------------------------------------------------------------

def test_ganti_tema_terang_gelap_dan_otomatis(web, session_factory):
    sign_in(web, session_factory)
    page = web.get("/dashboard")
    assert '<html lang="id">' in page.text  # bawaan: ikuti perangkat
    assert "/dashboard/tema/terang" in page.text and "/dashboard/tema/gelap" in page.text

    back = {"Referer": "https://testserver/dashboard/lowongan?hari=7"}
    response = web.get("/dashboard/tema/terang", headers=back, follow_redirects=False)
    assert response.status_code == 303 and response.headers["location"] == "/dashboard/lowongan?hari=7"
    cookie = response.headers["set-cookie"].lower()
    assert "dash_theme=light" in cookie and "path=/dashboard" in cookie and "secure" in cookie
    for path in ("/dashboard", "/dashboard/keuangan", "/dashboard/tugas", "/dashboard/lowongan", "/dashboard/akun",
                 "/dashboard/analitik", "/dashboard/login"):
        assert '<html lang="id" data-theme="light">' in web.get(path).text, path

    web.get("/dashboard/tema/gelap")
    assert 'data-theme="dark"' in web.get("/dashboard").text
    web.get("/dashboard/tema/otomatis")
    assert '<html lang="id">' in web.get("/dashboard").text


@pytest.mark.parametrize("referer", [
    "https://evil.example/dashboard", "https://testserver//evil.example", "https://testserver/dashboardx",
    "https://testserver/dashboard/tema/gelap", "",
])
def test_ganti_tema_tidak_mengalihkan_ke_luar(web, referer):
    response = web.get("/dashboard/tema/gelap", headers={"Referer": referer}, follow_redirects=False)
    assert response.status_code == 303 and response.headers["location"] == "/dashboard"


def test_tema_tak_dikenal(web):
    assert web.get("/dashboard/tema/ungu").status_code == 404


# --- masuk dengan sandi -------------------------------------------------------------

def test_sandi_mati_bila_hash_kosong(web):
    assert 'type="password"' not in web.get("/dashboard/login").text
    assert web.post("/dashboard/login", content="sandi=apa").status_code == 404


def test_login_sandi_dan_kunci(make_client, session_factory, monkeypatch):
    monkeypatch.setattr(routes, "FAIL_DELAY_SECONDS", 0)
    stored = auth.hash_password(PASSWORD)
    client = https(make_client(public_base_url=BASE, dashboard_password_hash=stored))
    assert 'type="password"' in client.get("/dashboard/login").text

    good = client.post("/dashboard/login", content=f"sandi={PASSWORD}", follow_redirects=False)
    assert good.status_code == 303 and "httponly" in good.headers["set-cookie"].lower()
    assert client.get("/dashboard").status_code == 200

    client.cookies.clear()
    for _ in range(5):
        bad = client.post("/dashboard/login", content="sandi=salah-salah-salah")
        assert bad.status_code == 401 and stored not in bad.text
    locked = client.post("/dashboard/login", content=f"sandi={PASSWORD}", follow_redirects=False)
    assert locked.status_code == 401 and COOKIE not in locked.headers.get("set-cookie", "")


# --- tampilan baru (panel pastel, navigasi pil, halaman analitik) -------------------

def test_halaman_analitik(web, session_factory):
    seed(session_factory)
    sign_in(web, session_factory)
    for query in ("", "?hari=7", "?hari=0", "?hari=abc", "?hari=999"):
        page = web.get(f"/dashboard/analitik{query}")
        assert page.status_code == 200, query
        for text in ("Analitik", "Tepat waktu", "Tugas aktif", "Corong lowongan", "Selesai tepat waktu per minggu"):
            assert text in page.text, (query, text)
        assert "<script" not in page.text
    assert 'aria-current="true">7 hari' in web.get("/dashboard/analitik?hari=7").text


def test_beranda_memakai_panel_pastel_dan_tautan_analitik(web, session_factory):
    seed(session_factory)
    sign_in(web, session_factory)
    page = web.get("/dashboard").text
    for hook in ("p-butter", "p-mint", "p-lavender", "/dashboard/analitik", 'class="sync"', '<nav class="tabs"'):
        assert hook in page, hook
    # dua tema selalu ada di CSS: terang bawaan, gelap lewat perangkat atau pilihan pengguna
    assert "prefers-color-scheme:dark" in page and ":root[data-theme=dark]" in page
    assert "https://" not in page.split("<style>")[1].split("</style>")[0]  # tanpa font/CDN luar


# --- font sendiri (tanpa CDN) -------------------------------------------------------

def test_font_disajikan_server_sendiri_tanpa_login(web):
    page = web.get("/dashboard/login")
    assert "font-src 'self'" in page.headers["content-security-policy"]
    for name in layout.FONT_FILES:
        assert f"/dashboard/font/{name}" in page.text
        font = web.get(f"/dashboard/font/{name}")
        assert font.status_code == 200 and font.content[:4] == b"wOF2"
        assert font.headers["content-type"] == "font/woff2" and "immutable" in font.headers["cache-control"]
    assert "fonts.googleapis" not in page.text and "gstatic" not in page.text


@pytest.mark.parametrize("name", ["tidak-ada.woff2", "LICENSE.txt", "..%2Froutes.py", "%2E%2E%2Flayout.py"])
def test_font_hanya_nama_terdaftar(web, name):
    assert web.get(f"/dashboard/font/{name}").status_code == 404
