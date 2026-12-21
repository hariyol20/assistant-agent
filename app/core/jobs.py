"""Pekerjaan terjadwal berbasis "jatuh tempo" (Sprint 4), dipanggil /internal/tick.

Dua tahap per tick:
1. PRODUCER (JOBS): tiap job memeriksa apa yang SUDAH jatuh tempo lalu memasukkannya ke
   outbound_queue dengan dedup_key unik (INSERT ... ON CONFLICT DO NOTHING). Satu kejadian =
   satu baris, jadi tick ganda, jitter 15 menit, atau tick yang terlewat tidak membuat kiriman
   ganda; yang terlewat dikerjakan di tick berikutnya. Perpanjangan seri tugas berulang juga di sini.
2. DISPATCH: kirim baris `pending` yang due_at <= sekarang (pengingat dan ringkasan, EARLY_KINDS: boleh sampai
   REMINDER_EARLY lebih awal, agar tiba SEBELUM waktunya, bukan di tick sesudahnya). Tiap baris diklaim dulu
   (pending -> sending, UPDATE bersyarat) dan di-commit per kiriman, jadi dua tick yang
   tumpang tindih tidak mengirim pesan yang sama. Kirim gagal -> kembali pending (dicoba tick
   berikutnya). Klaim `sending` yang macet > 10 menit dikembalikan ke pending.

Jam tenang (settings.quiet_hours, 22:00-03:00) sampai jam ringkasan pagi (settings.summary_time,
05:00): pesan proaktif ditahan lalu digabung ke ringkasan pagi; tugas prioritas tinggi (❗) boleh
menembus. Catatan: cron Vercel `*/15 4-21` (Asia/Jakarta) tidak memanggil tick antara 21.45 dan
04.00, jadi semua yang jatuh tempo malam hari otomatis ikut ringkasan pagi (dikirim di tick ~04.58).

Semua angka dari kode + DB. LLM hanya dipakai modul lowongan (Sprint 5, app/jobs/collect.py) untuk
mengekstrak email alert dan memberi skor, SETELAH pesan proaktif dikirim; digest 08.00 = producer biasa.
"""

import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from typing import TYPE_CHECKING

from sqlalchemy import case, func, select, update
from sqlalchemy.orm import Session

from app.db import insert_ignore
from app.finance.bills import active_bills, bill_state, state_text
from app.finance.cycle import MIN_CYCLE_DAYS, cycle_days
from app.finance.export import ExportFile, ExportRequest, build_export
from app.finance.fmt import WIB, rp, rp_round, tgl, today_wib
from app.finance.service import (
    Ctx,
    compute_status,
    current_cycle,
    cycle_report,
    cycle_target,
    debt_line,
    saved_this_cycle,
    saving_progress,
    get_setting,
    last_closed_cycle,
    setting_int,
    spending_by_category,
)
from app.messaging.base import MessagingAdapter
from app.models import ErrorLog, JobRun, MessageLog, OutboundQueue, Task, Transaction
from app.tasks.attachments import attachments_for, bot_details
from app.tasks.service import (
    SERIES_COUNT,
    _list_week,
    _tasks_between,
    block,
    due_time,
    hhmm,
    pinned_lines,
    to_due_at,
)
from app.when import next_occurrence

if TYPE_CHECKING:
    from app.jobs.collect import JobSearch

log = logging.getLogger("assistant")

DueJob = Callable[[Session, datetime], None]

EVENING_AT = time(21, 0)  # pengingat catat pengeluaran
NIGHT_AT = time(22, 0)  # tinjauan malam: tugas hari ini yang belum selesai
NIGHT_FROM = time(21, 45)  # tick terakhir cron (~21.58) harus sudah memasukkannya: 15 menit lebih awal
NIGHT_UNTIL = time(23, 30)  # tick telat dari pemicu lain masih boleh mengirim sampai sini
OVERDUE_LIST_MAX = 5  # daftar tugas lewat di ringkasan pagi dan tinjauan malam
JOB_DIGEST_AT = time(8, 0)  # digest lowongan Senin-Sabtu (PRD bagian 10)
WEEKLY_AT = time(19, 0)  # rekap mingguan (Minggu)
BACKUP_MODULES = ("finance", "tasks")  # cadangan CSV mingguan, dikirim setelah rekap Minggu
BACKUP_KEEP_TRYING = timedelta(days=2)
ERROR_WINDOW = timedelta(hours=24)  # error yang dilaporkan di ringkasan pagi
LLM_ERROR_NOISE = 5  # error LLM sesekali (bot pakai pola kode) baru dilaporkan bila sebanyak ini
_ERROR_LABELS = {
    "agent": "balas pesan",
    "agent:file": "baca berkas",
    "agent:voice": "baca voice note",
    "agent:struk": "baca struk",
    "webhook/telegram": "terima pesan",
    "internal/tick": "tick",
    "tick:dispatch": "kirim pesan terjadwal",
    "tick:jobs_gmail": "ambil email lowongan",
    "tick:jobs_api": "sumber lowongan",
}
BILL_LOOKAHEAD_DAYS = 3  # ringkasan pagi: tagihan dalam 3 hari ke depan
CARRY_DAYS = 7
REMINDER_GRACE = timedelta(hours=1)  # pengingat yang telat (tick terlewat) masih dikirim s.d. 1 jam lewat
# Satu jarak tick. Di Hobby tick datang ~13 menit setelah jadwal cron (:13/:28/:43/:58), jadi menunggu
# sampai waktunya lewat membuat pengingat selalu telat; tick terakhir sebelum waktunya yang mengirim.
REMINDER_EARLY = timedelta(minutes=15)
SECOND_REMINDER = timedelta(minutes=10)  # pengingat kedua: ~10 menit sebelum jam tugas (tiba di tick terdekat)
OVERNIGHT_LOOKBACK = timedelta(hours=9)  # pengingat malam hari (tanpa tick) ikut ringkasan pagi
SENDING_STALE = timedelta(minutes=10)
INCOME_LOOKBACK_DAYS = 10
CLOSED_REPORT_DAYS = 7  # laporan siklus yang baru ditutup: hanya bila ditutup <= 7 hari lalu
# Seri tugas berulang diperpanjang bila sisa kejadian open (hari ini ke depan) < ambang ini,
# sampai jumlahnya kembali SERIES_COUNT (14 / 8 / 6).
SERIES_MIN_OPEN = {"daily": 7, "weekly": 4, "monthly": 3}
SERIES_MAX_NEW = 40  # pengaman per seri per tick
MERGEABLE = {"reminder", "bill", "income_check"}  # ikut ringkasan pagi bila jatuh tempo bersamaan
# Boleh dikirim sampai REMINDER_EARLY lebih awal, karena tick Hobby tidak jatuh tepat di jamnya.
EARLY_KINDS = ("reminder", "night", "morning", "bill", "income_check", "cycle_report")
_DAY_FULL = ["Senin", "Selasa", "Rabu", "Kamis", "Jumat", "Sabtu", "Minggu"]
PLACEHOLDER = "(disusun saat dikirim)"


# --- waktu ------------------------------------------------------------------------


def wib(now_utc: datetime) -> datetime:
    if now_utc.tzinfo is None:
        now_utc = now_utc.replace(tzinfo=UTC)
    return now_utc.astimezone(WIB)


def at_wib(d: date, t: time) -> datetime:
    return datetime.combine(d, t, tzinfo=WIB).astimezone(UTC)


def _hhmm(value: str, default: time) -> time:
    try:
        h, m = value.strip().split(":")
        return time(int(h), int(m))
    except (ValueError, AttributeError):
        return default


def summary_time(s: Session) -> time:
    return _hhmm(get_setting(s, "summary_time", "05:00"), time(5, 0))


def quiet_hours(s: Session) -> tuple[time, time]:
    raw = get_setting(s, "quiet_hours", "22:00-03:00")
    try:
        a, b = raw.split("-")
    except ValueError:
        a, b = "22:00", "03:00"
    return _hhmm(a, time(22, 0)), _hhmm(b, time(3, 0))


def _in_window(t: time, start: time, end: time) -> bool:
    if start <= end:
        return start <= t < end
    return t >= start or t < end  # melewati tengah malam


def holding(s: Session, now: datetime) -> bool:
    """Jam tenang s.d. jam ringkasan pagi: pesan proaktif biasa ditahan (digabung ke ringkasan). Jendela
    berakhir REMINDER_EARLY sebelum jam ringkasan, supaya tick 04.58 mengirim ringkasan SEBELUM 05.00."""
    q_start, _ = quiet_hours(s)
    end = (datetime.combine(date(2000, 1, 2), summary_time(s)) - REMINDER_EARLY).time()
    return _in_window(wib(now).time(), q_start, end)


def daytime(s: Session, now: datetime) -> bool:
    """Di luar jam tahan (04.45-22.00)."""
    return not holding(s, now)


# --- antrean ----------------------------------------------------------------------


def enqueue(
    s: Session, kind: str, key: str, body: str, due_at: datetime,
    expires_at: datetime | None = None, important: bool = False, ref_id: int | None = None,
) -> bool:
    """Masukkan ke outbound_queue sekali saja per dedup_key. True bila baris baru."""
    return insert_ignore(
        s, OutboundQueue.__table__,
        {"kind": kind, "body": body, "dedup_key": key, "due_at": due_at, "expires_at": expires_at,
         "important": important, "ref_id": ref_id, "status": "pending"},
        ["dedup_key"],
    )


def queued(s: Session, key: str) -> bool:
    return s.scalar(select(OutboundQueue.id).where(OutboundQueue.dedup_key == key)) is not None


# --- producer: tugas berulang -----------------------------------------------------


def extend_series(s: Session, now: datetime) -> None:
    """HANDOFF 11b: buat kejadian berikutnya bila sisa kejadian open < ambang. Seri yang semua
    kejadian ke depannya dihapus ("hapus semua olahraga") dianggap berhenti. Baris buatan tick tidak
    masuk action_log (bukan dari pesan pengguna, jadi "undo" tidak membatalkannya)."""
    today = today_wib(now)
    rows = s.execute(
        select(
            Task.series_id,
            func.max(Task.due_date),
            func.sum(case(((Task.status == "open") & (Task.due_date >= today), 1), else_=0)),
            func.sum(case(((Task.status != "cancelled") & (Task.due_date >= today), 1), else_=0)),
        )
        .where(Task.series_id.is_not(None), Task.recurrence.is_not(None), Task.due_date.is_not(None))
        .group_by(Task.series_id)
    ).all()
    for series_id, last_date, open_ahead, alive_ahead in rows:
        last = s.scalar(select(Task).where(Task.series_id == series_id, Task.due_date == last_date)
                        .order_by(Task.id.desc()))
        if last is None or (not alive_ahead and last.status == "cancelled"):
            continue  # seri dihentikan
        kind = (last.recurrence or "").split(":")[0]
        if kind not in SERIES_COUNT or int(open_ahead or 0) >= SERIES_MIN_OPEN[kind]:
            continue
        tmpl = s.scalar(select(Task).where(Task.series_id == series_id, Task.status != "cancelled")
                        .order_by(Task.due_date.desc(), Task.id.desc())) or last
        tm = due_time(tmpl)
        need, d, made = SERIES_COUNT[kind] - int(open_ahead or 0), last_date, 0
        while need > 0 and made < SERIES_MAX_NEW:
            d = next_occurrence(last.recurrence, d)
            made += 1
            if d < today:
                continue  # tick lama terlewat: jangan buat kejadian di masa lalu
            s.add(Task(
                title=tmpl.title, notes=tmpl.notes, due_date=d, due_at=to_due_at(d, tm),
                priority=tmpl.priority, status="open", recurrence=last.recurrence,
                remind_before_min=tmpl.remind_before_min, series_id=series_id, source_msg_id="tick",
            ))
            need -= 1
    s.flush()


# --- producer: pengingat tugas (T-05) ---------------------------------------------


def _reminder_key(t: Task) -> str:
    return f"reminder:{t.id}:{t.due_at.astimezone(UTC):%Y%m%dT%H%M}"


def _reminder2_key(t: Task) -> str:
    return f"reminder2:{t.id}:{t.due_at.astimezone(UTC):%Y%m%dT%H%M}"


def _dur(delta: timedelta) -> str:
    mins = max(int(round(delta.total_seconds() / 60)), 1)
    h, m = divmod(mins, 60)
    if not h:
        return f"{m} menit"
    return f"{h} jam {m} menit" if m else f"{h} jam"


def reminder_text(t: Task, now: datetime, atts: list | None = None, second: bool = False) -> str:
    """Pengingat + link/catatan dan nama berkas tugas itu (berkasnya sendiri: ketik "lampiran <judul>").
    `second` = pengingat kedua (sudah dekat): ikon dan kata berbeda agar tidak tampak seperti salinan."""
    tm = hhmm(due_time(t))
    day = "" if t.due_date == today_wib(now) else f" ({tgl(t.due_date)})" if t.due_date else ""
    title = t.title + (" ❗" if t.priority == 1 else "")
    left = t.due_at - now
    if left.total_seconds() > 60:
        head = (f"🔔 Tinggal {_dur(left)}: {tm} {title}{day}" if second
                else f"⏰ {_dur(left)} lagi: {tm} {title}{day}")
    elif left.total_seconds() > -15 * 60:
        head = f"⏰ Sekarang: {tm} {title}{day}"
    else:
        head = f"⏰ Jam {tm}{day}: {title}. Udah beres? Kalau udah, bilang \"{t.title.lower()} udah selesai\"."
    return "\n".join([head, *bot_details(t.notes, atts)])


def _overnight(s: Session, at: datetime) -> bool:
    """Jatuh di jam tanpa tick (jam tenang s.d. ringkasan pagi, juga sejak tick terakhir 21.45)."""
    q_start, _ = quiet_hours(s)
    start = (datetime.combine(date(2000, 1, 2), q_start) - timedelta(minutes=30)).time()
    return _in_window(wib(at).time(), start, summary_time(s))


def queue_task_reminders(s: Session, now: datetime) -> None:
    tasks = s.scalars(
        select(Task).where(
            Task.status == "open", Task.due_at.is_not(None), Task.remind_before_min.is_not(None),
            Task.due_at > now - OVERNIGHT_LOOKBACK, Task.due_at <= now + timedelta(days=2),
        )
    )
    for t in tasks:
        lead = timedelta(minutes=max(t.remind_before_min or 0, 0))
        remind_at = t.due_at - lead
        created_after_due = t.created_at is not None and t.created_at >= t.due_at
        if remind_at <= now + REMINDER_EARLY and not created_after_due:
            late = now - t.due_at
            if late <= REMINDER_GRACE or _overnight(s, remind_at):  # tick terlewat lama di siang hari: basi
                enqueue(s, "reminder", _reminder_key(t), reminder_text(t, now), remind_at,
                        important=t.priority == 1, ref_id=t.id)
        # Pengingat kedua ~10 menit sebelum jam tugas, hanya bila pengingat pertamanya jauh lebih awal dan
        # tugasnya sudah ada sejak sebelum itu. Jam tanpa tick (malam) dilewati: yang pertama sudah ikut ringkasan pagi.
        second_at = t.due_at - SECOND_REMINDER
        if (
            lead >= SECOND_REMINDER + REMINDER_EARLY and second_at <= now + REMINDER_EARLY and now < t.due_at
            and (t.created_at is None or t.created_at <= second_at - REMINDER_EARLY)
            and not _overnight(s, second_at)
        ):
            enqueue(s, "reminder", _reminder2_key(t), reminder_text(t, now, second=True), second_at,
                    important=t.priority == 1, ref_id=t.id)


# --- producer: tagihan H-3, cek kiriman, laporan siklus ---------------------------


def queue_bill_reminders(s: Session, now: datetime) -> None:
    """Pengingat H-3 (recurring_bills.remind_days_before). Dilewati bila siklus baru dimulai di
    rentang pengingat (pesan awal siklus sudah memuat status tagihan)."""
    today = today_wib(now)
    cycle = current_cycle(s)
    for b in active_bills(s):
        st = bill_state(s, b, today)
        if st.settled or st.due < today:
            continue
        start = st.due - timedelta(days=b.remind_days_before)
        if today < start:
            continue
        key = f"bill:{b.id}:{st.due.isoformat()}"
        if cycle is not None and start <= cycle.start_date <= today:
            continue
        body = (f"🏠 Pengingat tagihan: {state_text(st, today)}\n"
                f"Kalau sudah bayar, catat mis. \"bayar {b.name.lower()} {rp(st.amount - st.paid).replace('Rp', '')}\".")
        enqueue(s, "bill", key, body, at_wib(today, summary_time(s)))


def queue_income_check(s: Session, now: datetime) -> None:
    """HANDOFF 3: sampai tgl 18 (expected_cycle_day + 1) belum ada pemasukan -> tanya sekali per bulan."""
    today = today_wib(now)
    check_day = setting_int(s, "expected_cycle_day", 17) + 1
    if today.day < check_day or not daytime(s, now):
        return
    cycle = current_cycle(s)
    if cycle is not None and (today - cycle.start_date).days < MIN_CYCLE_DAYS:
        return
    recent = s.scalar(select(func.count()).select_from(Transaction).where(
        Transaction.type == "income", Transaction.deleted_at.is_(None),
        Transaction.tx_date >= today - timedelta(days=INCOME_LOOKBACK_DAYS),
    ))
    if recent:
        return
    base = setting_int(s, "base_income", 5_729_000)
    body = (f"💸 Gaji sudah masuk? Kalau sudah, catat \"gaji masuk {rp(base).replace('Rp', '')}\" "
            "ya, nanti kutanya mau mulai siklus baru.")
    enqueue(s, "income_check", f"income_check:{today:%Y-%m}", body, at_wib(today, summary_time(s)))


def queue_cycle_report(s: Session, now: datetime) -> None:
    """K-06: laporan siklus sekali per siklus (dedup cycle_report:<id>): saat siklus baru dimulai
    (siklus lalu baru ditutup), atau jam ringkasan pagi H-1 perkiraan siklus berikutnya (tgl 16)
    bila kiriman baru belum dicatat."""
    today = today_wib(now)
    if not daytime(s, now):
        return
    cur = current_cycle(s)
    closed = last_closed_cycle(s)
    if (closed is not None and closed.end_date is not None and cur is not None
            and cur.start_date > closed.end_date
            and (today - closed.end_date).days <= CLOSED_REPORT_DAYS):
        key = f"cycle_report:{closed.id}"
        if not queued(s, key):
            label = f"Siklus lalu ({tgl(closed.start_date, False)} – {tgl(closed.end_date, False)})"
            enqueue(s, "cycle_report", key, "📒 Laporan siklus\n" + cycle_report(s, closed, closed.end_date, label), now)
    if cur is None:
        return
    days = cycle_days(cur.start_date, today, setting_int(s, "expected_cycle_day", 17))
    report_day = days.next_start - timedelta(days=1)
    key = f"cycle_report:{cur.id}"
    if today < report_day or today - timedelta(days=1) < cur.start_date or queued(s, key):
        return
    end = today - timedelta(days=1)
    label = f"Siklus ini ({tgl(cur.start_date, False)} – {tgl(end, False)})"
    base = setting_int(s, "base_income", 5_729_000)
    body = ("📒 Laporan siklus (gaji baru belum dicatat)\n" + cycle_report(s, cur, end, label)
            + f"\nKalau gaji sudah masuk, catat \"gaji masuk {rp(base).replace('Rp', '')}\" untuk mulai siklus baru.")
    enqueue(s, "cycle_report", key, body, at_wib(report_day, summary_time(s)))


# --- producer: 21.00, Minggu 19.00, ringkasan pagi --------------------------------


def queue_evening_nudge(s: Session, now: datetime) -> None:
    """21.00: belum ada catatan pengeluaran hari ini -> ingatkan. Kedaluwarsa saat jam tenang."""
    local, today = wib(now), today_wib(now)
    if local.time() < EVENING_AT or not daytime(s, now):
        return
    key = f"evening:{today.isoformat()}"
    if queued(s, key):
        return
    n = s.scalar(select(func.count()).select_from(Transaction).where(
        Transaction.type.in_(("expense", "loan")), Transaction.deleted_at.is_(None),
        (Transaction.tx_date == today) | (Transaction.created_at >= at_wib(today, time(0))),
    ))
    if n:
        return
    body = ("🌙 Hari ini belum ada catatan pengeluaran. Ada yang keluar? Ketik aja, mis. "
            "\"makan 25rb, parkir 2rb\". Kalau memang nggak jajan, abaikan aja 😄")
    enqueue(s, "evening", key, body, at_wib(today, EVENING_AT), expires_at=at_wib(today, quiet_hours(s)[0]))


def overdue_lines(s: Session, today: date) -> list[str]:
    """Tugas dari 1-7 hari lalu yang belum selesai: judul + tanggalnya (maks. 5), sisanya dihitung."""
    late = _tasks_between(s, today - timedelta(days=CARRY_DAYS), today - timedelta(days=1), open_only=True)
    if not late:
        return []
    lines = [f"⚠️ {len(late)} tugas yang lewat belum selesai:"]
    lines += [block(t, None, show_date=True, today=today).replace(" ⚠️ lewat", "") for t in late[:OVERDUE_LIST_MAX]]
    if len(late) > OVERDUE_LIST_MAX:
        lines.append(f"…dan {len(late) - OVERDUE_LIST_MAX} lagi (ketik \"tugas yang belum selesai\").")
    return lines


def queue_night_review(s: Session, now: datetime) -> None:
    """22.00: tinjauan malam. Masuk antrean sejak 21.45 supaya tick 21.58 (tick terakhir cron) mengirimnya
    tepat sebelum 22.00. Penting = boleh menembus jam tenang bila tick telat. Isi disusun saat dikirim
    (night_text); kosong = tidak dikirim."""
    local, today = wib(now), today_wib(now)
    if not (NIGHT_FROM <= local.time() < NIGHT_UNTIL):
        return
    enqueue(s, "night", f"night:{today.isoformat()}", PLACEHOLDER, at_wib(today, NIGHT_AT),
            expires_at=at_wib(today, NIGHT_UNTIL), important=True)


def night_text(s: Session, now: datetime) -> str | None:
    """Tugas hari ini yang belum selesai + tugas lewat + pratinjau tugas besok. None bila ketiganya kosong."""
    today = today_wib(now)
    tomorrow = today + timedelta(days=1)
    open_today = _tasks_between(s, today, today, open_only=True)
    late = overdue_lines(s, today)
    next_day = _tasks_between(s, tomorrow, tomorrow, open_only=True)
    pins = pinned_lines(s, today)
    if not open_today and not late and not next_day and not pins:
        return None
    atts = attachments_for(s, [t.id for t in [*open_today, *next_day]])
    lines = ["🌙 Tinjauan malam"]
    if open_today:
        lines.append(f"📋 {len(open_today)} tugas hari ini belum selesai:")
        lines += [block(t, atts.get(t.id)) for t in open_today]
    else:
        lines.append("✅ Semua tugas hari ini sudah selesai.")
    lines += late
    if open_today or late:
        lines.append("Sudah beres? Ketik \"<judul> selesai\". Belum sempat? \"pindahkan <judul> ke besok\".")
    if next_day:
        lines.append(f"📅 Besok ({tgl(tomorrow)}): {len(next_day)} tugas")
        lines += [block(t, atts.get(t.id)) for t in next_day[:OVERDUE_LIST_MAX]]
        if len(next_day) > OVERDUE_LIST_MAX:
            lines.append(f"…dan {len(next_day) - OVERDUE_LIST_MAX} lagi (ketik \"tugas besok\").")
    lines += pins  # pengingat ekstra tiap malam, sampai tugasnya selesai
    return "\n".join(lines)


def weekly_text(s: Session, now: datetime) -> str:
    today = today_wib(now)
    monday = today - timedelta(days=today.weekday())
    lines = [f"🗓️ Rekap minggu ini ({tgl(monday, False)} – {tgl(today, False)})"]
    variable, others = spending_by_category(s, monday, today)
    total = sum(a for _, a in variable)
    cycle = current_cycle(s)
    st = compute_status(s, cycle, today) if cycle is not None else None
    if st is not None:
        days_in = (today - max(monday, cycle.start_date)).days + 1
        var_ids = {c.name: c.id for c in st.cats if c.kind == "variable"}
        portion = sum(st.budget.get(i, 0) for i in var_ids.values()) * days_in / st.days.total
        head = f"💸 Pengeluaran: {rp(total)} dari porsi {days_in} hari ~{rp_round(portion)}"
        lines.append(head + (" ⚠️" if total > portion else " 👍"))
        for name, amount in variable:
            b = st.budget.get(var_ids.get(name, -1), 0)
            part = b * days_in / st.days.total
            tail = f" / ~{rp_round(part)}{' ⚠️' if part and amount > part else ''}" if b else ""
            lines.append(f"• {name}: {rp(amount)}{tail}")
    else:
        lines.append(f"💸 Pengeluaran: {rp(total)}")
        lines += [f"• {n}: {rp(a)}" for n, a in variable]
    if not variable:
        lines.append("Belum ada pengeluaran tercatat minggu ini.")
    if others:
        lines.append("Di luar itu: " + ", ".join(f"{n} {rp(a)}" for n, a in others))
    if st is not None:
        d = st.days
        lines.append(f"📊 Siklus hari ke-{d.day_no}/{d.total}: sisa anggaran fleksibel "
                     f"{rp(st.flex_budget - st.flex_spent)} dari {rp(st.flex_budget)}")
    lines.append("")
    lines.append(_list_week(Ctx(s, now, "tick"), monday + timedelta(days=7), "Agenda minggu depan", True))
    return "\n".join(lines)


def queue_weekly_recap(s: Session, now: datetime) -> None:
    local, today = wib(now), today_wib(now)
    if today.weekday() != 6 or local.time() < WEEKLY_AT or not daytime(s, now):
        return
    key = f"weekly:{today.isoformat()}"
    if not queued(s, key):
        enqueue(s, "weekly", key, weekly_text(s, now), at_wib(today, WEEKLY_AT))


def queue_weekly_backup(s: Session, now: datetime) -> None:
    """Cadangan mingguan (Minggu, jam rekap): satu baris antrean per berkas, jadi bila berkas kedua gagal,
    yang pertama tidak terkirim ulang. CSV dibuat saat dikirim (dispatch)."""
    local, today = wib(now), today_wib(now)
    if today.weekday() != 6 or local.time() < WEEKLY_AT or not daytime(s, now):
        return
    due = at_wib(today, WEEKLY_AT)
    for module in BACKUP_MODULES:
        enqueue(s, "backup", f"backup:{module}:{today.isoformat()}", PLACEHOLDER, due,
                expires_at=due + BACKUP_KEEP_TRYING)


def error_note(s: Session, now: datetime) -> str | None:
    """Satu baris untuk ringkasan pagi bila ada error 24 jam terakhir. Hanya nama bagian + jumlah
    (isi error tetap di error_log)."""
    rows = s.execute(
        select(ErrorLog.where_, func.count())
        .where(ErrorLog.created_at > now - ERROR_WINDOW)
        .group_by(ErrorLog.where_)
    ).all()
    counts: dict[str, int] = {}
    llm = 0
    for where, n in rows:
        where = where or "?"
        if where.startswith("llm"):
            llm += n
            continue
        label = "dashboard" if where.startswith("web:") else _ERROR_LABELS.get(where, where)
        counts[label] = counts.get(label, 0) + n
    if llm >= LLM_ERROR_NOISE:
        counts["AI (Groq)"] = llm
    if not counts:
        return None
    ranked = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))
    top = ", ".join(f"{label} {n}×" for label, n in ranked[:3]) + (", dll." if len(ranked) > 3 else "")
    return (f"🛠️ Ada {sum(counts.values())} error dalam 24 jam terakhir: {top}. "
            "Kalau muncul terus, minta Claude cek error_log.")


def queue_morning(s: Session, now: datetime) -> None:
    """T-06: ringkasan pagi sekali sehari (isi disusun saat dikirim, lihat morning_text)."""
    today = today_wib(now)
    if not daytime(s, now):
        return
    enqueue(s, "morning", f"morning:{today.isoformat()}", PLACEHOLDER, at_wib(today, summary_time(s)),
            expires_at=at_wib(today, quiet_hours(s)[0]))


def morning_text(s: Session, now: datetime, merged: list[OutboundQueue]) -> str:
    today = today_wib(now)
    lines = [f"☀️ Pagi! {_DAY_FULL[today.weekday()]}, {tgl(today, False)}"]
    lines += pinned_lines(s, today)  # sematan paling atas: pengingat ekstra tiap pagi
    tasks = _tasks_between(s, today, today, open_only=True)
    if tasks:
        lines.append(f"📋 Hari ini {len(tasks)} tugas:")
        atts = attachments_for(s, [t.id for t in tasks])
        lines += [block(t, atts.get(t.id)) for t in tasks]
    else:
        lines.append("📋 Hari ini belum ada tugas.")
    late = overdue_lines(s, today)
    if late:
        lines += late
        lines.append("   (tanya \"hari ini ngapain aja?\" buat mindahin ke hari ini)")
    cycle = current_cycle(s)
    if cycle is not None:
        st = compute_status(s, cycle, today)
        line = f"🍚 Jatah makan hari ini: {rp(st.day_allowance)}"
        lines.append(line + f" · sisa {st.days.left} hari siklus")
        # Seminggu terakhir siklus: ingatkan bila tabungan belum mencapai batas minimal.
        if st.days.left <= 7 and saved_this_cycle(s, cycle) < cycle_target(cycle, "min"):
            lines.append(f"⚠️ {saving_progress(s, cycle)}")
    else:
        lines.append("💸 Belum ada siklus berjalan, jadi jatah harian belum dihitung.")
    bills = []
    for b in active_bills(s):
        bst = bill_state(s, b, today)
        if not bst.settled and (bst.due - today).days <= BILL_LOOKAHEAD_DAYS:
            bills.append(state_text(bst, today))
    if bills:
        lines.append(f"🏠 Tagihan {BILL_LOOKAHEAD_DAYS} hari ke depan:")
        lines += bills
    owed = debt_line(Ctx(s, now, "tick"))
    if owed:
        lines.append(owed)
    note = error_note(s, now)
    if note:
        lines.append(note)
    extra =[m.body for m in merged if m.kind != "bill"]  # tagihan sudah ada di bagian atas
    if extra:
        lines.append("")
        lines.append("🔔 Juga:")
        lines += extra
    return "\n".join(lines)


def queue_job_digest(s: Session, now: datetime) -> None:
    """J-07: Senin-Sabtu sejak 08.00, sekali sehari, bila ada lowongan skor >= 60 (DIGEST_MIN) yang belum dikirim.
    Bila jam 08.00 belum ada, dicek lagi tiap tick s.d. jam tenang (lowongan yang baru dinilai siang hari
    tetap dikirim hari itu). Lowongan yang masuk digest ditandai (digest_date/digest_no) saat antre.
    Hari tanpa lowongan cocok: SATU pesan "belum ada" (kunci terpisah, jadi digest siang tetap bisa menyusul)."""
    from app.jobs.service import build_digest, no_match_text

    local, today = wib(now), today_wib(now)
    if today.weekday() == 6 or local.time() < JOB_DIGEST_AT or not daytime(s, now):
        return
    key = f"job_digest:{today.isoformat()}"
    if queued(s, key):
        return
    body = build_digest(s, now)
    if body is not None:
        enqueue(s, "job_digest", key, body, now)
        return
    none_key = f"job_digest_none:{today.isoformat()}"
    # Hanya bila pengambilan lowongan pernah jalan: tanpa itu "belum ada yang cocok" menyesatkan.
    if not queued(s, none_key) and s.scalar(select(func.count()).select_from(JobRun)):
        enqueue(s, "job_digest_none", none_key, no_match_text(s, now), now, expires_at=at_wib(today, quiet_hours(s)[0]))


JOBS: list[DueJob] = [
    extend_series,
    queue_task_reminders,
    queue_bill_reminders,
    queue_income_check,
    queue_cycle_report,
    queue_evening_nudge,
    queue_night_review,
    queue_weekly_recap,
    queue_weekly_backup,
    queue_morning,
    queue_job_digest,
]


# --- dispatch ---------------------------------------------------------------------


@dataclass
class Outbox:
    adapter: MessagingAdapter
    chat_id: str

    def send(self, s: Session, kind: str, body: str) -> None:
        ids = self.adapter.send_text(self.chat_id, body)
        insert_ignore(
            s, MessageLog.__table__,
            {"channel": self.adapter.channel, "msg_id": f"out:{ids[0] if ids else kind}", "direction": "out",
             "body": body, "intent": f"proactive:{kind}"},
            ["channel", "msg_id"],
        )

    def send_file(self, s: Session, kind: str, file: ExportFile, caption: str) -> None:
        msg_id = self.adapter.send_document(self.chat_id, file.filename, file.data, caption)
        insert_ignore(
            s, MessageLog.__table__,
            {"channel": self.adapter.channel, "msg_id": f"out:{msg_id or file.filename}", "direction": "out",
             "body": f"[berkas {file.filename}]", "intent": f"proactive:{kind}"},
            ["channel", "msg_id"],
        )


def _claim(s: Session, ids: list[int], now: datetime) -> list[int]:
    if not ids:
        return []
    got = list(s.scalars(
        update(OutboundQueue).where(OutboundQueue.id.in_(ids), OutboundQueue.status == "pending")
        .values(status="sending", sent_at=now).returning(OutboundQueue.id)
    ))
    s.commit()
    return got


def _release(s: Session, ids: list[int]) -> None:
    s.rollback()
    s.execute(update(OutboundQueue).where(OutboundQueue.id.in_(ids), OutboundQueue.status == "sending")
              .values(status="pending", sent_at=None))
    s.commit()


def _reminder_still_valid(s: Session, item: OutboundQueue) -> Task | None:
    t = s.get(Task, item.ref_id) if item.ref_id else None
    if t is None or t.status != "open" or t.due_at is None:
        return None
    if item.dedup_key not in (_reminder_key(t), _reminder2_key(t)):
        return None  # jam tugas dipindah: pengingat lama basi
    return t


def _send_backup(s: Session, now: datetime, outbox: Outbox, item: OutboundQueue) -> bool:
    """Kirim satu berkas cadangan. False bila modul itu belum punya data (tidak ada yang dikirim)."""
    module = item.dedup_key.split(":")[1]
    result = build_export(s, ExportRequest(module, "all"), now)
    if isinstance(result, str):
        return False
    outbox.send_file(s, "backup", result, "💾 Cadangan mingguan. " + result.caption)
    item.body = result.filename
    return True


def dispatch(s: Session, now: datetime, outbox: Outbox) -> int:
    """Kirim antrean yang jatuh tempo. Mengembalikan jumlah pesan terkirim."""
    Q = OutboundQueue
    s.execute(update(Q).where(Q.status == "sending", Q.sent_at < now - SENDING_STALE)
              .values(status="pending", sent_at=None))
    s.execute(update(Q).where(Q.status == "pending", Q.expires_at.is_not(None), Q.expires_at <= now)
              .values(status="expired"))
    s.commit()
    ripe = (Q.due_at <= now) | (Q.kind.in_(EARLY_KINDS) & (Q.due_at <= now + REMINDER_EARLY))
    items = list(s.scalars(select(Q).where(Q.status == "pending", ripe).order_by(Q.due_at, Q.id)))
    if holding(s, now):
        items = [i for i in items if i.important]  # sisanya ditahan untuk ringkasan pagi
    # Pengingat yang tugasnya sudah selesai/dihapus/dipindah: buang.
    live: list[OutboundQueue] = []
    for i in items:
        if i.kind == "reminder":
            t = _reminder_still_valid(s, i)
            if t is None:
                i.status = "expired"
                continue
            i.body = reminder_text(t, now, attachments_for(s, [t.id]).get(t.id), second=i.dedup_key.startswith("reminder2:"))
        elif i.kind == "night":
            text = night_text(s, now)
            if text is None:  # semua beres: nggak perlu mengganggu
                i.status = "expired"
                continue
            i.body = text
        live.append(i)
    s.commit()

    sent = 0
    morning = next((i for i in live if i.kind == "morning"), None)
    rest = live
    if morning is not None:
        merged = [i for i in live if i.kind in MERGEABLE]
        rest = [i for i in live if i is not morning and i not in merged]
        if _claim(s, [morning.id], now):
            got = set(_claim(s, [m.id for m in merged], now))
            merged = [m for m in merged if m.id in got]
            body = morning_text(s, now, merged)
            try:
                outbox.send(s, "morning", body)
            except Exception:
                _release(s, [morning.id, *got])
                raise
            morning.status, morning.body, morning.sent_at = "sent", body, now
            for m in merged:
                m.status, m.merged_into, m.sent_at = "merged", morning.id, now
            s.commit()
            sent += 1
    # Berkas cadangan paling akhir: bila gagal terus, pesan lain tidak ikut tertahan.
    for i in sorted(rest, key=lambda item: item.kind == "backup"):
        if not _claim(s, [i.id], now):
            continue
        try:
            if i.kind == "backup":
                delivered = _send_backup(s, now, outbox, i)
            else:
                outbox.send(s, i.kind, i.body)
                delivered = True
        except Exception:
            _release(s, [i.id])
            raise
        i.status, i.sent_at = ("sent" if delivered else "expired"), now
        s.commit()
        sent += delivered
    return sent


def run_due_jobs(
    session: Session, now_utc: datetime, outbox: Outbox | None = None, search: "JobSearch | None" = None,
) -> list[tuple[str, Exception]]:
    """Jalankan semua producer, dispatch, lalu pengumpulan lowongan (bila `search` ada). Error satu job
    tidak menghentikan job lain; semua error dikembalikan (dicatat ke error_log oleh endpoint, yang lalu
    membalas 500)."""
    errors: list[tuple[str, Exception]] = []
    for job in JOBS:
        try:
            job(session, now_utc)
            session.commit()
        except Exception as exc:
            session.rollback()
            session.info.clear()
            errors.append((getattr(job, "__name__", "job"), exc))
    if outbox is not None:
        try:
            dispatch(session, now_utc, outbox)
        except Exception as exc:
            session.rollback()
            errors.append(("dispatch", exc))
    if search is not None:
        from app.jobs.collect import collect

        errors += collect(session, now_utc, search)
    return errors
