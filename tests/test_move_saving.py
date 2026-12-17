"""Pindah tabungan ke satu pos (@PINDAH) dan batas minimal tabungan 1 juta."""

from datetime import timedelta

from app.core.jobs import Outbox, run_due_jobs
from app.finance.debt import saving_balance
from app.finance.service import current_cycle, cycle_snapshot
from app.web.modules import finance
from tests.test_debt import at, owed, start
from tests.test_sprint4 import FakeAdapter


def state(factory) -> tuple[dict[str, int], int]:
    with factory() as s:
        return cycle_snapshot(s, current_cycle(s).id), saving_balance(s).total


def test_pindah_menambah_pos_mengurangi_tabungan_dan_jadi_utang(session_factory, talk):
    start(talk)
    talk("nabung 2jt")
    reply = talk("300rb @PINDAH @LAIN")
    assert "Pindah dari tabungan → Lain-lain: Rp300.000" in reply
    assert "Anggaran Lain-lain siklus ini: Rp979.000" in reply and "Saldo tabungan: Rp1.700.000" in reply
    assert "Utang ke tabungan: Rp300.000" in reply
    snap, balance = state(session_factory)
    assert snap["Lain-lain"] == 979_000 and balance == 1_700_000 and owed(session_factory)[0] == 300_000
    with session_factory() as s:
        view = finance.load(s, talk.now + timedelta(minutes=1))
        html = finance.render(view)
    assert "termasuk Rp300.000 dari tabungan" in html
    assert "Rp5.730.000" in html  # uang saat ini tetap: hanya pindah tempat
    assert "Belum masuk pos" in html and "Rp1.000" in html
    talk("undo")
    snap, balance = state(session_factory)
    assert snap["Lain-lain"] == 679_000 and balance == 2_000_000 and owed(session_factory)[0] == 0


def test_tanpa_pos_ke_lain_lain_dan_kalimat_biasa(session_factory, talk):
    start(talk)
    talk("100rb @PINDAH")
    talk("ambil 200rb dari tabungan buat makan")
    snap, _ = state(session_factory)
    assert snap["Lain-lain"] == 779_000 and snap["Makan & Minum"] == 1_700_000
    assert owed(session_factory)[0] == 300_000


def test_pindah_menutup_lain_lain_yang_sudah_lewat_tanpa_utang_dobel(session_factory, talk):
    start(talk)
    talk("servis motor 779rb @LAIN")
    assert owed(session_factory)[0] == 100_000
    talk("300rb @PINDAH @LAIN")
    assert owed(session_factory)[0] == 300_000


def test_siklus_berikutnya_anggaran_normal_utang_tetap(session_factory, talk):
    start(talk)
    talk("300rb @PINDAH @LAIN")
    talk.now = at(17, 8, month=1, year=2027)
    talk("gaji masuk 5.730.000")
    talk("ya")
    talk("ya")
    snap, _ = state(session_factory)
    assert snap["Lain-lain"] == 679_000 and owed(session_factory)[0] == 300_000


def test_batas_minimal_dan_ideal_tabungan(session_factory, talk):
    start(talk)
    assert "belum mencapai minimal" in talk("nabung 500rb")
    assert "aman, di atas minimal" in talk("nabung 700rb")
    assert "ideal tercapai" in talk("nabung 800rb")


def test_seminggu_terakhir_diingatkan_bila_di_bawah_minimal(session_factory, talk):
    start(talk)
    talk("nabung 500rb")
    box = FakeAdapter()
    with session_factory() as s:
        assert run_due_jobs(s, at(20, 5), Outbox(box, "111")) == []
    assert not any("belum mencapai minimal" in m for m in box.sent)
    with session_factory() as s:
        assert run_due_jobs(s, at(12, 5, month=1, year=2027), Outbox(box, "111")) == []
    assert any("belum mencapai minimal" in m for m in box.sent)
