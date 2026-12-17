"""Pemasukan tambahan langsung ke satu pos: "dapet fee 200rb @MKNMM" (17 Des 2026)."""

from datetime import timedelta

from sqlalchemy import select

from app.finance.service import compute_status, current_cycle
from app.models import Category, Transaction
from app.web.modules import finance
from tests.test_debt import at, owed, start


def budgets(factory, talk) -> dict[str, int]:
    with factory() as s:
        st = compute_status(s, current_cycle(s), talk.now.date())
        return {c.name: st.budget.get(c.id, 0) for c in st.cats}


def rows(factory) -> list[tuple[str, str | None, str | None, int]]:
    with factory() as s:
        q = (select(Transaction.type, Category.name, Transaction.extra_alloc, Transaction.amount)
             .outerjoin(Category, Transaction.category_id == Category.id)
             .where(Transaction.deleted_at.is_(None)).order_by(Transaction.id))
        return [(t, c, x, int(a)) for t, c, x, a in s.execute(q)][1:]  # tanpa gaji


def test_menambah_anggaran_makan_siklus_ini_saja(session_factory, talk):
    start(talk)
    reply = talk("dapet fee 200rb @MKNMM")
    assert "pemasukan tambahan → Makan & Minum" in reply
    assert "Anggaran Makan & Minum siklus ini: Rp1.700.000" in reply and "kembali Rp1.500.000" in reply
    assert "masuk ke mana" not in reply
    assert rows(session_factory) == [("income", "Makan & Minum", "pos", 200_000)]
    assert budgets(session_factory, talk)["Makan & Minum"] == 1_700_000
    assert budgets(session_factory, talk)["Lain-lain"] == 679_000

    with session_factory() as s:
        view = finance.load(s, talk.now + timedelta(minutes=1))
        html = finance.render(view)
    assert next(p for p in view.data.pos if p.name == "Makan & Minum").budget == 1_700_000
    assert "Rp5.930.000" in html  # uang saat ini ikut bertambah

    talk("undo")
    assert budgets(session_factory, talk)["Makan & Minum"] == 1_500_000


def test_siklus_berikutnya_kembali_normal(session_factory, talk):
    start(talk)
    talk("dapet fee 200rb @MKNMM")
    talk.now = at(17, 8, month=1, year=2027)
    talk("gaji masuk 5.730.000")
    talk("ya")
    talk("ya")
    assert budgets(session_factory, talk)["Makan & Minum"] == 1_500_000


def test_tambahan_lain_lain_mengurangi_utang_otomatis(session_factory, talk):
    start(talk)
    talk("servis motor 979rb @LAIN")
    assert owed(session_factory)[0] == 300_000
    talk("dapet bonus 300rb @LAIN")
    assert owed(session_factory)[0] == 0


def test_tambahan_ke_tabungan_langsung_disetor(session_factory, talk):
    start(talk)
    talk("dapet fee 200rb @TBG")
    assert rows(session_factory) == [("income", "Tabungan", "tabung", 200_000),
                                     ("expense", "Tabungan", None, 200_000)]
    assert budgets(session_factory, talk)["Tabungan"] == 2_000_000  # target tidak berubah


def test_kalimat_lain_bukan_pemasukan(session_factory, talk):
    start(talk)
    talk("bayar kos bulanan 1,55jt @KOSAN")
    talk("tambahan paket data 20rb @LAIN")
    assert [(t, c) for t, c, _, _ in rows(session_factory)] == [
        ("expense", "Kos & Tempat Tinggal"), ("expense", "Lain-lain")]


def test_tanpa_kode_tetap_ditanya(session_factory, talk):
    start(talk)
    assert "masuk ke mana" in talk("dapet fee 200rb")
