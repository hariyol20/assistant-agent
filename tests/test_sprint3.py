"""Sprint 3: peringatan anggaran 80%/100%/laju, tagihan kos, snapshot anggaran siklus lalu.

Jam tes: 17 Des 2026 10.00 WIB (awal siklus 17 Des - 16 Jan, 31 hari) kecuali diubah.
"""

from datetime import UTC, date, datetime

from sqlalchemy import func, select

from app.core.agent import rule_route
from app.finance.alerts import levels_reached
from app.finance.bills import due_on, occurrences
from app.models import BillPayment, BudgetAlert, RecurringBill


def at(day: int, month: int = 12, year: int = 2026) -> datetime:
    return datetime(year, month, day, 3, 0, tzinfo=UTC)  # 10.00 WIB


def start_cycle(talk) -> None:
    talk("kiriman masuk 5.729.000")
    talk("ya")


def alerts(session_factory) -> set[tuple[int, str]]:
    with session_factory() as s:
        return set(s.execute(select(BudgetAlert.category_id, BudgetAlert.level)).tuples())


# --- fungsi murni --------------------------------------------------------------------

def test_levels_reached():
    assert levels_reached(0, 100, 1, 31, True) == []
    assert levels_reached(79, 100, 31, 31, True) == []
    assert levels_reached(80, 100, 1, 31, True) == ["80"]
    assert levels_reached(100, 100, 1, 31, True) == ["80", "100"]
    assert levels_reached(150, 100, 1, 31, True) == ["80", "100"]
    assert levels_reached(10, 0, 1, 31, True) == []  # tanpa anggaran
    # laju: contoh PRD, 70% padahal baru hari ke-12 dari 30 (40%)
    assert levels_reached(70, 100, 12, 30, True) == ["pace"]
    assert levels_reached(70, 100, 12, 30, False) == []  # bukan kategori jatah harian
    assert levels_reached(45, 100, 1, 31, True) == []  # < 50%: belum diperingatkan
    assert levels_reached(70, 100, 20, 30, True) == []  # sesuai porsi hari berjalan


def test_tanggal_tagihan():
    assert due_on(2027, 2, 31) == date(2027, 2, 28)
    assert occurrences(date(2026, 12, 17), 20) == [
        date(2026, 11, 20), date(2026, 12, 20), date(2027, 1, 20), date(2027, 2, 20)]


def test_rule_route_tagihan():
    today = date(2026, 12, 17)
    for text in ("kos udah dibayar belum?", "tagihan kos kapan?", "kos udah lunas?"):
        [call] = rule_route(text, today)
        assert (call.name, call.args) == ("get_budget_status", {"category": "Kos & Tempat Tinggal"}), text
    [call] = rule_route("ingetin bayar kos tgl 20", today)
    assert call.name == "add_task"
    [call] = rule_route("bayar kos 1.550.000", today)
    assert call.name == "add_transactions"


# --- peringatan anggaran -------------------------------------------------------------

def test_peringatan_80_lalu_100_tidak_diulang(talk, session_factory):
    start_cycle(talk)
    reply = talk("ojol 110rb")  # Transport 130.000 -> 85%
    assert "⚠️ Transport sudah 85% dari anggaran (Rp110.000 / Rp130.000). Sisa Rp20.000 untuk 31 hari" in reply
    assert "⚠️ Transport" not in talk("parkir 2000")  # 86%: sudah diperingatkan
    reply = talk("ojol 30rb")  # 142.000 / 130.000
    assert "🚨 Anggaran Transport sudah lewat: Rp142.000 dari Rp130.000 (109%), lebih Rp12.000." in reply
    assert "⚠️" not in reply.split("🚨")[1]  # satu peringatan per kategori (level tertinggi)
    assert "🚨" not in talk("parkir 2000")
    assert {lv for _, lv in alerts(session_factory)} == {"80", "100"}


def test_langsung_100_mencatat_80_juga(talk, session_factory):
    start_cycle(talk)
    reply = talk("ojol 140rb")
    assert "🚨 Anggaran Transport sudah lewat" in reply and "85%" not in reply
    assert {lv for _, lv in alerts(session_factory)} == {"80", "100"}
    assert "⚠️ Transport" not in talk("parkir 2000")


def test_undo_menghapus_status_peringatan(talk, session_factory):
    start_cycle(talk)
    assert "⚠️ Transport sudah 85%" in talk("ojol 110rb")
    talk("undo")
    assert alerts(session_factory) == set()
    assert "⚠️ Transport sudah 85%" in talk("ojol 110rb")  # boleh muncul lagi


def test_peringatan_laju(talk, session_factory):
    start_cycle(talk)
    assert "📈" not in talk("makan 400rb")  # 27% di hari ke-1: < 50%, belum
    talk.now = at(28)  # hari ke-12 dari 31 (39%)
    reply = talk("makan 650rb")  # 1.050.000 / 1.500.000 = 70%
    assert "📈 Makan & Minum sudah 70% dari anggaran, padahal baru hari ke-12 dari 31." in reply
    assert "sisa Rp450.000 untuk 20 hari (~Rp22.500/hari)" in reply
    assert "📈" not in talk("kopi 10rb")  # tidak diulang
    assert "⚠️ Makan & Minum sudah 81%" in talk("makan 160rb")  # 1.220.000 -> naik ke 80%


def test_listrik_tanpa_laju_dan_pas_100_bukan_alarm(talk):
    start_cycle(talk)
    reply = talk("token listrik 150rb")
    assert "ℹ️ Anggaran Listrik siklus ini sudah terpakai semua (Rp150.000)." in reply
    assert "🚨" not in reply and "📈" not in reply


def test_kategori_tetap_dan_tabungan_tanpa_peringatan(talk, session_factory):
    start_cycle(talk)
    reply = talk("nabung 1,8jt")
    assert "⚠️" not in reply and "🚨" not in reply
    talk("bayar kos 1.550.000")
    assert alerts(session_factory) == set()


def test_tanpa_siklus_tanpa_peringatan(talk, session_factory):
    reply = talk("ojol 140rb")
    assert "✅ Tercatat" in reply and "🚨" not in reply
    assert alerts(session_factory) == set()


def test_transaksi_sebelum_siklus_tidak_memicu(talk, session_factory):
    start_cycle(talk)
    talk("kemarin ojol 140rb")  # 16 Des: siklus lalu (belum ada) -> bukan siklus ini
    assert alerts(session_factory) == set()


def test_koreksi_nominal_memicu_peringatan(talk):
    start_cycle(talk)
    talk("ojol 50rb")
    reply = talk("yang ojol harusnya 110rb")
    assert "Rp50.000 → Rp110.000" in reply
    assert "⚠️ Transport sudah 85%" in reply


# --- tagihan kos ---------------------------------------------------------------------

def test_seed_tagihan_kos(session_factory):
    with session_factory() as s:
        [bill] = s.scalars(select(RecurringBill)).all()
    assert (bill.name, int(bill.amount), bill.day_of_month, bill.remind_days_before) == ("Kos", 1_550_000, 20, 3)


def test_awal_siklus_mengingatkan_kos(talk):
    talk("kiriman masuk 5.729.000")
    reply = talk("ya")
    assert "📌 Kos Rp1.550.000 jatuh tempo Min, 20 Des (3 hari lagi), belum dibayar" in reply


def test_awal_siklus_kos_sudah_lunas(talk):
    talk("bayar kos 1.550.000")
    talk("kiriman masuk 5.729.000")
    reply = talk("ya")
    assert "✅ Kos 20 Des sudah lunas" in reply and "📌" not in reply


def test_bayar_kos_menandai_lunas_dan_undo(talk, session_factory):
    start_cycle(talk)
    assert "belum dibayar" in talk("kos udah dibayar belum?")
    reply = talk("bayar kos 1.550.000")
    assert "🏠 Tagihan Kos (Min, 20 Des): lunas ✅" in reply
    assert "✅ Kos 20 Des sudah lunas" in talk("kos udah dibayar belum?")
    with session_factory() as s:
        [pay] = s.scalars(select(BillPayment)).all()
    assert pay.due_date == date(2026, 12, 20)

    talk("undo")
    with session_factory() as s:
        assert s.scalar(select(func.count()).select_from(BillPayment)) == 0
    assert "belum dibayar" in talk("kos udah dibayar belum?")


def test_bayar_kos_dicicil(talk):
    reply = talk("bayar kos 1jt")
    assert "🏠 Tagihan Kos (Min, 20 Des): baru dibayar Rp1.000.000, kurang Rp550.000." in reply
    assert "baru dibayar Rp1.000.000 (kurang Rp550.000)" in talk("kos udah dibayar belum?")
    assert "lunas ✅" in talk("bayar kos 550rb")


def test_kos_telat_dan_berikutnya(talk):
    talk.now = at(25)
    reply = talk("tagihan kos kapan?")
    assert "⚠️ Kos Rp1.550.000 jatuh tempo Min, 20 Des (lewat 5 hari), belum dibayar" in reply
    assert "(Min, 20 Des): lunas ✅" in talk("bayar kos 1.550.000")  # telat tetap untuk 20 Des
    reply = talk("kos udah dibayar belum?")
    assert ("✅ Kos 20 Des sudah lunas. Berikutnya: Kos Rp1.550.000 jatuh tempo Rab, 20 Jan "
            "(26 hari lagi), belum dibayar") in reply


def test_bayar_kos_kedua_untuk_bulan_berikutnya(talk, session_factory):
    talk("bayar kos 1.550.000")
    talk.now = at(10, 1, 2027)
    assert "(Rab, 20 Jan): lunas ✅" in talk("bayar kos 1.550.000")
    with session_factory() as s:
        dues = sorted(s.scalars(select(BillPayment.due_date)))
    assert dues == [date(2026, 12, 20), date(2027, 1, 20)]


def test_status_anggaran_menampilkan_tagihan(talk):
    start_cycle(talk)
    reply = talk("sisa jatah harian berapa?")
    assert "📌 Kos Rp1.550.000 jatuh tempo Min, 20 Des (3 hari lagi), belum dibayar" in reply


def test_hapus_transaksi_kos_membatalkan_lunas(talk):
    talk("bayar kos 1.550.000")
    talk("hapus yang bayar kos")
    assert "belum dibayar" in talk("kos udah dibayar belum?")


def test_llm_tanya_kos(talk_llm, fake_llm):
    fake_llm.push_calls(("get_budget_status", {"category": "Kos & Tempat Tinggal"}))
    reply = talk_llm("kos bulan ini udah aman?")
    assert "📌 Kos Rp1.550.000 jatuh tempo Min, 20 Des" in reply


# --- snapshot anggaran siklus lalu ---------------------------------------------------

def test_siklus_lalu_memakai_snapshot_anggaran(talk):
    start_cycle(talk)
    talk("makan 1,2jt, ojol 50rb")
    talk("nabung 1,8jt")
    talk.now = at(17, 1, 2027)
    start_cycle(talk)
    talk("anggaran makan jadi 2jt")  # hanya siklus baru (dan berikutnya)
    reply = talk("siklus lalu habis buat apa?")
    lines = reply.splitlines()
    assert lines[0].startswith("📊 Siklus lalu (17 Des – 16 Jan): pengeluaran Rp1.250.000 dari anggaran")
    assert "1. Makan & Minum: Rp1.200.000 (96%) · anggaran Rp1.500.000 (80%)" in lines
    assert "2. Transport: Rp50.000 (4%) · anggaran Rp130.000 (38%)" in lines
    assert "💰 Tabungan Rp1.800.000 (target min Rp1.800.000, ideal Rp2.000.000): ✅ minimal tercapai" in lines
    # status siklus berjalan memakai snapshot siklus baru
    assert "Rp0 / Rp2.000.000" in talk("sisa jatah harian berapa?")
