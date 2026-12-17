"""Kartu "Uang saat ini" dan kartu per pos di halaman Keuangan (permintaan pengguna 17 Des 2026)."""

from datetime import timedelta

from app.web.modules import finance


def page(factory, talk) -> tuple[finance.View, str]:
    with factory() as s:
        view = finance.load(s, talk.now + timedelta(minutes=1))
        return view, finance.render(view)


def start(talk):
    talk("gaji masuk 5.730.000")
    talk("ya")
    talk("ya")  # konfirmasi nominal besar bila masih ditanya


def test_uang_saat_ini_dan_empat_pos_berurutan(session_factory, talk):
    start(talk)
    talk("bubur ayam 10rb @MKNMM")
    talk("parkir 2rb @LAIN")
    talk("nabung 500rb @TBG")
    view, html = page(session_factory, talk)
    assert [p.name for p in view.data.pos][:4] == ["Makan & Minum", "Kos & Tempat Tinggal", "Tabungan", "Lain-lain"]
    assert "Uang saat ini" in html and "Rp5.718.000" in html  # 5.730.000 - 10.000 - 2.000; tabungan tetap uang sendiri
    assert "termasuk tabungan Rp500.000" in html
    makan, kos, tabungan, lain = view.data.pos[:4]
    assert (makan.spent, makan.budget, [t.description for t in makan.rows]) == (10_000, 1_500_000, ["Bubur ayam"])
    assert kos.spent == 0 and tabungan.spent == 500_000 and lain.spent == 2_000
    assert "Belum ada pemakaian." in html and "Saldo tabungan" in html and "Rp1.490.000" in html
    assert "Belum masuk pos" in html  # gaji 5.730.000, jumlah pos 5.729.000


def test_pemakaian_dibatasi_lima_dengan_tautan_semua(session_factory, talk):
    start(talk)
    for n in range(7):
        talk(f"jajan {n + 1}rb @LAIN")
    view, html = page(session_factory, talk)
    lain = next(p for p in view.data.pos if p.name == "Lain-lain")
    assert lain.count == 7 and len(lain.rows) == 5
    assert "Lihat semua (7)" in html


def test_lewat_anggaran_dan_teks_pengguna_di_escape(session_factory, talk):
    start(talk)
    talk("<b>sewa</b> 700rb @LAIN")
    view, html = page(session_factory, talk)
    assert "Lewat anggaran" in html and "Rp21.000" in html
    assert "<b>sewa" not in html.lower()
