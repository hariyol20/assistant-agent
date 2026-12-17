"""Jatah harian hanya untuk makan, tetap Rp50.000 (permintaan pengguna 17 Des 2026)."""

from datetime import timedelta

from app.web.modules import finance, home
from tests.test_debt import at, start


def test_lain_lain_tidak_memotong_jatah_harian(session_factory, talk):
    start(talk)
    assert "Sisa jatah makan hari ini: Rp50.000" in talk("servis motor 500rb @LAIN")
    assert "Sisa jatah makan hari ini: Rp33.000" in talk("makan 17k")
    assert "lebih Rp2.000" in talk("nasi 35rb @MKNMM")


def test_jatah_tidak_menyusut_walau_kemarin_boros(session_factory, talk):
    start(talk)
    talk("makan 200rb @MKNMM")
    talk.now = at(18, 9)
    assert "Jatah makan hari ini: Rp50.000 · terpakai Rp0" in talk("sisa jatah harian berapa?")


def test_jatah_bisa_diubah_dan_di_undo(session_factory, talk):
    start(talk)
    assert "Rp50.000 → Rp60.000" in talk("jatah harian 60rb")
    assert "Jatah makan hari ini: Rp60.000" in talk("sisa jatah harian berapa?")
    talk("undo")
    assert "Jatah makan hari ini: Rp50.000" in talk("sisa jatah harian berapa?")


def test_dashboard_menampilkan_jatah_makan(session_factory, talk):
    start(talk)
    talk("makan 17k")
    talk("parkir 2rb @LAIN")
    now = talk.now + timedelta(minutes=1)
    with session_factory() as s:
        beranda = home.render(home.load(s, now))
        keuangan = finance.render(finance.load(s, now))
    for html in (beranda, keuangan):
        assert "Sisa jatah makan hari ini" in html and "Terpakai Rp17.000 dari jatah Rp50.000" in html
    assert "Sisa Lain-lain" in beranda


def test_lain_lain_tidak_dapat_peringatan_laju(session_factory, talk):
    start(talk)
    reply = talk("servis motor 400rb @LAIN")  # >50% anggaran di hari pertama
    assert "📈" not in reply and "/hari" not in reply
