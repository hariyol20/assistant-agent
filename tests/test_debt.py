"""Utang ke tabungan sendiri (@PINJAM, Lain-lain lewat anggaran, "bayar utang")."""

from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from app.core.jobs import Outbox, run_due_jobs
from app.finance.debt import debt
from app.models import Category, Transaction
from app.web.modules import finance, home
from tests.test_sprint4 import FakeAdapter

WIB = timezone(timedelta(hours=7))


def at(day: int, hh: int, month: int = 12, year: int = 2026) -> datetime:
    return datetime(year, month, day, hh, 0, tzinfo=WIB).astimezone(timezone.utc)


def start(talk, when=None):
    talk.now = when or at(17, 8)
    talk("gaji masuk 5.730.000")
    talk("ya")
    talk("ya")


def owed(factory):
    with factory() as s:
        d = debt(s)
        return d.remaining, d.overdue, d.upcoming


def txs(factory) -> list[tuple[str, str | None, int]]:
    with factory() as s:
        q = (select(Transaction.type, Category.name, Transaction.amount)
             .outerjoin(Category, Transaction.category_id == Category.id)
             .where(Transaction.deleted_at.is_(None), Transaction.type != "income").order_by(Transaction.id))
        return [(t, c, int(a)) for t, c, a in s.execute(q)]


def test_pinjam_jadi_utang_tanpa_memotong_jatah(session_factory, talk):
    start(talk)
    reply = talk("bayar denda motor 300k @PINJAM")
    assert "pakai tabungan, jadi utang" in reply and "Utang ke tabungan: Rp300.000" in reply
    assert "bayar di siklus mulai 17 Jan" in reply
    assert txs(session_factory) == [("loan", None, 300_000)]
    assert "Sisa jatah makan hari ini: Rp50.000" in talk("parkir 2rb @LAIN")  # pinjaman tidak memotong jatah
    assert owed(session_factory) == (300_000, 0, 300_000)
    talk("undo")
    talk("undo")
    assert owed(session_factory) == (0, 0, 0)


def test_lain_lain_lewat_anggaran_otomatis_jadi_utang(session_factory, talk):
    start(talk)
    reply = talk("servis motor 979rb @LAIN")
    assert "Ini jadi utang yang dibayar siklus depan" in reply
    assert owed(session_factory) == (300_000, 0, 300_000)
    assert "Lain-lain lewat anggaran: Rp300.000" in talk("utang")


def test_bayar_utang_bertahap_lalu_lunas(session_factory, talk):
    start(talk)
    talk("denda motor 300k @PINJAM")
    reply = talk("bayar utang 100rb")
    assert "Bayar utang tabungan: Rp100.000" in reply and "Rp200.000" in reply
    assert owed(session_factory)[0] == 200_000
    assert "kelebihan" in talk("bayar utang 500rb") and owed(session_factory)[0] == 200_000
    assert "lunas" in talk("lunasi utang").lower()
    assert owed(session_factory)[0] == 0
    assert "Nggak ada utang" in talk("utang")
    talk("undo")
    assert owed(session_factory)[0] == 200_000


def test_utang_ke_orang_lain_tetap_pengeluaran_biasa(session_factory, talk):
    start(talk)
    talk("denda 300k @PINJAM")
    talk("bayar utang Budi 50rb")
    assert [t for t, _, _ in txs(session_factory)] == ["loan", "expense"]
    assert owed(session_factory)[0] == 300_000


def test_yang_sudah_dicatat_bisa_dijadikan_pinjaman(session_factory, talk):
    start(talk)
    talk("denda motor 300rb @LAIN")
    reply = talk("yang denda motor @PINJAM")
    assert "dibayar pakai tabungan" in reply
    assert txs(session_factory) == [("loan", None, 300_000)]
    talk("undo")
    assert txs(session_factory) == [("expense", "Lain-lain", 300_000)]


def test_utang_terbawa_ke_siklus_baru(session_factory, talk):
    start(talk)
    talk("denda motor 300k @PINJAM")
    talk.now = at(17, 8, month=1, year=2027)
    talk("gaji masuk 5.730.000")
    reply = talk("ya")
    if "Utang ke tabungan" not in reply:
        reply = talk("ya")
    assert "Utang ke tabungan: Rp300.000" in reply and "dari siklus lalu" in reply
    assert owed(session_factory) == (300_000, 300_000, 0)


def test_ringkasan_pagi_menyebut_utang(session_factory, talk):
    start(talk)
    talk("denda motor 300k @PINJAM")
    box = FakeAdapter()
    with session_factory() as s:
        assert run_due_jobs(s, at(18, 5), Outbox(box, "111")) == []
    assert any("Utang ke tabungan: Rp300.000" in m for m in box.sent)


def test_beranda_dan_keuangan_menampilkan_utang(session_factory, talk):
    start(talk)
    talk("<i>denda</i> 300k @PINJAM")
    now = talk.now + timedelta(minutes=1)
    with session_factory() as s:
        beranda = home.render(home.load(s, now))
        keuangan = finance.render(finance.load(s, now))
    for html in (beranda, keuangan):
        assert "Utang ke tabungan Rp300.000" in html and "17 Jan" in html
        assert "<i>denda" not in html.lower()
    assert "Rp5.430.000" in keuangan  # uang saat ini berkurang oleh yang dipinjam


def test_tanpa_utang_tidak_ada_catatan(session_factory, talk):
    start(talk)
    with session_factory() as s:
        assert "Utang ke tabungan" not in home.render(home.load(s, talk.now))
