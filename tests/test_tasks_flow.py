"""Alur Sprint 2 di Postgres dev: tambah, daftar, selesai, ubah jadwal, hapus, undo, T-07.

Jam tes: Kamis 17 Des 2026 10.00 WIB (conftest.DEFAULT_NOW) kecuali diubah.
"""

from datetime import UTC, date, datetime, time

from sqlalchemy import select

from app.finance.fmt import WIB
from app.models import ActionLog, Task, Transaction
from app.tasks.service import due_time


def tasks(session_factory, include_cancelled: bool = False) -> list[Task]:
    with session_factory() as s:
        q = select(Task).order_by(Task.id)
        if not include_cancelled:
            q = q.where(Task.status != "cancelled")
        return list(s.scalars(q))


def summary(session_factory) -> list[tuple]:
    return [(t.title, t.due_date, due_time(t), t.status) for t in tasks(session_factory)]


def at(talk, y, m, d, hh=10, mm=0):
    talk.now = datetime(y, m, d, hh, mm, tzinfo=WIB).astimezone(UTC)


# --- tambah --------------------------------------------------------------------------

def test_contoh_prd_tambah_dua_tugas(talk, session_factory):
    reply = talk("besok jam 10 meeting sama klien, jam 3 sore bayar listrik")
    assert summary(session_factory) == [
        ("Meeting sama klien", date(2026, 12, 18), time(10, 0), "open"),
        ("Bayar listrik", date(2026, 12, 18), time(15, 0), "open"),
    ]
    t = tasks(session_factory)[0]
    assert t.due_at == datetime(2026, 12, 18, 3, 0, tzinfo=UTC)  # disimpan UTC
    assert "✅ Dicatat untuk Jum, 18 Des:" in reply
    assert "• 10.00 Meeting sama klien" in reply and "• 15.00 Bayar listrik" in reply
    assert "undo" in reply
    with session_factory() as s:  # bukan transaksi keuangan
        assert s.scalars(select(Transaction)).all() == []
        assert {a.entity for a in s.scalars(select(ActionLog))} == {"task"}


def test_undo_tambah_tugas(talk, session_factory):
    talk("lusa jam 9 ke dokter gigi")
    assert len(tasks(session_factory)) == 1
    reply = talk("undo")
    assert "Tugas dibatalkan: Ke dokter gigi" in reply
    assert tasks(session_factory) == []
    assert [t.status for t in tasks(session_factory, include_cancelled=True)] == ["cancelled"]


def test_pengingat_bernominal_jadi_tugas(talk, session_factory):
    reply = talk("ingetin bayar kos 1,55jt tgl 20")
    assert summary(session_factory) == [("Bayar kos 1,55jt", date(2026, 12, 20), None, "open")]
    assert "Min, 20 Des" in reply
    with session_factory() as s:
        assert s.scalars(select(Transaction)).all() == []


def test_tugas_tanpa_tanggal(talk, session_factory):
    reply = talk("ingetin beli galon")
    assert summary(session_factory) == [("Beli galon", None, None, "open")]
    assert "tanpa tanggal" in reply
    assert "1 tugas tanpa tanggal" in talk("hari ini ngapain aja?")


def test_tugas_berulang_satu_baris_per_kejadian(talk, session_factory):
    reply = talk("tiap Senin jam 6 olahraga")
    rows = tasks(session_factory)
    assert len(rows) == 8
    assert rows[0].due_date == date(2026, 12, 21) and rows[-1].due_date == date(2027, 2, 8)
    assert {r.series_id for r in rows} == {rows[0].id}
    assert {r.recurrence for r in rows} == {"weekly:mon"}
    assert "tiap Senin" in reply

    reply = talk("hapus semua olahraga")
    assert "8 kejadian" in reply
    assert tasks(session_factory) == []
    reply = talk("undo")
    assert len(tasks(session_factory)) == 8
    assert reply.count("Olahraga dikembalikan") <= 10


# --- daftar --------------------------------------------------------------------------

def test_hari_ini_ngapain_aja_dengan_transaksi(talk, session_factory):
    talk("jam 3 sore meeting")
    talk("nanti malam nonton bareng")
    talk("besok jam 8 kuliah")
    talk("makan siang 25rb, kopi 18k")
    reply = talk("hari ini ngapain aja?")
    assert reply.startswith("📋 Hari ini (Kam, 17 Des): 2 tugas")
    assert "⬜ 15.00 Meeting" in reply and "⬜ 19.00 Nonton bareng" in reply
    assert "Kuliah" not in reply
    assert "💸 Pengeluaran hari ini: Rp43.000 (2 catatan)" in reply
    assert reply.index("Meeting") < reply.index("Nonton")


def test_hari_ini_kosong(talk):
    assert "belum ada tugas" in talk("hari ini ada apa aja?")


def test_minggu_ini_ada_apa(talk, session_factory):
    talk("jam 3 sore meeting")  # Kam 17
    talk("besok jam 10 presentasi")  # Jum 18
    talk("hari minggu jam 7 lari pagi")  # Min 20
    talk("Senin depan rapat")  # Sen 21: minggu depan
    talk("bakso 15rb")
    reply = talk("minggu ini ada apa?")
    assert "Minggu ini (14 Des – 20 Des): 3 tugas" in reply
    assert "Kamis, 17 Des (hari ini)" in reply and "Jumat, 18 Des" in reply and "Minggu, 20 Des" in reply
    assert "Rapat" not in reply
    assert "💸 Pengeluaran minggu ini: Rp15.000" in reply
    assert "Rapat" in talk("minggu depan ada jadwal apa?")


def test_besok_dan_belum_selesai(talk):
    talk("besok jam 10 meeting sama klien")
    talk("ingetin beli galon")
    assert "Meeting sama klien" in talk("besok ada apa?")
    reply = talk("tugas yang belum selesai apa aja?")
    assert "Belum selesai: 2 tugas" in reply and "Beli galon" in reply


# --- selesai, ubah jadwal, hapus -----------------------------------------------------

def test_selesai_lalu_undo(talk, session_factory):
    talk("jam 3 sore meeting sama klien")
    reply = talk("yang meeting udah selesai")
    assert "✅ Selesai: Meeting sama klien (Kam, 17 Des 15.00)" in reply
    assert tasks(session_factory)[0].status == "done"
    assert "✅ 15.00 Meeting sama klien" in talk("hari ini ngapain aja?")
    talk("undo")
    t = tasks(session_factory)[0]
    assert t.status == "open" and t.completed_at is None


def test_ubah_jadwal_lalu_undo(talk, session_factory):
    talk("jam 3 sore meeting sama klien")
    reply = talk("pindahin meeting ke Jumat jam 2")
    assert "Kam, 17 Des 15.00 → Jum, 18 Des 14.00" in reply
    assert summary(session_factory) == [("Meeting sama klien", date(2026, 12, 18), time(14, 0), "open")]
    talk("undo")
    assert summary(session_factory) == [("Meeting sama klien", date(2026, 12, 17), time(15, 0), "open")]


def test_ubah_jam_saja_dan_harusnya(talk, session_factory):
    talk("besok jam 10 meeting")
    talk("yang meeting harusnya jam 3")
    assert summary(session_factory) == [("Meeting", date(2026, 12, 18), time(15, 0), "open")]
    talk("meeting diundur ke lusa")
    assert summary(session_factory) == [("Meeting", date(2026, 12, 19), time(15, 0), "open")]


def test_hapus_tugas_lalu_undo(talk, session_factory):
    talk("besok jam 10 meeting")
    assert "🗑️ Dihapus: Meeting" in talk("hapus tugas meeting")
    assert tasks(session_factory) == []
    talk("undo")
    assert summary(session_factory) == [("Meeting", date(2026, 12, 18), time(10, 0), "open")]


def test_hapus_yang_x_tanpa_transaksi_ke_tugas(talk, session_factory):
    talk("besok jam 10 meeting")
    talk("bakso 15rb")
    assert "Dihapus: Meeting" in talk("hapus yang meeting")
    assert "Dihapus: Bakso" in talk("hapus yang bakso")  # transaksi tetap diutamakan
    assert tasks(session_factory) == []


def test_tugas_tidak_ditemukan(talk):
    assert "nggak nemu tugas" in talk("yang rapat udah selesai")


def test_dua_tugas_cocok_ditanya_satu_kali(talk, session_factory):
    talk("besok jam 10 meeting tim")
    talk("lusa jam 1 siang meeting klien")
    reply = talk("meeting udah selesai")
    assert "Ada 2 tugas yang cocok" in reply and "Balas nomornya" in reply
    reply = talk("2")
    assert "Selesai: Meeting klien" in reply
    assert [t.status for t in tasks(session_factory)] == ["open", "done"]


# --- T-07: tugas kemarin ditawarkan pindah --------------------------------------------

def test_tugas_kemarin_ditawarkan_pindah(talk, session_factory):
    at(talk, 2026, 12, 16)
    talk("jam 3 sore kirim laporan")
    talk("jam 4 sore beli buku")
    talk("buku udah selesai")
    at(talk, 2026, 12, 17)
    reply = talk("hari ini ngapain aja?")
    assert "Belum selesai dari kemarin" in reply
    assert "Kirim laporan (Rab, 16 Des 15.00)" in reply and "Beli buku" not in reply
    assert "Pindahin ke hari ini? (ya/nggak)" in reply
    reply = talk("ya")
    assert "Dipindah ke hari ini" in reply
    t = tasks(session_factory)[0]
    assert (t.due_date, due_time(t)) == (date(2026, 12, 17), time(15, 0))
    talk("undo")
    assert tasks(session_factory)[0].due_date == date(2026, 12, 16)


def test_tawaran_pindah_ditolak(talk, session_factory):
    at(talk, 2026, 12, 16)
    talk("jam 3 sore kirim laporan")
    at(talk, 2026, 12, 17)
    talk("hari ini ngapain aja?")
    assert "dibiarkan" in talk("nggak")
    assert tasks(session_factory)[0].due_date == date(2026, 12, 16)


def test_tawaran_hanya_saat_ditanya(talk):
    at(talk, 2026, 12, 16)
    talk("jam 3 sore kirim laporan")
    at(talk, 2026, 12, 17)
    reply = talk("besok jam 10 meeting")
    assert "Belum selesai" not in reply
    assert talk("ya") == "Nggak ada yang lagi nunggu jawaban kok. Mau catat apa?"


# --- LLM -----------------------------------------------------------------------------

def test_llm_add_task_dipakai(talk_llm, fake_llm, session_factory):
    fake_llm.push_calls(("add_task", {"items": [
        {"title": "Meeting dengan klien", "date_text": "besok", "time_text": "jam 10"},
        {"title": "Bayar listrik", "time_text": "jam 3 sore", "priority": "tinggi"},
    ]}))
    talk_llm("besok jam 10 meeting sama klien, jam 3 sore bayar listrik")
    rows = tasks(session_factory)
    assert summary(session_factory) == [
        ("Meeting dengan klien", date(2026, 12, 18), time(10, 0), "open"),
        ("Bayar listrik", date(2026, 12, 18), time(15, 0), "open"),
    ]
    assert rows[1].priority == 1


def test_llm_tanggal_karangan_pakai_kode(talk_llm, fake_llm, session_factory):
    fake_llm.push_calls(("add_task", {"items": [{"title": "Meeting", "date_text": "tgl 25", "time_text": "jam 10"}]}))
    talk_llm("besok jam 10 meeting")
    assert summary(session_factory) == [("Meeting", date(2026, 12, 18), time(10, 0), "open")]


def test_llm_salah_pilih_transaksi_untuk_kegiatan(talk_llm, fake_llm, session_factory):
    fake_llm.push_calls(("add_transactions", {"items": [
        {"description": "Bayar listrik", "amount_text": "", "type": "expense"}]}))
    talk_llm("besok sore bayar listrik")
    assert summary(session_factory) == [("Bayar listrik", date(2026, 12, 18), time(15, 0), "open")]


def test_llm_list_dan_update(talk_llm, fake_llm, session_factory):
    fake_llm.push_calls(("add_task", {"items": [{"title": "Meeting", "time_text": "jam 3 sore"}]}))
    talk_llm("jam 3 sore meeting")
    fake_llm.push_calls(("list_tasks", {"range": "today", "status": ""}))
    assert "15.00 Meeting" in talk_llm("hari ini ngapain aja?")
    fake_llm.push_calls(("update_task", {"target": "meeting", "action": "reschedule",
                                         "date_text": "Jumat", "time_text": "jam 2"}))
    talk_llm("pindahin meeting ke Jumat jam 2")
    assert summary(session_factory) == [("Meeting", date(2026, 12, 18), time(14, 0), "open")]
    fake_llm.push_calls(("update_task", {"target": "meeting", "action": "done"}))
    talk_llm("meeting udah selesai")
    assert tasks(session_factory)[0].status == "done"


def test_llm_list_tanggal_karangan(talk_llm, fake_llm):
    talk_llm.llm = None
    talk_llm("besok jam 10 meeting")
    talk_llm.llm = fake_llm
    fake_llm.push_calls(("list_tasks", {"range": "date", "date_text": "tgl 30"}))
    assert "Meeting" in talk_llm("besok ada apa?")  # tanggal tidak ada di pesan -> pola kode


def test_llm_pengulangan_di_date_text(talk_llm, fake_llm, session_factory):
    # Groq nyata (3 Des 2026) menaruh "tiap Senin" di date_text, bukan recurrence_text.
    fake_llm.push_calls(("add_task", {"items": [{"date_text": "tiap Senin", "time_text": "jam 6", "title": "Olahraga"}]}))
    talk_llm("tiap Senin jam 6 olahraga")
    rows = tasks(session_factory)
    assert len(rows) == 8 and rows[0].recurrence == "weekly:mon"
    assert (rows[0].due_date, due_time(rows[0])) == (date(2026, 12, 21), time(6, 0))


def test_llm_jam_tanpa_kata_jam(talk_llm, fake_llm, session_factory):
    talk_llm.llm = None
    talk_llm("jam 3 sore meeting")
    talk_llm.llm = fake_llm
    # Groq nyata menulis time_text "2" untuk "jam 2".
    fake_llm.push_calls(("update_task", {"action": "reschedule", "date_text": "Jumat", "target": "meeting",
                                         "time_text": "2"}))
    talk_llm("pindahin meeting ke Jumat jam 2")
    assert summary(session_factory) == [("Meeting", date(2026, 12, 18), time(14, 0), "open")]
    fake_llm.push_calls(("add_task", {"items": [{"title": "Rapat", "date_text": "besok", "time_text": "10"}]}))
    talk_llm("besok jam 10 rapat")
    assert ("Rapat", date(2026, 12, 18), time(10, 0), "open") in summary(session_factory)


def test_selesai_sisa_hari_ini_hanya_untuk_tugas_hari_ini(talk):
    talk("jam 3 sore meeting")
    talk("jam 5 sore belanja")
    talk("besok jam 10 rapat")
    reply = talk("rapat udah selesai")  # tugas besok: jangan sebut "hari ini"
    assert "Selesai: Rapat" in reply and "hari ini" not in reply
    assert "Sisa hari ini: 1 tugas." in talk("meeting udah selesai")
    assert "Tugas hari ini beres semua" in talk("belanja udah selesai")


def test_hapus_tugas_yang_sudah_selesai(talk, session_factory):
    talk("besok jam 9 tes bot")
    talk("tes bot udah selesai")
    assert "Dihapus: Tes bot" in talk("hapus tugas tes bot")
    assert tasks(session_factory) == []
    talk("undo")
    assert [t.status for t in tasks(session_factory)] == ["done"]
    assert "Dihapus: Tes bot" in talk("hapus yang tes bot")  # jalur hapus transaksi -> tugas


def test_hapus_utamakan_tugas_yang_belum_selesai(talk, session_factory):
    talk("jam 3 sore meeting")
    talk("meeting udah selesai")
    talk("besok jam 10 meeting")
    talk("hapus tugas meeting")
    assert [(t.due_date, t.status) for t in tasks(session_factory)] == [(date(2026, 12, 17), "done")]
