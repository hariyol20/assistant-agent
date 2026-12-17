"""Ekspor CSV lewat chat (K-09 fase A): keuangan, tugas, lowongan.

Hanya MEMBACA data (tanpa action_log, tanpa undo). Perintah dikenali KODE (tanpa LLM) dan hanya bila
SEMUA kata dikenal, supaya kalimat to-do seperti "ekspor laporan ke bos besok" tetap jadi tugas.
Format: UTF-8 BOM, pemisah titik koma (Excel regional Indonesia), CRLF, nominal bilangan bulat rupiah.
Sel teks yang diawali = + - @ tab/CR diberi awalan ' (CSV injection).
"""

import csv
import io
import re
from bisect import bisect_right
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.finance.fmt import WIB, rp, tgl, today_wib
from app.jobs.urls import clean_url
from app.messaging.base import MessagingAdapter
from app.models import BudgetCycle, Category, JobListing, Task, Transaction

DELIMITER = ";"
MAX_ROWS = 20_000
CAPTION_MAX = 1000  # batas Telegram 1024

FINANCE_HEADER = [
    "id", "tanggal", "jenis", "kategori", "deskripsi", "nominal", "jenis_pemasukan",
    "alokasi_tambahan", "siklus_mulai", "dicatat_wib", "dihapus_wib",
]
TASK_HEADER = [
    "id", "judul", "status", "prioritas", "tanggal", "jam_wib", "berulang", "seri_id", "dibuat_wib", "selesai_wib",
]
JOB_HEADER = [
    "id", "sumber", "judul", "perusahaan", "lokasi", "mode", "gaji", "skor", "status", "tahap",
    "alasan_filter", "tanggal_posting", "ditemukan_wib", "url",
]

# --- pengenal perintah ------------------------------------------------------------

_VERBS = {"ekspor", "export", "unduh", "download"}
_MODULES = {
    "finance": {"keuangan", "transaksi", "pengeluaran", "pemasukan", "uang"},
    "tasks": {"tugas", "todo", "to-do", "jadwal"},
    "jobs": {"lowongan", "kerja", "lamaran"},
}
_FILLER = {
    "csv", "tolong", "dong", "ya", "deh", "aja", "saja", "data", "file", "yang", "dengan", "plus", "sama",
    "termasuk", "juga", "dihapus", "terhapus", "tanpa", "tidak", "nggak", "gak", "ke", "siklus", "ini", "lalu",
    "semua", "seluruh", "kemarin",
}
_MAX_WORDS = 9


@dataclass(frozen=True)
class ExportRequest:
    module: str  # finance | tasks | jobs
    scope: str = "cycle"  # cycle | last_cycle | all (hanya keuangan)
    include_deleted: bool = False


@dataclass
class ExportFile:
    filename: str
    data: bytes
    rows: int
    caption: str
    truncated: bool = False


def parse_export_command(text: str | None) -> ExportRequest | None:
    """Pesan pendek 'ekspor csv [keuangan|tugas|lowongan] [siklus ini|siklus lalu|semua] [termasuk dihapus]'."""
    if not text:
        return None
    words = re.findall(r"[a-z0-9-]+", text.lower())
    if not words or len(words) > _MAX_WORDS:
        return None
    if any(w.isdigit() for w in words):
        return None
    known_modules = {w for group in _MODULES.values() for w in group}
    if any(w not in _VERBS | _FILLER | known_modules for w in words):
        return None
    start = 1 if words[0] == "tolong" else 0
    if len(words) <= start or words[start] not in _VERBS or "csv" not in words:
        return None
    modules = {name for name, group in _MODULES.items() if group & set(words)}
    if len(modules) > 1:
        return None
    module = next(iter(modules), "finance")
    scope = "cycle"
    if "siklus" in words and "lalu" in words:
        scope = "last_cycle"
    elif {"semua", "seluruh"} & set(words):
        scope = "all"
    negated = bool({"tanpa", "tidak", "nggak", "gak"} & set(words))
    include_deleted = bool({"dihapus", "terhapus"} & set(words)) and not negated
    return ExportRequest(module, scope, include_deleted)


# --- CSV --------------------------------------------------------------------------

_FORMULA_START = ("=", "+", "-", "@", "\t", "\r")


def csv_safe(value: Any) -> str:
    """Teks bebas dari pengguna/pihak ketiga: awalan ' bila bisa dibaca spreadsheet sebagai rumus."""
    text = "" if value is None else str(value)
    return "'" + text if text.startswith(_FORMULA_START) else text


def _wib_stamp(value: datetime | None) -> str:
    if value is None:
        return ""
    return value.astimezone(WIB).strftime("%Y-%m-%d %H:%M:%S")


def _iso(value: date | None) -> str:
    return value.isoformat() if value else ""


def _to_bytes(header: list[str], rows: list[list[Any]]) -> bytes:
    buf = io.StringIO()
    writer = csv.writer(buf, delimiter=DELIMITER, lineterminator="\r\n")
    writer.writerow(header)
    writer.writerows(rows)
    return buf.getvalue().encode("utf-8-sig")


def _clip(caption: str) -> str:
    return caption if len(caption) <= CAPTION_MAX else caption[: CAPTION_MAX - 1] + "…"


# --- pembuat per modul ------------------------------------------------------------


def build_export(s: Session, req: ExportRequest, now: datetime) -> ExportFile | str:
    """ExportFile, atau teks penjelasan bila tidak ada yang bisa diekspor."""
    if req.module == "tasks":
        return _tasks(s, req, now)
    if req.module == "jobs":
        return _jobs(s, now)
    return _finance(s, req, now)


def _finance(s: Session, req: ExportRequest, now: datetime) -> ExportFile | str:
    from app.finance.service import current_cycle, last_closed_cycle  # impor lambat: service memuat banyak modul

    today = today_wib(now)
    scope, note = req.scope, ""
    lo: date | None = None
    hi: date | None = None
    if scope == "last_cycle":
        cyc = last_closed_cycle(s)
        if cyc is None:
            return "Belum ada siklus yang sudah selesai, jadi belum ada yang bisa diekspor."
        lo, hi = cyc.start_date, cyc.end_date
        label = f"siklus lalu ({tgl(lo, False)} – {tgl(hi, False)})"
        slug = "siklus-lalu"
    elif scope == "cycle":
        cyc = current_cycle(s)
        if cyc is None:
            scope, note = "all", "Belum ada siklus berjalan, jadi yang diekspor semua transaksi. "
        else:
            lo = cyc.start_date
            label = f"siklus ini (mulai {tgl(lo, False)})"
            slug = "siklus-ini"
    if scope == "all":
        label, slug = "semua", "semua"

    cycles = list(s.scalars(select(BudgetCycle).order_by(BudgetCycle.start_date)))
    starts = [c.start_date for c in cycles]

    def cycle_start(d: date) -> str:
        i = bisect_right(starts, d) - 1
        if i >= 0 and (cycles[i].end_date is None or d <= cycles[i].end_date):
            return starts[i].isoformat()
        return ""

    query = (
        select(Transaction, Category.name)
        .outerjoin(Category, Transaction.category_id == Category.id)
        .order_by(Transaction.tx_date, Transaction.id)
        .limit(MAX_ROWS + 1)
    )
    if lo is not None:
        query = query.where(Transaction.tx_date >= lo)
    if hi is not None:
        query = query.where(Transaction.tx_date <= hi)
    if not req.include_deleted:
        query = query.where(Transaction.deleted_at.is_(None))
    found = list(s.execute(query).all())
    truncated = len(found) > MAX_ROWS
    found = found[:MAX_ROWS]
    if not found:
        return f"Belum ada transaksi untuk diekspor ({label})."

    rows: list[list[Any]] = []
    spent = earned = 0
    for tx, cat_name in found:
        if tx.deleted_at is None:
            if tx.type == "expense":
                spent += int(tx.amount)
            elif tx.type == "income":
                earned += int(tx.amount)
        rows.append([
            tx.id, tx.tx_date.isoformat(), tx.type, csv_safe(cat_name), csv_safe(tx.description), int(tx.amount),
            tx.income_kind or "", tx.extra_alloc or "", cycle_start(tx.tx_date), _wib_stamp(tx.created_at),
            _wib_stamp(tx.deleted_at),
        ])
    first, last = found[0][0].tx_date, found[-1][0].tx_date
    caption = (
        f"{note}Transaksi {label}: {len(rows)} baris, {tgl(first, False)} – {tgl(last, False)}.\n"
        f"Pengeluaran {rp(spent)} (semua kategori, termasuk kos & tabungan), pemasukan {rp(earned)}."
        f"{' Transaksi yang dihapus ikut disertakan (kolom dihapus_wib).' if req.include_deleted else ''}"
        f"{f' Dipotong di {MAX_ROWS} baris.' if truncated else ''}"
    )
    return ExportFile(f"transaksi_{slug}_{today:%Y%m%d}.csv", _to_bytes(FINANCE_HEADER, rows), len(rows),
                      _clip(caption), truncated)


def _tasks(s: Session, req: ExportRequest, now: datetime) -> ExportFile | str:
    query = select(Task).order_by(Task.due_date.asc().nulls_last(), Task.id).limit(MAX_ROWS + 1)
    if not req.include_deleted:
        query = query.where(Task.status != "cancelled")
    found = list(s.scalars(query))
    truncated = len(found) > MAX_ROWS
    found = found[:MAX_ROWS]
    if not found:
        return "Belum ada tugas untuk diekspor."
    rows = [
        [
            t.id, csv_safe(t.title), t.status, t.priority, _iso(t.due_date),
            t.due_at.astimezone(WIB).strftime("%H:%M") if t.due_at else "", t.recurrence or "",
            t.series_id or "", _wib_stamp(t.created_at), _wib_stamp(t.completed_at),
        ]
        for t in found
    ]
    n_open = sum(1 for t in found if t.status == "open")
    n_done = sum(1 for t in found if t.status == "done")
    caption = (
        f"Tugas: {len(rows)} baris (belum selesai {n_open}, selesai {n_done})."
        f"{' Tugas yang dihapus ikut disertakan (status cancelled).' if req.include_deleted else ''}"
        f"{f' Dipotong di {MAX_ROWS} baris.' if truncated else ''}"
    )
    return ExportFile(f"tugas_{today_wib(now):%Y%m%d}.csv", _to_bytes(TASK_HEADER, rows), len(rows),
                      _clip(caption), truncated)


def _jobs(s: Session, now: datetime) -> ExportFile | str:
    found = list(s.scalars(select(JobListing).order_by(JobListing.id).limit(MAX_ROWS + 1)))
    truncated = len(found) > MAX_ROWS
    found = found[:MAX_ROWS]
    if not found:
        return "Belum ada lowongan untuk diekspor."
    rows = [
        [
            j.id, csv_safe(j.source), csv_safe(j.title), csv_safe(j.company), csv_safe(j.location),
            j.work_mode or "", csv_safe(j.salary), j.match_score if j.match_score is not None else "",
            j.status, j.stage, csv_safe(j.filter_reason), _iso(j.posted_at or j.email_date),
            _wib_stamp(j.found_at), csv_safe(clean_url(j.url) or j.url or ""),
        ]
        for j in found
    ]
    n_scored = sum(1 for j in found if j.stage == "scored")
    caption = (
        f"Lowongan: {len(rows)} baris (dinilai {n_scored}, ditolak filter {sum(1 for j in found if j.stage == 'filtered')}). "
        "Berisi tautan, bukan isi email."
        f"{f' Dipotong di {MAX_ROWS} baris.' if truncated else ''}"
    )
    return ExportFile(f"lowongan_{today_wib(now):%Y%m%d}.csv", _to_bytes(JOB_HEADER, rows), len(rows),
                      _clip(caption), truncated)


# --- titik masuk dari handler -------------------------------------------------------


def run_export(
    session_factory: Callable[[], Session] | sessionmaker[Session],
    adapter: MessagingAdapter,
    chat_id: str,
    req: ExportRequest,
    now: datetime,
) -> tuple[str, str]:
    """Bangun CSV (baca saja), kirim sebagai dokumen. Mengembalikan (intent, balasan teks)."""
    with session_factory() as s:
        result = build_export(s, req, now)
    if isinstance(result, str):
        return "export_csv", result
    adapter.send_document(chat_id, result.filename, result.data, result.caption)
    return "export_csv", (
        f"📎 {result.filename} terkirim ({result.rows} baris). "
        "Pemisah titik koma (;), buka di Excel/Sheets/Power BI."
    )
