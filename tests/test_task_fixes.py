"""Perbaikan dari kejadian nyata 9 Des 2026: tugas berjudul angka tak bisa dihapus, jawaban "2 dan 3"
tidak dipahami, "tambahkan link ke tugas X" membuat tugas kembar.

Jam tes: Kamis 17 Des 2026 10.00 WIB (conftest.DEFAULT_NOW).
"""

from datetime import UTC, date, datetime, time

import pytest
from sqlalchemy import select

from app.finance.fmt import WIB
from app.models import Task
from app.tasks.parsing import match_task_note
from app.tasks.service import parse_picks
from tests.test_tasks_flow import summary, tasks

LINK = "https://www.starttest.com/ExamLink?id=ab12&x=1"


def add(session_factory, title: str, day: date | None = None, clock: time | None = None, **kw) -> int:
    due_at = datetime.combine(day, clock, tzinfo=WIB).astimezone(UTC) if day and clock else None
    with session_factory() as s:
        t = Task(title=title, due_date=day, due_at=due_at, status="open", **kw)
        s.add(t)
        s.commit()
        return t.id


def statuses(session_factory) -> dict[str, str]:
    return {t.title: t.status for t in tasks(session_factory, include_cancelled=True)}


# --- judul yang hanya angka ----------------------------------------------------------


def test_tugas_berjudul_angka_bisa_diselesaikan_dengan_penanda_tanpa_tanggal(talk, session_factory):
    add(session_factory, "Ujian data analyst", date(2026, 12, 17), time(20, 0))
    add(session_factory, "2")
    assert "Selesai: 2 (tanpa tanggal)" in talk("2 (tanpa tanggal) selesai")
    assert statuses(session_factory) == {"Ujian data analyst": "open", "2": "done"}


def test_penanda_seperti_di_daftar_bot(talk, session_factory):
    add(session_factory, "2")
    assert "Selesai: 2" in talk("tanpa tanggal · 2 selesai")


def test_judul_persis_menang_atas_yang_mengandung(talk, session_factory):
    add(session_factory, "Meeting 2", date(2026, 12, 18))
    add(session_factory, "2")
    assert "Selesai: 2 (tanpa tanggal)" in talk("2 selesai")
    assert statuses(session_factory) == {"Meeting 2": "open", "2": "done"}


def test_hapus_judul_angka_lewat_llm(talk_llm, fake_llm, session_factory):
    add(session_factory, "2")
    fake_llm.push_calls(("update_task", {"target": "2", "action": "delete"}))
    assert "Dihapus: 2" in talk_llm("hapus 2")
    assert statuses(session_factory) == {"2": "cancelled"}


def test_penanda_tanpa_tanggal_tidak_menyentuh_tugas_bertanggal(talk, session_factory):
    add(session_factory, "Laporan", date(2026, 12, 18))
    assert "nggak nemu" in talk("tanpa tanggal laporan selesai")
    assert statuses(session_factory) == {"Laporan": "open"}


# --- jawaban pilihan ganda ----------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "count", "expected"),
    [("2", 3, [2]), ("2 dan 3", 3, [2, 3]), ("1,3", 3, [1, 3]), ("1 3", 3, [1, 3]), ("nomor 2 sama 1", 3, [2, 1]),
     ("semua", 3, [1, 2, 3]), ("keduanya", 2, [1, 2]), ("2 2", 3, [2]),
     ("4", 3, []), ("0", 3, []), ("1 dan 9", 3, []), ("kopi", 3, []), ("", 3, [])],
)
def test_parse_picks(text, count, expected):
    assert parse_picks(text, count) == expected


def make_three(session_factory) -> None:
    # Tak ada yang jatuh hari ini (17 Des): kalau tepat satu jatuh hari ini, bot langsung memilihnya.
    add(session_factory, "Registrasi sertifikat", date(2026, 12, 18), time(21, 0))
    add(session_factory, "Registrasi sertifikat")
    add(session_factory, "Registrasi sertifikat", date(2026, 12, 20))


def test_jawab_dua_nomor_sekaligus_dan_undo(talk, session_factory):
    make_three(session_factory)
    assert "Ada 3 tugas yang cocok" in talk("registrasi sertifikat sudah selesai")
    reply = talk("2 dan 3")
    assert reply.count("✅ Selesai") == 2 and reply.count("undo") == 1
    assert sorted(t.status for t in tasks(session_factory)) == ["done", "done", "open"]
    talk("undo")
    assert sorted(t.status for t in tasks(session_factory)) == ["open", "open", "open"]


def test_jawab_semua_menghapus_semua(talk, session_factory):
    make_three(session_factory)
    talk("hapus tugas registrasi sertifikat")
    assert talk("semua").count("🗑️ Dihapus") == 3
    assert tasks(session_factory) == []


def test_nomor_di_luar_daftar_membatalkan_pertanyaan(talk, session_factory):
    make_three(session_factory)
    talk("registrasi sertifikat sudah selesai")
    assert "kuanggap batal" in talk("1 dan 7")
    assert {t.status for t in tasks(session_factory)} == {"open"}


# --- tugas tanpa huruf ---------------------------------------------------------------------


def test_angka_saja_tidak_jadi_tugas(talk_llm, fake_llm, session_factory):
    fake_llm.push_calls(("add_task", {"items": [{"title": "2"}]}))
    reply = talk_llm("2")
    assert "belum jelas" in reply and tasks(session_factory, include_cancelled=True) == []


def test_tugas_bercampur_hanya_yang_ada_huruf(talk, session_factory):
    talk("besok jam 10 meeting klien")
    assert summary(session_factory) == [("Meeting klien", date(2026, 12, 18), time(10, 0), "open")]


# --- "tugas hari ini" tanpa LLM -------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("tugas hari ini", ("today", None)),
        ("Tugas besok", ("tomorrow", None)),
        ("tugasku besok", ("tomorrow", None)),
        ("jadwal minggu ini", ("this_week", None)),
        ("agenda minggu depan", ("next_week", None)),
        ("tugas yang belum selesai", ("open", None)),
        ("tugas lusa", ("date", date(2026, 12, 19))),
        ("tugas kemarin", ("date", date(2026, 12, 16))),
    ],
)
def test_permintaan_singkat_melihat_daftar(text, expected):
    from app.tasks.parsing import bare_task_query

    assert bare_task_query(text, date(2026, 12, 17)) == expected


@pytest.mark.parametrize(
    "text",
    ["tugas besok jam 10 meeting", "tugas meeting klien", "tugas besok meeting", "tugas: besok beli galon",
     "tugas", "besok tugas", "tugas hari ini apa aja yang harus dikerjakan sebelum jam lima sore", "tugas hari ini?"],
)
def test_bukan_permintaan_singkat(text):
    from app.tasks.parsing import bare_task_query

    assert bare_task_query(text, date(2026, 12, 17)) is None


def test_tugas_hari_ini_tanpa_llm_menampilkan_daftar(talk, session_factory):
    add(session_factory, "Meeting klien", date(2026, 12, 17), time(14, 0))
    reply = talk("tugas hari ini")
    assert "Hari ini (Kam, 17 Des): 1 tugas" in reply and "Meeting klien" in reply
    assert [t.title for t in tasks(session_factory)] == ["Meeting klien"]


# --- tambahkan link/catatan ke tugas yang ada ----------------------------------------------


def test_tambah_link_ke_tugas_yang_ada_tanpa_membuat_tugas_baru(talk, session_factory):
    add(session_factory, "Registrasi sertifikat SQL AI", date(2026, 12, 17), time(21, 0))
    reply = talk(f"untuk tugas registrasi sertifikat SQL AI tambahkan link berikut : {LINK}")
    assert "Catatan ditambahkan ke: Registrasi sertifikat SQL AI" in reply and LINK in reply and "undo" in reply
    [t] = tasks(session_factory)
    assert t.notes == LINK and t.due_date == date(2026, 12, 17)
    talk("undo")
    [t] = tasks(session_factory)
    assert t.notes is None


def test_tambah_link_dengan_penyebutan_hari_dan_jam(talk, session_factory):
    add(session_factory, "Registrasi sertifikat SQL AI", date(2026, 12, 17), time(21, 0))
    add(session_factory, "Registrasi sertifikat SQL AI")  # kembaran tanpa tanggal
    talk(f"untuk tugas registrasi sertifikat SQL AI hari ini di jam 21.00 tambahkan link berikut : {LINK}")
    by_date = {t.due_date: t.notes for t in tasks(session_factory)}
    assert by_date == {date(2026, 12, 17): LINK, None: None}


def test_catatan_ditambahkan_di_bawah_catatan_lama_dan_tidak_dobel(talk, session_factory):
    add(session_factory, "Meeting klien", date(2026, 12, 18), notes="bawa laptop")
    talk("tambahkan catatan siapkan slide ke tugas meeting klien")
    assert tasks(session_factory)[0].notes == "bawa laptop\nsiapkan slide"
    assert "sudah ada" in talk("tambahkan catatan siapkan slide ke tugas meeting klien")
    assert tasks(session_factory)[0].notes == "bawa laptop\nsiapkan slide"


def test_tambah_catatan_ke_tugas_kembar_menanyakan_lalu_menempel(talk, session_factory):
    make_three(session_factory)
    assert "Ada 3 tugas yang cocok. Yang mana mau ditambahi catatan?" in talk(
        f"untuk tugas registrasi sertifikat tambahkan link berikut: {LINK}")
    assert "Catatan ditambahkan" in talk("1")
    notes = sorted((t.due_date or date.max, t.notes) for t in tasks(session_factory))
    assert [n for _, n in notes].count(LINK) == 1


def test_catatan_ke_tugas_yang_tidak_ada(talk, session_factory):
    assert "nggak nemu tugas" in talk("untuk tugas tidak ada tambahkan catatan halo")
    assert tasks(session_factory, include_cancelled=True) == []


@pytest.mark.parametrize(
    ("text", "target", "notes"),
    [
        (f"untuk tugas registrasi sertifikat SQL AI tambahkan link berikut : {LINK}",
         "registrasi sertifikat SQL AI", LINK),
        ("buat tugas meeting klien, tambahin catatan: bawa laptop", "meeting klien", "bawa laptop"),
        ("tambahkan catatan bawa laptop ke tugas meeting klien", "meeting klien", "bawa laptop"),
        (f"simpan link {LINK} di tugas ujian", "ujian", LINK),
    ],
)
def test_match_task_note(text, target, notes):
    m = match_task_note(text)
    assert m is not None and (m.target, m.notes) == (target, notes)


@pytest.mark.parametrize(
    "text",
    ["tambahkan catatan: beli galon", "besok jam 10 meeting, tambahkan link zoom", "ingetin beli galon",
     "untuk tugas meeting", "catatan: bawa laptop", "tambahkan link"],
)
def test_bukan_perintah_catatan(text):
    assert match_task_note(text) is None
