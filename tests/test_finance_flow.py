"""Alur Sprint 1 di Postgres dev: catat, koreksi, undo, siklus, status, rekap, anggaran.

Jam tes: 17 Des 2026 10.00 WIB (lihat conftest.DEFAULT_NOW) kecuali diubah.
"""

from datetime import UTC, date, datetime

from sqlalchemy import func, select

from app.finance.service import PENDING_KEY
from app.llm.base import LLMError
from app.models import ActionLog, BudgetCycle, Category, CycleBudget, ErrorLog, Setting, Transaction


def live_tx(session_factory) -> list[Transaction]:
    with session_factory() as s:
        return list(s.scalars(
            select(Transaction).where(Transaction.deleted_at.is_(None)).order_by(Transaction.id)
        ))


def cat_of(session_factory, tx: Transaction) -> str:
    with session_factory() as s:
        return s.get(Category, tx.category_id).name


def cycles(session_factory) -> list[BudgetCycle]:
    with session_factory() as s:
        return list(s.scalars(select(BudgetCycle).order_by(BudgetCycle.id)))


# --- contoh pesan HANDOFF bagian 11 --------------------------------------------------

def test_banyak_transaksi_satu_pesan(talk, session_factory):
    reply = talk("makan siang 25rb, kopi 18k, parkir 2000")
    txs = live_tx(session_factory)
    assert [(t.description, int(t.amount)) for t in txs] == [
        ("Makan siang", 25_000), ("Kopi", 18_000), ("Parkir", 2_000)
    ]
    assert [cat_of(session_factory, t) for t in txs] == ["Makan & Minum", "Lain-lain", "Lain-lain"]
    assert all(t.tx_date == date(2026, 12, 17) and t.type == "expense" for t in txs)
    assert "✅ Tercatat (Kam, 17 Des)" in reply
    assert "Pengeluaran hari ini: Rp45.000" in reply
    assert 'undo' in reply


def test_koreksi_lalu_undo_bertahap(talk, session_factory):
    talk("makan siang 25rb, kopi 18k, parkir 2000")
    reply = talk("yang kopi tadi salah, harusnya 15rb")
    assert "Rp18.000 → Rp15.000" in reply
    assert [int(t.amount) for t in live_tx(session_factory)] == [25_000, 15_000, 2_000]

    reply = talk("undo")  # batalkan koreksi
    assert "↩️" in reply
    assert [int(t.amount) for t in live_tx(session_factory)] == [25_000, 18_000, 2_000]

    talk("undo")  # batalkan pencatatan (satu pesan = satu grup)
    assert live_tx(session_factory) == []
    with session_factory() as s:  # soft delete: baris tetap ada
        assert s.scalar(select(func.count()).select_from(Transaction)) == 3

    assert talk("undo") == "Nggak ada yang bisa di-undo."


def test_hapus_soft_delete_dan_undo(talk, session_factory):
    talk("bakso 15rb")
    reply = talk("hapus yang bakso")
    assert "🗑️ Dihapus: Bakso Rp15.000" in reply
    assert live_tx(session_factory) == []
    talk("undo")
    assert [t.description for t in live_tx(session_factory)] == ["Bakso"]


def test_tanggal_kemarin(talk, session_factory):
    talk("kemarin bakso 15rb dan es teh 5rb")
    assert {t.tx_date for t in live_tx(session_factory)} == {date(2026, 12, 16)}


# --- siklus minimal ------------------------------------------------------------------

def test_kiriman_memulai_siklus_setelah_ya(talk, session_factory):
    reply = talk("kiriman masuk 5.729.000")
    assert "Mulai siklus baru hari ini?" in reply
    assert "di atas Rp5.000.000" in reply  # konfirmasi tambahan nominal besar
    assert live_tx(session_factory) == [] and cycles(session_factory) == []

    reply = talk("ya")
    txs = live_tx(session_factory)
    assert [(t.type, t.income_kind, int(t.amount)) for t in txs] == [("income", "base", 5_729_000)]
    [cycle] = cycles(session_factory)
    assert cycle.start_date == date(2026, 12, 17) and cycle.end_date is None
    assert "17 Des – Sab, 16 Jan (31 hari)" in reply
    assert "Jatah harian fleksibel: ~Rp70.300/hari (makan ~Rp48.400/hari)" in reply
    with session_factory() as s:
        snap = {r.category_id: int(r.amount) for r in s.scalars(select(CycleBudget))}
    assert len(snap) == 4 and sum(snap.values()) == 5_729_000


def test_kiriman_catat_aja_tanpa_siklus(talk, session_factory):
    talk("kiriman masuk 5.729.000")
    talk("catat aja")
    assert len(live_tx(session_factory)) == 1
    assert cycles(session_factory) == []


def test_kiriman_batal(talk, session_factory):
    talk("kiriman masuk 5.729.000")
    assert "batal" in talk("batal").lower()
    assert live_tx(session_factory) == [] and cycles(session_factory) == []


def test_undo_siklus_mengembalikan_semua(talk, session_factory):
    talk("kiriman masuk 5.729.000")
    talk("ya")
    reply = talk("undo")
    assert "Siklus mulai" in reply
    assert live_tx(session_factory) == [] and cycles(session_factory) == []
    with session_factory() as s:
        assert s.scalar(select(func.count()).select_from(CycleBudget)) == 0


def test_siklus_kedua_menutup_siklus_lama_dan_undo_membuka_lagi(talk, session_factory):
    talk("kiriman masuk 5.729.000")
    talk("ya")
    talk.now = datetime(2027, 1, 16, 3, 0, tzinfo=UTC)
    talk("kiriman masuk 5.729.000")
    reply = talk("ya")
    old, new = cycles(session_factory)
    assert old.end_date == date(2027, 1, 15)
    assert new.start_date == date(2027, 1, 16) and new.end_date is None
    assert "(32 hari)" in reply  # 16 Jan -> 17 Feb
    talk("undo")
    [only] = cycles(session_factory)
    assert only.id == old.id and only.end_date is None


def test_sisa_jatah_harian(talk, session_factory):
    talk("kiriman masuk 5.729.000")
    talk("ya")
    talk("makan siang 25rb, kopi 18k, parkir 2000")
    reply = talk("sisa jatah harian berapa?")
    assert "hari ke-1/31 (sisa 31 hari)" in reply
    # 2.179.000 / 31 = 70.290 -> Rp70.300; sisa 70.290 - 45.000 = 25.290 -> Rp25.300
    assert "Jatah fleksibel hari ini: Rp70.300 · terpakai Rp45.000 · sisa Rp25.300" in reply
    # Makan: 1.500.000 / 31 = 48.387; terpakai 25.000 (kopi = jajan) -> sisa 23.387
    assert "Makan hari ini: jatah Rp48.400 · terpakai Rp25.000 · sisa Rp23.400" in reply

    # Hari berikutnya: sisa anggaran dibagi sisa hari (30), bukan 30 tetap dari awal.
    talk.now = datetime(2026, 12, 18, 3, 0, tzinfo=UTC)
    reply = talk("sisa jatah harian berapa?")
    assert "hari ke-2/31 (sisa 30 hari)" in reply
    assert "Jatah fleksibel hari ini: Rp71.100" in reply  # (2.179.000 - 45.000) / 30 = 71.133


def test_tabungan_dan_kos_tidak_masuk_jatah(talk, session_factory):
    talk("kiriman masuk 5.729.000")
    talk("ya")
    talk("nabung 2jt")
    talk("bayar kos 1.550.000")
    reply = talk("sisa jatah harian berapa?")
    assert "Jatah fleksibel hari ini: Rp70.300 · terpakai Rp0" in reply
    assert "💰 Tabungan Rp2.000.000 (target Rp2.000.000)" in reply


def test_status_tanpa_siklus(talk):
    assert "Belum ada siklus berjalan" in talk("sisa jatah harian berapa?")


# --- rekap & anggaran ----------------------------------------------------------------

def test_rekap_paling_banyak_habis_buat_apa(talk):
    talk("kiriman masuk 5.729.000")
    talk("ya")
    talk("makan siang 25rb, kopi 18k, parkir 2000, bayar kos 1.550.000")
    reply = talk("bulan ini paling banyak habis buat apa?")
    lines = reply.splitlines()
    assert lines[0] == "📊 Siklus ini (17 Des – hari ini): pengeluaran Rp45.000"
    assert lines[1] == "1. Makan & Minum: Rp25.000 (56%)"
    assert lines[2] == "2. Lain-lain: Rp20.000 (44%)"
    assert "Kos & Tempat Tinggal Rp1.550.000" in lines[-1]  # kos terpisah


def test_set_budget_dan_undo(talk, session_factory):
    talk("kiriman masuk 5.729.000")
    talk("ya")
    reply = talk("anggaran lain-lain jadi 700rb")
    assert "Rp679.000 → Rp700.000" in reply
    with session_factory() as s:
        cat = s.scalar(select(Category).where(Category.name == "Lain-lain"))
        assert int(cat.monthly_budget) == 700_000
        cb = s.scalar(select(CycleBudget).where(CycleBudget.category_id == cat.id))
        assert int(cb.amount) == 700_000
    talk("undo")
    with session_factory() as s:
        cat = s.scalar(select(Category).where(Category.name == "Lain-lain"))
        cb = s.scalar(select(CycleBudget).where(CycleBudget.category_id == cat.id))
        assert int(cat.monthly_budget) == 679_000 and int(cb.amount) == 679_000


# --- konfirmasi & klarifikasi -------------------------------------------------------

def test_nominal_besar_minta_konfirmasi(talk, session_factory):
    reply = talk("beli laptop 6jt")
    assert "Yakin?" in reply and live_tx(session_factory) == []
    talk("ya")
    assert [int(t.amount) for t in live_tx(session_factory)] == [6_000_000]


def test_edit_ke_nominal_besar_minta_konfirmasi(talk, session_factory):
    talk("kopi 18rb")
    assert "Yakin?" in talk("yang kopi harusnya 6jt")
    assert int(live_tx(session_factory)[0].amount) == 18_000
    talk("ya")
    assert int(live_tx(session_factory)[0].amount) == 6_000_000


def test_klarifikasi_nominal(talk, session_factory):
    reply = talk("makan siang")
    assert reply == "Makan siang berapa nominalnya?"
    talk("25rb")
    assert [(t.description, int(t.amount)) for t in live_tx(session_factory)] == [("Makan siang", 25_000)]


def test_pertanyaan_tertunda_batal_jika_pesan_lain(talk, session_factory):
    talk("kiriman masuk 5.729.000")
    reply = talk("kopi 10rb")
    assert reply.startswith("(Pertanyaan sebelumnya kuanggap batal.)")
    assert [t.description for t in live_tx(session_factory)] == ["Kopi"]
    with session_factory() as s:
        assert s.get(Setting, PENDING_KEY).value == ""


def test_ya_tanpa_pertanyaan(talk):
    assert "Nggak ada yang lagi nunggu" in talk("ya")


def test_pemasukan_tambahan_ditanya_alokasi(talk, session_factory):
    reply = talk("dapet fee 500rb")
    assert "tabungan atau jatah biasa" in reply
    talk("tabungan")
    [tx] = live_tx(session_factory)
    assert (tx.type, tx.income_kind, tx.extra_alloc) == ("income", "extra", "saving")


def test_action_log_dicatat(talk, session_factory):
    talk("kopi 10rb")
    with session_factory() as s:
        [a] = s.scalars(select(ActionLog)).all()
    assert (a.entity, a.action, a.after_json["amount"]) == ("transaction", "create", 10_000)


# --- jalur LLM (tiruan) -------------------------------------------------------------

def test_llm_tool_call_dipakai(talk_llm, fake_llm, session_factory):
    fake_llm.push_calls(("add_transactions", {"items": [
        {"description": "Makan siang", "amount_text": "25rb", "category": "Makan & Minum", "type": "expense"},
        {"description": "Ojol", "amount_text": "18k", "category": "Lain-lain", "type": "expense",
         "date_text": "tadi"},
    ]}))
    talk_llm("tadi makan siang 25rb terus ojol 18k")
    txs = live_tx(session_factory)
    assert [(t.description, int(t.amount)) for t in txs] == [("Makan siang", 25_000), ("Ojol", 18_000)]
    assert cat_of(session_factory, txs[1]) == "Lain-lain"


def test_llm_nominal_karangan_ditolak(talk_llm, fake_llm, session_factory):
    fake_llm.push_calls(("add_transactions", {"items": [
        {"description": "Kopi", "amount_text": "30rb", "category": "Makan & Minum", "type": "expense"},
    ]}))
    talk_llm("kopi 18k")
    assert [int(t.amount) for t in live_tx(session_factory)] == [18_000]  # dari pesan, bukan LLM


def test_llm_tanggal_karangan_diabaikan(talk_llm, fake_llm, session_factory):
    fake_llm.push_calls(("add_transactions", {"items": [
        {"description": "Kopi", "amount_text": "18k", "type": "expense", "date_text": "kemarin"},
    ]}))
    talk_llm("kopi 18k")
    assert live_tx(session_factory)[0].tx_date == date(2026, 12, 17)


def test_llm_teks_tanpa_tool_tidak_menipu(talk_llm, fake_llm, session_factory):
    fake_llm.push_calls(text="Siap, sudah kucatat!")
    talk_llm("kopi 18k")
    assert [int(t.amount) for t in live_tx(session_factory)] == [18_000]


def test_llm_obrolan_biasa(talk_llm, fake_llm):
    fake_llm.push_calls(text="Halo juga! Ada yang mau dicatat?")
    assert talk_llm("halo") == "Halo juga! Ada yang mau dicatat?"


def test_llm_gagal_pakai_pola_kode_dan_catat_error(talk_llm, fake_llm, session_factory):
    fake_llm.queue.append(LLMError("fake: HTTP 429 rate_limit_exceeded"))
    talk_llm("parkir 2000")
    assert [int(t.amount) for t in live_tx(session_factory)] == [2_000]
    with session_factory() as s:
        [err] = s.scalars(select(ErrorLog)).all()
    assert err.where_ == "llm" and "429" in err.message


def test_llm_kategori_kosong_dianggap_semua(talk_llm, fake_llm):
    fake_llm.push_calls(("get_budget_status", {"category": ""}))
    assert "Belum ada siklus berjalan" in talk_llm("sisa jatah harian berapa?")


# --- 4 pos (HANDOFF 3b) -------------------------------------------------------------

def test_gaji_memulai_siklus(talk, session_factory):
    assert "Mulai siklus baru hari ini?" in talk("gaji masuk 5.729.000")
    reply = talk("ya")
    assert "Tabungan Rp2.000.000 · Lain-lain Rp679.000" in reply and 'catat "nabung 2jt"' in reply
    [cycle] = cycles(session_factory)
    assert int(cycle.savings_target_min) == int(cycle.savings_target_ideal) == 2_000_000


def test_sebelum_gaji_status_menyebut_rencana(talk):
    talk.now = datetime(2026, 12, 8, 3, 0, tzinfo=UTC)
    reply = talk("sisa jatah harian berapa?")
    assert "Belum ada siklus berjalan" in reply and "Kam, 17 Des" in reply and "Lain-lain Rp679.000" in reply


def test_lain_lain_lewat_ditutup_tabungan(talk):
    talk("gaji masuk 5.729.000")
    talk("ya")
    reply = talk("servis motor 1jt")  # 1.000.000 - 679.000 = 321.000 dari tabungan
    assert "🪣 Lain-lain lewat Rp321.000 siklus ini → diambil dari tabungan" in reply
    assert "sisa tabungan siklus ini Rp1.679.000" in reply
    # Jatah makan tidak ikut terpotong oleh bagian yang ditutup tabungan.
    talk.now = datetime(2026, 12, 18, 3, 0, tzinfo=UTC)
    reply = talk("sisa jatah harian berapa?")
    assert "Jatah fleksibel hari ini: Rp50.000" in reply  # (2.179.000 - 679.000) / 30
    assert "🍚 Makan hari ini: jatah Rp50.000" in reply


def test_llm_jajan_tetap_lain_lain(talk_llm, fake_llm, session_factory):
    fake_llm.push_calls(("add_transactions", {"items": [
        {"description": "Kopi", "amount_text": "18k", "category": "Makan & Minum", "type": "expense"},
    ]}))
    talk_llm("kopi 18k")
    assert cat_of(session_factory, live_tx(session_factory)[0]) == "Lain-lain"
