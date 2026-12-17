"""Saldo tabungan berkurang saat dipinjam dan naik lagi saat utang dibayar."""

from datetime import timedelta

from app.finance.debt import saving_balance
from app.web.modules import finance
from tests.test_debt import start


def total(factory) -> int:
    with factory() as s:
        return saving_balance(s).total


def test_pinjam_mengurangi_saldo_bayar_menambah(session_factory, talk):
    start(talk)
    assert "Saldo tabungan: Rp2.000.000" in talk("nabung 2jt")
    assert "Saldo tabungan: Rp1.700.000" in talk("denda motor 300k @PINJAM")
    assert "Saldo tabungan: Rp1.800.000" in talk("bayar utang 100rb")
    with session_factory() as s:
        html = finance.render(finance.load(s, talk.now + timedelta(minutes=1)))
    assert "Saldo tabungan" in html and "Rp1.800.000" in html
    assert "Setoran bulan ini Rp2.000.000 · minimal Rp1.000.000, ideal Rp2.000.000 · ideal tercapai" in html
    assert "-Rp300.000" in html and "+Rp100.000" in html
    talk("undo")
    talk("undo")
    assert total(session_factory) == 2_000_000


def test_lain_lain_lewat_anggaran_mengurangi_saldo(session_factory, talk):
    start(talk)
    talk("nabung 1jt")
    talk("servis motor 979rb @LAIN")
    assert total(session_factory) == 700_000


def test_saldo_awal_dan_rinciannya(session_factory, talk):
    start(talk)
    reply = talk("saldo tabungan awal 5jt")
    assert "Rp5.000.000" in reply and total(session_factory) == 5_000_000
    talk("denda 300k @PINJAM")
    report = talk("saldo tabungan")
    assert "Saldo tabungan: Rp4.700.000" in report and "-Rp300.000" in report
    talk("undo")
    talk("undo")
    assert total(session_factory) == 0


def test_saldo_minus_diberi_petunjuk(session_factory, talk):
    start(talk)
    talk("denda 300k @PINJAM")
    assert total(session_factory) == -300_000
    with session_factory() as s:
        html = finance.render(finance.load(s, talk.now + timedelta(minutes=1)))
    assert "-Rp300.000" in html and "saldo tabungan awal" in html


def test_pemasukan_dijawab_tabungan_ikut_saldo(session_factory, talk):
    start(talk)
    talk("dapet fee 200rb")
    assert "Saldo tabungan: Rp200.000" in talk("tabungan")


def test_berbagai_cara_bertanya_jumlah_tabungan(session_factory, talk):
    start(talk)
    talk("nabung 2jt")
    for question in ["jumlah tabungan jadi berapa", "tabunganku berapa?", "tabungan saya sekarang berapa",
                     "berapa total tabunganku", "cek saldo tabungan"]:
        reply = talk(question)
        assert "Saldo tabungan: Rp2.000.000" in reply, question
        assert "terpakai" not in reply, question


def test_status_anggaran_tabungan_lewat_llm_tidak_bilang_terpakai(session_factory, talk_llm, fake_llm):
    start(talk_llm)
    talk_llm("nabung 2jt @TBG")
    fake_llm.push_calls(("get_budget_status", {"category": "Tabungan"}))
    reply = talk_llm("gimana tabungan bulan ini")
    assert "Saldo tabungan" in reply and "ideal tercapai" in reply and "terpakai" not in reply


def test_pesan_utang_tidak_mengulang_angka(session_factory, talk):
    start(talk)
    reply = talk("350rb @PINDAH @LAIN")
    assert "Utang ke tabungan: Rp350.000 (dibayar di siklus mulai 17 Jan)." in reply
