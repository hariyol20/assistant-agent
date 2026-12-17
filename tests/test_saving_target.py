"""Target tabungan bisa diubah per siklus ("target tabungan 1,5jt")."""

from datetime import timedelta

from sqlalchemy import select

from app.finance.service import current_cycle, cycle_snapshot, cycle_target
from app.models import Category
from app.web.modules import finance
from tests.test_debt import at, start


def state(factory) -> tuple[int, dict[str, int]]:
    with factory() as s:
        c = current_cycle(s)
        return cycle_target(c, "ideal"), cycle_snapshot(s, c.id)


def test_target_turun_selisih_ke_lain_lain_dan_bisa_undo(session_factory, talk):
    start(talk)
    reply = talk("target tabungan 1,5jt")
    assert "Rp2.000.000 → Rp1.500.000" in reply and "pindah ke Lain-lain (sekarang Rp1.179.000)" in reply
    target, snap = state(session_factory)
    assert (target, snap["Tabungan"], snap["Lain-lain"]) == (1_500_000, 1_500_000, 1_179_000)
    talk("nabung 1,5jt")
    with session_factory() as s:
        html = finance.render(finance.load(s, talk.now + timedelta(minutes=1)))
    assert "target tercapai" in html
    talk("undo")
    talk("undo")
    target, snap = state(session_factory)
    assert (target, snap["Tabungan"], snap["Lain-lain"]) == (2_000_000, 2_000_000, 679_000)


def test_selisih_bisa_ke_pos_lain(session_factory, talk):
    start(talk)
    reply = talk("target tabungan 1,8jt @MKNMM")
    assert "pindah ke Makan & Minum (sekarang Rp1.700.000)" in reply
    assert state(session_factory)[1]["Lain-lain"] == 679_000


def test_siklus_berikutnya_kembali_dua_juta(session_factory, talk):
    start(talk)
    talk("target tabungan 1jt")
    with session_factory() as s:
        assert int(s.scalar(select(Category.monthly_budget).where(Category.name == "Tabungan"))) == 2_000_000
    talk.now = at(17, 8, month=1, year=2027)
    talk("gaji masuk 5.730.000")
    talk("ya")
    talk("ya")
    target, snap = state(session_factory)
    assert (target, snap["Lain-lain"]) == (2_000_000, 679_000)


def test_target_naik_tidak_boleh_membuat_pos_minus(session_factory, talk):
    start(talk)
    assert "Nggak bisa" in talk("target tabungan 3jt")
    assert state(session_factory)[0] == 2_000_000


def test_anggaran_tabungan_permanen_ikut_menggeser_target(session_factory, talk):
    start(talk)
    talk("anggaran tabungan jadi 1,8jt")
    assert state(session_factory)[0] == 1_800_000
