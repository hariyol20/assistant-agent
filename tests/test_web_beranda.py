"""Beranda bento (31 Des 2026): grafik 7 hari, lingkaran jatah makan, anggaran per pos."""

from datetime import date, timedelta

from app.finance.report_data import recent_spending
from app.web.modules import home
from tests.test_debt import at, start


def render(factory, talk) -> str:
    with factory() as s:
        return home.render(home.load(s, talk.now + timedelta(minutes=1)))


def test_grafik_tujuh_hari_hanya_makan_dan_lain_lain(session_factory, talk):
    start(talk)
    talk.now = at(22, 8)
    talk("makan 20rb @mknmm, parkir 5rb @lain")
    talk.now = at(23, 8)
    talk("bayar kos 1,55jt @kosan, nabung 500rb @tbg")
    with session_factory() as s:
        week = recent_spending(s, date(2026, 12, 23))
    assert [d.day for d, _ in week] == [17, 18, 19, 20, 21, 22, 23]
    assert [amount for _, amount in week] == [0, 0, 0, 0, 0, 25_000, 0]
    html = render(session_factory, talk)
    assert "Pengeluaran 7 hari" in html and 'aria-label="Sel, 22 Des: Rp25.000"' in html


def test_anggaran_per_pos_di_beranda(session_factory, talk):
    start(talk)
    talk("bayar kos 1,55jt @kosan, makan 20rb @mknmm, nabung 500rb @tbg")
    html = render(session_factory, talk)
    assert "Anggaran siklus" in html and "lunas" in html and "sisa Rp1.480.000" in html
    assert "disetor 500rb dari 2jt" in html


def test_lewat_jatah_makan_ditandai(session_factory, talk):
    start(talk)
    talk("makan 70rb @mknmm")
    html = render(session_factory, talk)
    assert "lewat jatah" in html and "var(--crit) 0 100%" in html


def test_tanpa_siklus_tetap_tampil(session_factory, talk):
    html = render(session_factory, talk)
    assert "Belum ada siklus berjalan" in html and "Anggaran siklus" not in html and "To-Do hari ini" in html
