"""Unit test parser tanggal/jam bersama (app/when.py) dan parser to-do (app/tasks/parsing.py)."""

from datetime import date, datetime, time

import pytest

from app.finance.fmt import WIB
from app.tasks.parsing import (
    looks_like_task,
    match_task_update,
    parse_tasks,
    priority_from_text,
    strong_task_signal,
    task_query,
)
from app.when import all_when, find_recurrence, next_occurrence, parse_when

TODAY = date(2026, 12, 17)  # Kamis
NOW = datetime(2026, 12, 17, 10, 0, tzinfo=WIB)


# --- contoh wajib PRD F-03 / tugas Sprint 2 ------------------------------------------

@pytest.mark.parametrize(
    ("text", "d", "t"),
    [
        ("besok sore", date(2026, 12, 18), time(15, 0)),
        ("lusa jam 9", date(2026, 12, 19), time(9, 0)),
        ("Senin depan", date(2026, 12, 21), None),
        ("jam 3 sore", None, time(15, 0)),
        ("besok jam 10", date(2026, 12, 18), time(10, 0)),
    ],
)
def test_ungkapan_wajib(text, d, t):
    w = parse_when(text, TODAY)
    assert (w.date, w.time) == (d, t)


@pytest.mark.parametrize(
    ("text", "d", "t"),
    [
        ("hari ini", TODAY, None),
        ("nanti malam", TODAY, time(19, 0)),
        ("sore ini", TODAY, time(15, 0)),
        ("besok pagi", date(2026, 12, 18), time(8, 0)),
        ("jam 09.30", None, time(9, 30)),
        ("pukul 14:00", None, time(14, 0)),
        ("14.30 rapat", None, time(14, 30)),
        ("jam setengah 8", None, time(7, 30)),
        ("jam setengah 4 sore", None, time(15, 30)),
        ("jam 2", None, time(14, 0)),  # 1-5 tanpa keterangan = siang/sore
        ("jam 7", None, time(7, 0)),
        ("jam 7 malam", None, time(19, 0)),
        ("jam 1 siang", None, time(13, 0)),
        ("jam 11 siang", None, time(11, 0)),
        ("jam 5 subuh", None, time(5, 0)),
        ("jumat depan jam 1 siang", date(2026, 12, 25), time(13, 0)),
        ("jumat", date(2026, 12, 18), None),  # nama hari = kejadian berikutnya
        ("kamis", date(2026, 12, 24), None),  # hari yang sama = minggu depan
        ("hari minggu", date(2026, 12, 20), None),
        ("minggu depan", date(2026, 12, 21), None),  # Senin pekan depan
        ("minggu ini", None, None),  # pekan, bukan hari Minggu
        ("senin kemarin", date(2026, 12, 14), None),
        ("tgl 20", date(2026, 12, 20), None),
        ("tgl 5", date(2027, 1, 5), None),  # sudah lewat -> bulan depan (to-do)
        ("20 Des", date(2026, 12, 20), None),
        ("5 Januari", date(2027, 1, 5), None),
        ("20/12", date(2026, 12, 20), None),
        ("1/2/2027", date(2027, 2, 1), None),
        ("tgl 20 jam 10.30", date(2026, 12, 20), time(10, 30)),
        ("jam 12 malam", None, time(0, 0)),
        ("besok jam 12 malam", date(2026, 12, 19), time(0, 0)),
        ("tadi", None, None),  # bukan tanggal untuk to-do
        ("makan siang", None, None),  # "siang" tanpa tanggal/jam bukan jam
        ("18.500", None, None),  # nominal, bukan jam
        ("jam 25", None, None),
    ],
)
def test_ungkapan_variasi(text, d, t):
    w = parse_when(text, TODAY)
    assert (w.date, w.time) == (d, t)


def test_prefer_past():
    assert parse_when("tgl 5", TODAY, prefer_past=True).date == date(2026, 12, 5)
    assert parse_when("tgl 20", TODAY, prefer_past=True).date == date(2026, 11, 20)
    assert parse_when("senin", TODAY, prefer_past=True).date == date(2026, 12, 14)
    assert parse_when("tadi", TODAY, prefer_past=True).date == TODAY


def test_lewat_akhir_tahun():
    assert parse_when("besok", date(2026, 12, 31)).date == date(2027, 1, 1)
    assert parse_when("tgl 2", date(2026, 12, 31)).date == date(2027, 1, 2)
    assert parse_when("senin depan", date(2026, 12, 31)).date == date(2027, 1, 4)


def test_all_when_untuk_validasi():
    dates, times = all_when("besok jam 10 meeting, jam 3 sore bayar listrik", TODAY)
    assert dates == {date(2026, 12, 18)}
    assert times == {time(10, 0), time(15, 0)}


# --- pengulangan ---------------------------------------------------------------------

@pytest.mark.parametrize(
    ("text", "rule"),
    [
        ("tiap Senin olahraga", "weekly:mon"),
        ("setiap hari jam 7", "daily"),
        ("tiap minggu", "weekly:?"),
        ("tiap hari minggu", "weekly:sun"),
        ("tiap tanggal 1 bayar wifi", "monthly:1"),
        ("setiap bulan", "monthly:?"),
        ("besok rapat", None),
    ],
)
def test_pengulangan(text, rule):
    r = find_recurrence(text)
    assert (r.rule if r else None) == rule


def test_kejadian_berikutnya():
    assert next_occurrence("weekly:mon", date(2026, 12, 21)) == date(2026, 12, 28)
    assert next_occurrence("daily", date(2026, 12, 31)) == date(2027, 1, 1)
    assert next_occurrence("monthly:31", date(2027, 1, 31)) == date(2027, 2, 28)
    assert next_occurrence("monthly:1", date(2026, 12, 17)) == date(2027, 1, 1)


# --- pesan to-do ---------------------------------------------------------------------

def _t(draft):
    return draft.title, draft.due_date, draft.due_time


def test_contoh_prd_dua_tugas():
    drafts = parse_tasks("besok jam 10 meeting sama klien, jam 3 sore bayar listrik", NOW)
    assert [_t(d) for d in drafts] == [
        ("Meeting sama klien", date(2026, 12, 18), time(10, 0)),
        ("Bayar listrik", date(2026, 12, 18), time(15, 0)),  # mewarisi "besok"
    ]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("lusa jam 9 ke dokter gigi", ("Ke dokter gigi", date(2026, 12, 19), time(9, 0))),
        ("Senin depan presentasi skripsi", ("Presentasi skripsi", date(2026, 12, 21), None)),
        ("tolong ingetin aku besok sore ambil laundry ya", ("Ambil laundry", date(2026, 12, 18), time(15, 0))),
        ("ingetin beli galon", ("Beli galon", None, None)),
        ("jam 9 lari", ("Lari", date(2026, 12, 18), time(9, 0))),  # 09.00 sudah lewat -> besok
        ("jam 3 sore meeting", ("Meeting", TODAY, time(15, 0))),
        ("ingetin bayar kos 1,55jt tgl 20", ("Bayar kos 1,55jt", date(2026, 12, 20), None)),
        ("tambah tugas: beresin kamar", ("Beresin kamar", None, None)),
    ],
)
def test_parse_tugas(text, expected):
    drafts = parse_tasks(text, NOW)
    assert len(drafts) == 1
    assert _t(drafts[0]) == expected


def test_prioritas_catatan_pengulangan():
    d = parse_tasks("jam 7 malam nonton bareng (penting)", NOW)[0]
    assert (d.title, d.priority) == ("Nonton bareng", 1)
    d = parse_tasks("kerjain laporan besok catatan: bab 3 dulu", NOW)[0]
    assert (d.title, d.notes) == ("Kerjain laporan", "bab 3 dulu")
    d = parse_tasks("rapikan email kalau sempat", NOW)[0]
    assert (d.title, d.priority) == ("Rapikan email", 3)
    d = parse_tasks("tiap Senin jam 6 olahraga", NOW)[0]
    assert _t(d) == ("Olahraga", date(2026, 12, 21), time(6, 0)) and d.recurrence == "weekly:mon"
    d = parse_tasks("tiap hari jam 9 minum vitamin", NOW)[0]  # 09.00 hari ini sudah lewat
    assert d.due_date == date(2026, 12, 18) and d.recurrence == "daily"
    d = parse_tasks("tiap minggu beresin kamar", NOW)[0]
    assert d.recurrence == "weekly:thu" and d.due_date == TODAY


def test_prioritas_dari_llm():
    assert priority_from_text("tinggi") == 1
    assert priority_from_text("rendah") == 3
    assert priority_from_text("") is None
    assert priority_from_text("aneh") is None


@pytest.mark.parametrize(
    ("text", "is_task"),
    [
        ("besok jam 10 meeting", True),
        ("lusa ke dokter", True),
        ("ingetin beli galon", True),
        ("tiap senin olahraga", True),
        ("hari ini rapat", True),
        ("makan siang", False),  # tanpa nominal -> keuangan tanya nominal
        ("kemarin makan siang", False),
        ("hari ini makan siang", False),
        ("halo", False),
        ("besok ada apa?", False),
    ],
)
def test_looks_like_task(text, is_task):
    assert looks_like_task(text, TODAY) is is_task


@pytest.mark.parametrize(
    ("text", "strong"),
    [
        ("ingetin bayar kos 1,55jt tgl 20", True),
        ("besok jam 10 bayar wifi 300rb", True),
        ("token listrik 150rb tgl 5", False),  # pencatatan tanggal lalu
        ("tadi jam 12 makan 25rb", False),
        ("makan siang 25rb", False),
    ],
)
def test_sinyal_tugas_bernominal(text, strong):
    assert strong_task_signal(text, TODAY) is strong


@pytest.mark.parametrize(
    ("text", "rng"),
    [
        ("hari ini ngapain aja?", ("today", None)),
        ("hari ini ada apa aja?", ("today", None)),
        ("minggu ini ada apa?", ("this_week", None)),
        ("minggu depan ada jadwal apa?", ("next_week", None)),
        ("besok ada apa?", ("tomorrow", None)),
        ("kemarin ngapain aja?", ("date", date(2026, 12, 16))),
        ("jadwal tgl 20 apa aja?", ("date", date(2026, 12, 20))),
        ("tugas yang belum selesai apa aja?", ("open", None)),
        ("ingetin besok rapat", None),
        ("halo", None),
    ],
)
def test_query_tugas(text, rng):
    assert task_query(text, TODAY) == rng


@pytest.mark.parametrize(
    ("text", "action", "target", "when_text"),
    [
        ("yang meeting udah selesai", "done", "meeting", None),
        ("laporan sudah beres", "done", "laporan", None),
        ("selesai: bayar listrik", "done", "bayar listrik", None),
        ("meeting beres", "done", "meeting", None),
        ("pindahin meeting ke Jumat jam 2", "reschedule", "meeting", "Jumat jam 2"),
        ("meeting diundur ke besok", "reschedule", "meeting", "besok"),
        ("hapus tugas meeting", "delete", "meeting", None),
        ("meeting nggak jadi", "delete", "meeting", None),
    ],
)
def test_pola_ubah_tugas(text, action, target, when_text):
    m = match_task_update(text, TODAY)
    assert (m.action, m.target, m.when_text) == (action, target, when_text)


@pytest.mark.parametrize("text", ["hapus yang bakso", "yang kopi tadi salah, harusnya 15rb", "tugas yang belum selesai?"])
def test_bukan_pola_ubah_tugas(text):
    assert match_task_update(text, TODAY) is None
