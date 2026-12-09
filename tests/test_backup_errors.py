"""Cadangan CSV mingguan dan baris laporan error di ringkasan pagi.

Kalender: Min 20 Des 2026.
"""

from datetime import date, time

import pytest
from sqlalchemy import select

from app.core.jobs import Outbox, error_note, run_due_jobs
from app.models import ErrorLog, MessageLog
from tests.test_sprint4 import FakeAdapter, add_task, start_cycle, statuses, tick, w


@pytest.fixture
def box() -> FakeAdapter:
    return FakeAdapter()


def add_errors(factory, where: str, n: int, at) -> None:
    with factory() as s:
        s.add_all([ErrorLog(where_=where, message="rahasia internal", created_at=at) for _ in range(n)])
        s.commit()


# --- cadangan mingguan ---------------------------------------------------------------


def test_cadangan_minggu_malam_sekali(session_factory, talk, box):
    start_cycle(talk, w(17, 10))
    talk("makan siang 25rb")
    add_task(session_factory, "Seminar", date(2026, 12, 22), time(9, 0))
    tick(session_factory, w(20, 5, 0), box)
    assert box.docs == []
    msgs = tick(session_factory, w(20, 19, 13), box)
    assert len(msgs) == 1 and msgs[0].startswith("🗓️ Rekap")
    names = [d[0] for d in box.docs]
    assert names == ["transaksi_semua_20261220.csv", "tugas_20261220.csv"]
    assert all(d[2].startswith("💾 Cadangan mingguan.") for d in box.docs)
    assert b"Seminar" in box.docs[1][1]
    tick(session_factory, w(20, 19, 28), box)
    assert len(box.docs) == 2  # tidak dikirim ulang
    assert statuses(session_factory)["backup:finance:2026-12-20"] == "sent"
    with session_factory() as s:
        logged = s.scalars(select(MessageLog).where(MessageLog.intent == "proactive:backup")).all()
    assert sorted(m.body for m in logged) == [f"[berkas {n}]" for n in sorted(names)]


def test_cadangan_tidak_di_hari_lain(session_factory, box):
    add_task(session_factory, "Apa saja", date(2026, 12, 22))
    tick(session_factory, w(19, 19, 13), box)  # Sabtu
    assert box.docs == []


def test_cadangan_modul_kosong_dilewati(session_factory, box):
    add_task(session_factory, "Cuma tugas", date(2026, 12, 22))
    tick(session_factory, w(20, 19, 13), box)
    assert [d[0] for d in box.docs] == ["tugas_20261220.csv"]
    assert statuses(session_factory)["backup:finance:2026-12-20"] == "expired"


def test_cadangan_gagal_tidak_menahan_pesan_lain_dan_dicoba_lagi(session_factory, box):
    add_task(session_factory, "Seminar", date(2026, 12, 22))
    box.fail_docs = True
    with session_factory() as s:
        errors = run_due_jobs(s, w(20, 19, 13), Outbox(box, "111"))
    assert [name for name, _ in errors] == ["dispatch"]
    assert any(m.startswith("🗓️ Rekap") for m in box.sent)  # rekap tetap terkirim
    box.fail_docs = False
    tick(session_factory, w(20, 19, 28), box)
    assert [d[0] for d in box.docs] == ["tugas_20261220.csv"]


# --- laporan error di ringkasan pagi ----------------------------------------------------


def test_ringkasan_pagi_menyebut_error(session_factory, box):
    add_errors(session_factory, "tick:jobs_gmail", 2, w(17, 12))
    add_errors(session_factory, "agent", 1, w(17, 20))
    [msg] = tick(session_factory, w(18, 5, 13), box)
    assert "🛠️ Ada 3 error dalam 24 jam terakhir: ambil email lowongan 2×, balas pesan 1×." in msg
    assert "rahasia internal" not in msg


def test_ringkasan_pagi_tanpa_error(session_factory, box):
    add_errors(session_factory, "agent", 3, w(16, 12))  # lebih dari 24 jam lalu
    [msg] = tick(session_factory, w(18, 5, 13), box)
    assert "🛠️" not in msg


def test_error_llm_sesekali_tidak_dilaporkan(session_factory):
    add_errors(session_factory, "llm", 4, w(18, 1))
    with session_factory() as s:
        assert error_note(s, w(18, 5, 13)) is None
    add_errors(session_factory, "llm:letter", 1, w(18, 2))
    with session_factory() as s:
        assert "AI (Groq) 5×" in error_note(s, w(18, 5, 13))


def test_error_banyak_bagian_diringkas(session_factory):
    for where, n in [("web:keuangan", 1), ("web:export", 1), ("agent", 3), ("internal/tick", 1), ("lain", 1)]:
        add_errors(session_factory, where, n, w(18, 1))
    with session_factory() as s:
        note = error_note(s, w(18, 5, 13))
    assert "Ada 7 error" in note and "balas pesan 3×, dashboard 2×" in note and "dll." in note
