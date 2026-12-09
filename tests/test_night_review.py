"""Tinjauan malam 22.00 + daftar tugas lewat di ringkasan pagi (notifikasi supaya tidak lupa).

Kalender: Jum 18 Des 2026. Tick Vercel Hobby datang di :13/:28/:43/:58 WIB; tick terakhir hari itu ~21.58.
"""

from datetime import date, time, timedelta

import pytest
from sqlalchemy import select

from app.models import OutboundQueue, Task
from tests.test_sprint4 import FakeAdapter, add_task, statuses, tick, w

DAY = date(2026, 12, 18)


@pytest.fixture
def box() -> FakeAdapter:
    return FakeAdapter()


def review(msgs: list[str]) -> list[str]:
    """Pesan tinjauan malam saja (tick malam juga bisa mengirim pengingat catat pengeluaran 21.00)."""
    return [m for m in msgs if "Tinjauan malam" in m]


def night_status(factory) -> str | None:
    with factory() as s:
        return s.scalar(select(OutboundQueue.status).where(OutboundQueue.kind == "night"))


def test_tinjauan_malam_terkirim_di_tick_21_58(session_factory, box):
    add_task(session_factory, "Ujian data analyst", DAY, time(20, 0))
    add_task(session_factory, "Laundry", DAY)
    add_task(session_factory, "Tugas lama", date(2026, 12, 16))
    [msg] = review(tick(session_factory, w(18, 21, 58), box))
    assert "📋 2 tugas hari ini belum selesai:" in msg
    assert "20.00 Ujian data analyst" in msg and "Laundry" in msg
    assert "1 tugas yang lewat belum selesai:" in msg and "Tugas lama" in msg
    assert "<judul> selesai" in msg
    assert night_status(session_factory) == "sent"
    # tick ganda: tidak dikirim ulang
    assert review(tick(session_factory, w(18, 21, 58), box)) == []


def test_tinjauan_malam_belum_di_tick_21_43(session_factory, box):
    add_task(session_factory, "Laundry", DAY)
    assert review(tick(session_factory, w(18, 21, 43), box)) == []
    assert night_status(session_factory) is None


def test_tugas_yang_sudah_selesai_tidak_ikut(session_factory, box):
    add_task(session_factory, "Cuci piring", DAY, status="done")
    add_task(session_factory, "Masih ada", DAY)
    [msg] = review(tick(session_factory, w(18, 21, 58), box))
    assert "Masih ada" in msg and "Cuci piring" not in msg
    assert "📋 1 tugas hari ini belum selesai:" in msg


def test_semua_beres_tidak_mengirim_apa_apa(session_factory, box):
    add_task(session_factory, "Cuci piring", DAY, status="done")
    assert review(tick(session_factory, w(18, 21, 58), box)) == []
    assert night_status(session_factory) == "expired"


def test_tick_telat_masih_menembus_jam_tenang_tapi_ada_batasnya(session_factory, box):
    add_task(session_factory, "Laundry", DAY)
    [msg] = review(tick(session_factory, w(18, 22, 13), box))  # mis. dipicu dari luar cron
    assert "Laundry" in msg

    other = FakeAdapter()
    add_task(session_factory, "Lusa", date(2026, 12, 19))
    assert review(tick(session_factory, w(19, 23, 40), other)) == []  # lewat 23.30 = tidak dikirim


def test_tugas_terlalu_lama_dan_lusa_tidak_ikut(session_factory, box):
    add_task(session_factory, "Terlalu lama", date(2026, 12, 1))
    add_task(session_factory, "Lusa", date(2026, 12, 20))
    assert review(tick(session_factory, w(18, 21, 58), box)) == []  # tidak ada yang relevan


def test_pratinjau_tugas_besok(session_factory, box):
    add_task(session_factory, "Meeting tim", date(2026, 12, 19), time(9, 0))
    add_task(session_factory, "Cuci baju", date(2026, 12, 19))
    add_task(session_factory, "Selesai duluan", date(2026, 12, 19), status="done")
    [msg] = review(tick(session_factory, w(18, 21, 58), box))
    assert "✅ Semua tugas hari ini sudah selesai." in msg  # hari ini kosong, tapi besok ada
    assert "📅 Besok (Sab, 19 Des): 2 tugas" in msg
    assert "09.00 Meeting tim" in msg and "Cuci baju" in msg and "Selesai duluan" not in msg
    assert "<judul> selesai" not in msg  # petunjuk selesai hanya bila ada yang belum beres


def test_pratinjau_besok_ikut_di_bawah_tugas_hari_ini(session_factory, box):
    add_task(session_factory, "Laundry", DAY)
    add_task(session_factory, "Meeting tim", date(2026, 12, 19), time(9, 0))
    [msg] = review(tick(session_factory, w(18, 21, 58), box))
    assert msg.index("Laundry") < msg.index("📅 Besok") < msg.index("Meeting tim")


# --- pengingat kedua ~10 menit sebelum jam tugas ---------------------------------------------

def reminders(msgs: list[str]) -> list[str]:
    return [m for m in msgs if m.startswith(("⏰", "🔔"))]


def test_pengingat_kedua_menyusul_pengingat_60_menit(session_factory, box):
    tick(session_factory, w(18, 5, 0), box)  # ringkasan pagi dulu (pengingat yang jatuh tempo bersamaan ikut digabung)
    tid = add_task(session_factory, "Ujian", DAY, time(20, 0))
    assert reminders(tick(session_factory, w(18, 18, 58), box)) == ["⏰ 1 jam 2 menit lagi: 20.00 Ujian"]
    assert reminders(tick(session_factory, w(18, 19, 28), box)) == []
    assert reminders(tick(session_factory, w(18, 19, 43), box)) == ["🔔 Tinggal 17 menit: 20.00 Ujian"]
    assert reminders(tick(session_factory, w(18, 19, 58), box)) == []  # sekali saja
    st = statuses(session_factory)
    assert st[f"reminder:{tid}:20261218T1300"] == "sent" and st[f"reminder2:{tid}:20261218T1300"] == "sent"


def test_pengingat_kedua_dibuang_bila_tugas_selesai_atau_dipindah(session_factory, box):
    tick(session_factory, w(18, 5, 0), box)
    tid = add_task(session_factory, "Ujian", DAY, time(20, 0))
    tick(session_factory, w(18, 18, 58), box)
    with session_factory() as s:
        s.get(Task, tid).status = "done"
        s.commit()
    assert reminders(tick(session_factory, w(18, 19, 43), box)) == []

    other = add_task(session_factory, "Les", DAY, time(20, 30))
    tick(session_factory, w(18, 19, 28), box)
    with session_factory() as s:
        t = s.get(Task, other)
        t.due_at = t.due_at + timedelta(hours=2)  # dipindah ke 22.30
        s.commit()
    assert reminders(tick(session_factory, w(18, 20, 13), box)) == []  # pengingat lama basi, bukan terkirim


def test_tugas_baru_dekat_waktunya_tidak_dapat_dua_pengingat_sekaligus(session_factory, box):
    tick(session_factory, w(18, 5, 0), box)
    add_task(session_factory, "Mendadak", DAY, time(20, 0), created_at=w(18, 19, 47))  # waktu catat = waktu tes
    # dicatat 12 menit sebelum jam tugas, tick pertama: cukup satu pengingat
    msgs = reminders(tick(session_factory, w(18, 19, 48), box))
    assert len(msgs) == 1


def test_pengingat_kedua_dilewati_bila_pengingat_pertama_sudah_dekat(session_factory, box):
    tick(session_factory, w(18, 5, 0), box)
    add_task(session_factory, "Cepat", DAY, time(20, 0), remind_before_min=20)
    msgs = reminders(tick(session_factory, w(18, 19, 43), box))
    assert len(msgs) == 1 and msgs[0].startswith("⏰")
    assert reminders(tick(session_factory, w(18, 19, 58), box)) == []


def test_ringkasan_pagi_menyebut_judul_tugas_lewat(session_factory, box):
    add_task(session_factory, "Bayar UKT", date(2026, 12, 15))
    [msg] = tick(session_factory, w(18, 5, 1), box)
    assert "1 tugas yang lewat belum selesai:" in msg
    assert "Bayar UKT" in msg and "15 Des" in msg
    assert "⚠️ lewat" not in msg


def test_ringkasan_pagi_membatasi_daftar_tugas_lewat(session_factory, box):
    for n in range(7):
        add_task(session_factory, f"Lama {n}", date(2026, 12, 17))
    [msg] = tick(session_factory, w(18, 5, 1), box)
    assert "7 tugas yang lewat belum selesai:" in msg
    assert "…dan 2 lagi" in msg



