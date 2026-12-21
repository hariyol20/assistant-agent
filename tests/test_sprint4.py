"""Sprint 4: tick berbasis jatuh tempo (outbound_queue), ringkasan pagi, pengingat, jam tenang,
pengingat 21.00, rekap mingguan, laporan siklus, cek kiriman, tagihan H-3, perpanjangan seri.

Kalender: Kam 17 Des 2026 = awal siklus (17 Des - 16 Jan); Kos jatuh tempo tgl 20; Min 20 Des.
"""

from datetime import UTC, date, datetime, time, timedelta, timezone

import pytest
from sqlalchemy import func, select

from app.core import jobs
from app.core.jobs import Outbox, run_due_jobs
from app.messaging.base import MessagingAdapter
from app.models import ErrorLog, MessageLog, OutboundQueue, Task, TickLog
from tests.conftest import CRON_SECRET

WIB = timezone(timedelta(hours=7))


def w(day: int, hh: int, mm: int = 0, month: int = 12, year: int = 2026) -> datetime:
    """Jam WIB -> datetime UTC."""
    return datetime(year, month, day, hh, mm, tzinfo=WIB).astimezone(UTC)


class FakeAdapter(MessagingAdapter):
    channel = "telegram"

    def __init__(self) -> None:
        self.sent: list[str] = []
        self.docs: list[tuple[str, bytes, str]] = []  # (nama berkas, isi, caption)
        self.fail = False
        self.fail_docs = False

    def verify_request(self, headers, raw_body):  # pragma: no cover
        return True

    def parse_incoming(self, payload):  # pragma: no cover
        return []

    def send_text(self, recipient_id, text):
        if self.fail:
            raise RuntimeError("telegram mati")
        self.sent.append(text)
        return [str(len(self.sent))]

    def send_document(self, recipient_id, filename, data, caption=""):
        if self.fail or self.fail_docs:
            raise RuntimeError("telegram mati")
        self.docs.append((filename, data, caption))
        return f"doc{len(self.docs)}"


@pytest.fixture
def box() -> FakeAdapter:
    return FakeAdapter()


def tick(factory, now: datetime, adapter: FakeAdapter | None) -> list[str]:
    """Satu tick; mengembalikan pesan yang terkirim di tick ini."""
    before = len(adapter.sent) if adapter else 0
    with factory() as s:
        errors = run_due_jobs(s, now, Outbox(adapter, "111") if adapter else None)
    assert errors == [], errors
    return adapter.sent[before:] if adapter else []


def add_task(factory, title: str, d: date | None, tm: time | None = None, **kw) -> int:
    no_remind = "remind_before_min" in kw and kw["remind_before_min"] is None
    kw.setdefault("created_at", datetime(2026, 12, 1, tzinfo=UTC))  # jam sistem asli terus maju; tes memakai waktu tiruan
    with factory() as s:
        t = Task(title=title, due_date=d, status=kw.pop("status", "open"),
                 due_at=datetime.combine(d, tm, tzinfo=WIB).astimezone(UTC) if d and tm else None, **kw)
        s.add(t)
        s.commit()
        if no_remind:  # None saat INSERT diganti server_default (60): set lewat UPDATE
            t.remind_before_min = None
            s.execute(Task.__table__.update().where(Task.id == t.id).values(remind_before_min=None))
            s.commit()
        return t.id


def start_cycle(talk, now: datetime) -> None:
    talk.now = now
    talk("kiriman masuk 5.729.000")
    talk("ya")


def statuses(factory) -> dict[str, str]:
    with factory() as s:
        return {k: v for k, v in s.execute(select(OutboundQueue.dedup_key, OutboundQueue.status))}


# --- fungsi waktu --------------------------------------------------------------------

def test_jendela_jam_tenang():
    assert jobs._in_window(time(23, 0), time(22, 0), time(5, 0))
    assert jobs._in_window(time(4, 59), time(22, 0), time(5, 0))
    assert not jobs._in_window(time(5, 0), time(22, 0), time(5, 0))
    assert not jobs._in_window(time(21, 59), time(22, 0), time(5, 0))
    assert jobs._in_window(time(10, 0), time(9, 0), time(17, 0))
    assert jobs._hhmm("rusak", time(5, 0)) == time(5, 0)


def test_durasi():
    assert jobs._dur(timedelta(minutes=55)) == "55 menit"
    assert jobs._dur(timedelta(minutes=60)) == "1 jam"
    assert jobs._dur(timedelta(minutes=90)) == "1 jam 30 menit"


# --- ringkasan pagi (T-06) -----------------------------------------------------------

def test_ringkasan_pagi_sekali_sehari(session_factory, talk, box):
    start_cycle(talk, w(17, 10))
    add_task(session_factory, "Meeting tim", date(2026, 12, 18), time(9, 0))
    add_task(session_factory, "Laundry", date(2026, 12, 18))
    add_task(session_factory, "Lusa", date(2026, 12, 20))
    assert tick(session_factory, w(18, 4, 43), box) == []  # lebih dari 15 menit sebelum jam ringkasan
    [msg] = tick(session_factory, w(18, 5, 7), box)
    assert "☀️ Pagi! Jumat, 18 Des" in msg
    assert "Hari ini 2 tugas" in msg and "09.00 Meeting tim" in msg and "Laundry" in msg
    assert "Lusa" not in msg
    assert "Jatah makan hari ini: Rp50.000" in msg
    assert "Tagihan 3 hari ke depan" in msg and "Kos Rp1.550.000" in msg and "2 hari lagi" in msg
    # tick berikutnya / tick ganda: tidak dikirim ulang
    assert tick(session_factory, w(18, 5, 7), box) == []
    assert tick(session_factory, w(18, 5, 22), box) == []
    with session_factory() as s:
        row = s.scalar(select(OutboundQueue).where(OutboundQueue.kind == "morning"))
        assert row.status == "sent" and row.body == msg
        assert s.scalar(select(func.count()).select_from(MessageLog).where(
            MessageLog.intent == "proactive:morning")) == 1


def test_ringkasan_pagi_tiba_sebelum_jam_05(session_factory, talk, box):
    """Tick Hobby datang di :13/:28/:43/:58: yang 04.58 harus sudah mengirim, bukan menunggu 05.13."""
    start_cycle(talk, w(17, 10))
    add_task(session_factory, "Subuh", date(2026, 12, 18), time(6, 0))
    for minute in (13, 28, 43):
        assert tick(session_factory, w(18, 4, minute), box) == []
    [msg] = tick(session_factory, w(18, 4, 58), box)
    assert msg.startswith("☀️ Pagi! Jumat, 18 Des") and "06.00 Subuh" in msg
    assert "Tagihan 3 hari ke depan" in msg
    assert tick(session_factory, w(18, 5, 13), box) != [msg]  # tidak dikirim dua kali
    with session_factory() as s:
        assert s.scalar(select(func.count()).select_from(OutboundQueue).where(OutboundQueue.kind == "morning")) == 1


def test_ringkasan_pagi_tetap_dikirim_bila_tick_pagi_terlewat(session_factory, box):
    [msg] = tick(session_factory, w(18, 13, 2), box)
    assert "Pagi!" in msg and "belum ada tugas" in msg
    assert "Belum ada siklus berjalan" in msg


def test_ringkasan_pagi_tugas_lewat_dan_kos_sudah_lunas(session_factory, talk, box):
    start_cycle(talk, w(17, 10))
    talk("bayar kos 1.550.000")
    add_task(session_factory, "Tugas lama", date(2026, 12, 16))
    [msg] = tick(session_factory, w(18, 5, 1), box)
    assert "1 tugas yang lewat belum selesai" in msg
    assert "Tagihan" not in msg  # sudah lunas


# --- pengingat tugas (T-05) ------------------------------------------------------------

def test_pengingat_tugas_sekali(session_factory, box):
    tick(session_factory, w(18, 5, 0), box)  # ringkasan pagi dulu
    tid = add_task(session_factory, "Meeting", date(2026, 12, 18), time(14, 0))
    assert tick(session_factory, w(18, 12, 40), box) == []  # masih > 15 menit sebelum waktu ingatkan
    [msg] = tick(session_factory, w(18, 13, 5), box)
    assert msg == "⏰ 55 menit lagi: 14.00 Meeting"
    assert tick(session_factory, w(18, 13, 20), box) == []
    # pengingat kedua (~10 menit sebelum jam tugas); detailnya di tests/test_night_review.py
    assert tick(session_factory, w(18, 13, 50), box) == ["🔔 Tinggal 10 menit: 14.00 Meeting"]
    assert tick(session_factory, w(18, 13, 58), box) == []
    assert statuses(session_factory)[f"reminder:{tid}:20261218T0700"] == "sent"
    assert statuses(session_factory)[f"reminder2:{tid}:20261218T0700"] == "sent"


def test_pengingat_dikirim_di_tick_sebelum_waktunya(session_factory, box):
    """Tick produksi datang di :13/:28/:43/:58. Waktu ingatkan 15.00 harus terkirim 14.58, bukan 15.13."""
    tick(session_factory, w(18, 5, 0), box)
    add_task(session_factory, "Kelas", date(2026, 12, 18), time(16, 0))
    assert tick(session_factory, w(18, 14, 43), box) == []
    [msg] = tick(session_factory, w(18, 14, 58), box)
    assert msg == "⏰ 1 jam 2 menit lagi: 16.00 Kelas"
    assert tick(session_factory, w(18, 15, 13), box) == []  # tidak dikirim ulang


def test_pengingat_ikut_jadwal_baru_dan_tidak_untuk_tugas_selesai(session_factory, box):
    tick(session_factory, w(18, 5, 0), box)
    tid = add_task(session_factory, "Dokter", date(2026, 12, 18), time(15, 0), remind_before_min=30)
    add_task(session_factory, "Sudah", date(2026, 12, 18), time(15, 0), status="done")
    add_task(session_factory, "Tanpa pengingat", date(2026, 12, 18), time(15, 0), remind_before_min=None)
    [msg] = tick(session_factory, w(18, 14, 31), box)
    assert msg == "⏰ 29 menit lagi: 15.00 Dokter"
    with session_factory() as s:  # dipindah ke jam 17: pengingat baru
        t = s.get(Task, tid)
        t.due_at = w(18, 17)
        s.commit()
    [msg] = tick(session_factory, w(18, 16, 31), box)
    assert "17.00 Dokter" in msg


def test_pengingat_dibuang_bila_tugas_selesai_sebelum_dikirim(session_factory, box):
    tick(session_factory, w(18, 5, 0), box)
    tid = add_task(session_factory, "Rapat", date(2026, 12, 18), time(23, 30))
    tick(session_factory, w(18, 22, 40), None)  # tick eksternal jam tenang: masuk antrean, ditahan
    with session_factory() as s:
        s.get(Task, tid).status = "done"
        s.commit()
    msg = tick(session_factory, w(19, 5, 3), box)[0]
    assert "Rapat" not in msg
    assert statuses(session_factory)[f"reminder:{tid}:20261218T1630"] == "expired"


def test_tugas_dicatat_setelah_jamnya_tidak_diingatkan(session_factory, box):
    tick(session_factory, w(18, 5, 0), box)
    with session_factory() as s:
        s.add(Task(title="Telat", due_date=date(2026, 12, 18), due_at=w(18, 9), status="open",
                   created_at=w(18, 10)))
        s.commit()
    assert tick(session_factory, w(18, 10, 5), box) == []


# --- jam tenang ------------------------------------------------------------------------

def test_jam_tenang_ditahan_lalu_digabung_ke_ringkasan_pagi(session_factory, box):
    tick(session_factory, w(18, 5, 0), box)
    add_task(session_factory, "Nonton", date(2026, 12, 18), time(23, 15))  # diingatkan 22.15
    add_task(session_factory, "Jemput", date(2026, 12, 19), time(6, 0))
    # tick terakhir cron: pengingat belum waktunya (tinjauan malam 22.00 ikut terkirim, diuji di test_night_review)
    late = [m for m in tick(session_factory, w(18, 21, 45), box) if "Tinjauan malam" not in m]
    assert len(late) == 1 and "catatan pengeluaran" in late[0]
    assert tick(session_factory, w(18, 22, 30), box) == []  # (tick eksternal) jam tenang: ditahan
    msgs = tick(session_factory, w(19, 5, 4), box)
    assert len(msgs) == 1  # satu pesan: ringkasan + yang tertahan
    msg = msgs[0]
    assert msg.startswith("☀️ Pagi! Sabtu, 19 Des")
    assert "🔔 Juga:" in msg
    assert "Jam 23.15 (Jum, 18 Des): Nonton. Udah beres?" in msg
    assert "56 menit lagi: 06.00 Jemput" in msg
    st = statuses(session_factory)
    assert sorted(v for k, v in st.items() if k.startswith("reminder:")) == ["merged", "merged"]


def test_tugas_penting_menembus_jam_tenang(session_factory, box):
    add_task(session_factory, "Pesawat", date(2026, 12, 19), time(0, 30), priority=1)
    [msg] = tick(session_factory, w(18, 23, 35), box)
    assert msg == "⏰ 55 menit lagi: 00.30 Pesawat ❗ (Sab, 19 Des)"


# --- 21.00 catat pengeluaran -------------------------------------------------------------

def test_pengingat_malam_hanya_bila_belum_ada_catatan(session_factory, talk, box):
    tick(session_factory, w(18, 5, 0), box)
    assert tick(session_factory, w(18, 20, 50), box) == []
    [msg] = tick(session_factory, w(18, 21, 3), box)
    assert "belum ada catatan pengeluaran" in msg
    assert tick(session_factory, w(18, 21, 18), box) == []
    tick(session_factory, w(19, 5, 0), box)
    talk.now = w(19, 12)
    talk("makan siang 25rb")
    assert tick(session_factory, w(19, 21, 3), box) == []


def test_pengingat_malam_kedaluwarsa_di_jam_tenang(session_factory, box):
    tick(session_factory, w(18, 21, 5), None)  # mode setup: masuk antrean, tidak terkirim
    assert tick(session_factory, w(18, 22, 10), box) == []
    assert tick(session_factory, w(19, 5, 2), box)[0].count("catatan pengeluaran") == 0
    assert statuses(session_factory)["evening:2026-12-18"] == "expired"


# --- rekap mingguan ------------------------------------------------------------------------

def test_rekap_mingguan_minggu_malam(session_factory, talk, box):
    start_cycle(talk, w(17, 10))
    talk("makan siang 25rb, parkir 2000")
    add_task(session_factory, "Seminar", date(2026, 12, 22), time(9, 0))
    tick(session_factory, w(20, 5, 0), box)
    assert tick(session_factory, w(20, 18, 50), box) == []
    [msg] = tick(session_factory, w(20, 19, 4), box)
    assert msg.startswith("🗓️ Rekap minggu ini (14 Des – 20 Des)")
    assert "Pengeluaran: Rp27.000 dari porsi 4 hari" in msg
    assert "• Makan & Minum: Rp25.000 / ~Rp" in msg
    assert "Siklus hari ke-4/31" in msg
    assert "Agenda minggu depan" in msg and "Seminar" in msg
    assert all("Rekap" not in m for m in tick(session_factory, w(20, 21, 30), box))
    assert all("Rekap" not in m for m in tick(session_factory, w(19, 19, 30), box))  # Sabtu


# --- laporan siklus & cek kiriman ------------------------------------------------------------

def test_laporan_siklus_tgl_16_lalu_tidak_diulang_saat_siklus_baru(session_factory, talk, box):
    start_cycle(talk, w(17, 10))
    talk.now = w(20, 12)
    talk("makan 50rb")
    assert all("Laporan siklus" not in m for m in tick(session_factory, w(15, 5, 0, 1, 2027), box))
    msgs = tick(session_factory, w(16, 5, 3, 1, 2027), box)
    assert len(msgs) == 2 and msgs[0].startswith("☀️ Pagi!")
    report = msgs[1]
    assert report.startswith("📒 Laporan siklus (gaji baru belum dicatat)")
    assert "Siklus ini (17 Des – 15 Jan)" in report and "Makan & Minum: Rp50.000" in report
    assert tick(session_factory, w(16, 9, 0, 1, 2027), box) == []
    start_cycle(talk, w(17, 9, 0, 1, 2027))
    assert all("Laporan siklus" not in m for m in tick(session_factory, w(17, 9, 15, 1, 2027), box))


def test_laporan_siklus_saat_siklus_baru_dimulai(session_factory, talk, box):
    start_cycle(talk, w(17, 10))
    talk.now = w(20, 12)
    talk("makan 50rb")
    start_cycle(talk, w(14, 10, 0, 1, 2027))  # kiriman datang lebih awal
    msgs = tick(session_factory, w(14, 10, 10, 1, 2027), box)
    report = next(m for m in msgs if "Laporan siklus" in m)
    assert "Siklus lalu (17 Des – 13 Jan)" in report and "Rp50.000" in report
    assert "Tabungan Rp0" in report
    assert all("Laporan siklus" not in m for m in tick(session_factory, w(14, 10, 25, 1, 2027), box))
    # siklus baru tidak memicu laporan tgl 16
    assert all("Laporan siklus" not in m for m in tick(session_factory, w(16, 5, 5, 1, 2027), box))


def test_undo_siklus_baru_sebelum_tick_tidak_mengirim_laporan(session_factory, talk, box):
    start_cycle(talk, w(17, 10))
    start_cycle(talk, w(14, 10, 0, 1, 2027))
    talk("undo")
    msgs = tick(session_factory, w(14, 10, 10, 1, 2027), box)
    assert all("Laporan siklus" not in m for m in msgs)


def test_cek_kiriman_tgl_18(session_factory, talk, box):
    start_cycle(talk, w(17, 10))
    tick(session_factory, w(17, 5, 0, 1, 2027), box)
    msgs = tick(session_factory, w(18, 5, 5, 1, 2027), box)
    assert "Gaji sudah masuk?" in msgs[0] and "🔔 Juga:" in msgs[0]
    assert tick(session_factory, w(19, 5, 5, 1, 2027), box)[0].count("Gaji sudah masuk") == 0


def test_cek_kiriman_tidak_muncul_bila_siklus_baru_sudah_mulai(session_factory, talk, box):
    start_cycle(talk, w(17, 10))
    assert all("Gaji sudah masuk" not in m for m in tick(session_factory, w(18, 5, 5), box))


def test_cek_kiriman_tanpa_siklus(session_factory, box):
    msgs = tick(session_factory, w(18, 5, 5), box)
    assert "Gaji sudah masuk?" in msgs[0]


# --- tagihan H-3 -----------------------------------------------------------------------------

def test_pengingat_tagihan_h3_tanpa_siklus_baru(session_factory, box):
    assert tick(session_factory, w(16, 5, 0), box)[0].count("Kos") == 0  # H-4
    [msg] = tick(session_factory, w(17, 5, 2), box)
    assert msg.count("Kos Rp1.550.000") == 1  # bagian tagihan; item H-3 tidak diulang
    assert statuses(session_factory)["bill:1:2026-12-20"] == "merged"


def test_pengingat_tagihan_terkirim_sendiri_bila_ringkasan_sudah_lewat(session_factory, box):
    from app.models import RecurringBill

    tick(session_factory, w(15, 5, 0), box)
    with session_factory() as s:  # H-5 (remind_days_before diubah) setelah ringkasan pagi terkirim
        s.get(RecurringBill, 1).remind_days_before = 5
        s.commit()
    [msg] = tick(session_factory, w(15, 9, 0), box)
    assert msg.startswith("🏠 Pengingat tagihan: 📌 Kos Rp1.550.000 jatuh tempo Min, 20 Des (5 hari lagi)")
    assert '"bayar kos 1.550.000"' in msg


def test_tagihan_bertepatan_awal_siklus_tidak_diulang(session_factory, talk, box):
    start_cycle(talk, w(17, 4))  # 04.00: siklus mulai sebelum ringkasan pagi
    tick(session_factory, w(17, 5, 1), box)
    assert "bill:1:2026-12-20" not in statuses(session_factory)


# --- perpanjangan seri tugas berulang -----------------------------------------------------------

def test_perpanjang_seri_harian(session_factory, talk, box):
    talk.now = w(17, 10)
    talk("tiap hari jam 6 olahraga")
    with session_factory() as s:
        assert s.scalar(select(func.count()).select_from(Task)) == 14
        last = s.scalar(select(func.max(Task.due_date)))
    d7, d6 = last - timedelta(days=6), last - timedelta(days=5)
    tick(session_factory, w(d7.day - 1, 10, 0, d7.month, d7.year), box)  # sisa open 8: belum
    tick(session_factory, w(d7.day, 10, 0, d7.month, d7.year), box)  # sisa open 7: belum
    with session_factory() as s:
        assert s.scalar(select(func.count()).select_from(Task)) == 14
    tick(session_factory, w(d6.day, 10, 0, d6.month, d6.year), box)  # 6 < 7: tambah sampai 14 open
    with session_factory() as s:
        rows = s.scalars(select(Task).where(Task.due_date >= d6).order_by(Task.due_date)).all()
        assert len(rows) == 14 and rows[-1].due_date == d6 + timedelta(days=13)
        series = {t.series_id for t in rows}
        assert len(series) == 1 and None not in series
        assert all(t.due_at.astimezone(WIB).time() == time(6, 0) for t in rows)
        assert rows[-1].recurrence == "daily" and rows[-1].source_msg_id == "tick"
    tick(session_factory, w(d6.day, 10, 15, d6.month, d6.year), box)
    with session_factory() as s:
        assert s.scalar(select(func.count()).select_from(Task)) == 22  # idempoten


def test_seri_yang_dihapus_tidak_diperpanjang(session_factory, talk, box):
    talk.now = w(17, 10)
    talk("tiap Senin jam 6 olahraga")
    talk.now = w(18, 10)
    talk("hapus semua olahraga")
    tick(session_factory, w(1, 10, 0, 2, 2027), box)
    with session_factory() as s:
        assert s.scalar(select(func.count()).select_from(Task)) == 8
        assert s.scalar(select(func.count()).select_from(Task).where(Task.status == "open")) == 0


def test_seri_bulanan_lewat_lama_tidak_membuat_kejadian_lampau(session_factory, talk, box):
    talk.now = w(17, 10)
    talk("tiap tgl 1 bayar internet")
    tick(session_factory, w(2, 10, 0, 8, 2027), box)  # 6 kejadian: 1 Jan - 1 Jun; sudah lewat semua
    with session_factory() as s:
        dates = s.scalars(select(Task.due_date).where(Task.source_msg_id == "tick").order_by(Task.due_date)).all()
    assert dates[0] == date(2027, 9, 1) and len(dates) == 6


# --- kiriman gagal & endpoint ---------------------------------------------------------------

def test_kirim_gagal_dicoba_lagi_tick_berikutnya(session_factory, box):
    box.fail = True
    with session_factory() as s:
        errors = run_due_jobs(s, w(18, 5, 1), Outbox(box, "111"))
    assert [n for n, _ in errors] == ["dispatch"]
    assert statuses(session_factory)["morning:2026-12-18"] == "pending"
    box.fail = False
    assert len(tick(session_factory, w(18, 5, 16), box)) == 1
    assert tick(session_factory, w(18, 5, 31), box) == []


def test_klaim_sending_macet_dikembalikan(session_factory, box):
    tick(session_factory, w(18, 5, 1), None)
    with session_factory() as s:
        s.execute(jobs.update(OutboundQueue).values(status="sending", sent_at=w(18, 5, 2)))
        s.commit()
    assert tick(session_factory, w(18, 5, 5), box) == []  # mungkin sedang dikirim tick lain
    assert len(tick(session_factory, w(18, 5, 20), box)) == 1


def test_error_satu_job_tidak_menghentikan_job_lain(session_factory, box, monkeypatch):
    def rusak(session, now):
        raise RuntimeError("job sengaja gagal")

    monkeypatch.setattr(jobs, "JOBS", [rusak, jobs.queue_morning])
    with session_factory() as s:
        errors = run_due_jobs(s, w(18, 5, 1), Outbox(box, "111"))
    assert [n for n, _ in errors] == ["rusak"]
    assert len(box.sent) == 1


def test_endpoint_tick_mengirim_ke_pemilik(client, session_factory, fake_tg, monkeypatch):
    monkeypatch.setattr(jobs, "JOBS", [lambda s, now: jobs.enqueue(s, "bill", "tes:1", "halo dari tick", now, important=True)])
    r = client.post("/internal/tick", headers={"Authorization": f"Bearer {CRON_SECRET}"})
    assert r.status_code == 200
    assert fake_tg.texts() == ["halo dari tick"]
    assert fake_tg.sent[0]["chat_id"] == "111"
    with session_factory() as s:
        assert s.scalar(select(func.count()).select_from(TickLog)) == 1
        assert s.scalars(select(ErrorLog)).all() == []


def test_endpoint_tick_mode_setup_tidak_mengirim(make_client, fake_tg, monkeypatch):
    client = make_client(owner_telegram_id="")
    monkeypatch.setattr(jobs, "JOBS", [lambda s, now: jobs.enqueue(s, "bill", "tes:2", "x", now, important=True)])
    assert client.post("/internal/tick", headers={"Authorization": f"Bearer {CRON_SECRET}"}).status_code == 200
    assert fake_tg.texts() == []
