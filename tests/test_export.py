"""K-09 fase A: ekspor CSV lewat chat (keuangan, tugas, lowongan). Postgres dev."""

import csv
import io
import re
from datetime import UTC, date, datetime

import pytest
from sqlalchemy import func, select

import app.finance.export as export
from app.finance.export import ExportRequest, build_export, csv_safe, parse_export_command
from app.models import ActionLog, BudgetCycle, Category, JobListing, MessageLog, Task, Transaction

from .conftest import DEFAULT_NOW, post_update, tg_update

NOW = DEFAULT_NOW  # 17 Des 2026 10.00 WIB


def read_csv(data: bytes) -> list[list[str]]:
    assert data.startswith(b"\xef\xbb\xbf"), "harus UTF-8 dengan BOM"
    text = data.decode("utf-8-sig")
    assert "\r\n" in text
    return list(csv.reader(io.StringIO(text), delimiter=";"))


def cat_id(s, name: str) -> int:
    return s.scalar(select(Category.id).where(Category.name == name))


def seed_finance(session_factory) -> None:
    """Siklus lalu 17 Nov - 16 Des (tutup), siklus ini mulai 17 Des."""
    with session_factory() as s:
        s.add(BudgetCycle(start_date=date(2026, 11, 17), end_date=date(2026, 12, 16)))
        s.add(BudgetCycle(start_date=date(2026, 12, 17)))
        makan, trans, kos = cat_id(s, "Makan & Minum"), cat_id(s, "Lain-lain"), cat_id(s, "Kos & Tempat Tinggal")
        s.add_all([
            Transaction(type="expense", amount=25_000, category_id=makan, description="Makan siang",
                        tx_date=date(2026, 12, 16)),  # batas akhir siklus lalu
            Transaction(type="expense", amount=18_000, category_id=makan, description="Kopi; susu \"oat\"\nlatte",
                        tx_date=date(2026, 12, 17)),  # batas awal siklus ini
            Transaction(type="expense", amount=2_000, category_id=trans, description="=HYPERLINK(\"http://x\")",
                        tx_date=date(2026, 12, 17)),
            Transaction(type="expense", amount=1_550_000, category_id=kos, description="Kos Des",
                        tx_date=date(2026, 12, 17)),
            Transaction(type="income", amount=5_729_000, description="Kiriman", tx_date=date(2026, 12, 17),
                        income_kind="base"),
            Transaction(type="income", amount=200_000, description="Bonus", tx_date=date(2026, 12, 17),
                        income_kind="extra", extra_alloc="saving"),
            Transaction(type="expense", amount=9_999, category_id=makan, description="Salah catat",
                        tx_date=date(2026, 12, 17), deleted_at=NOW),
            Transaction(type="expense", amount=7_000, category_id=trans, description="Sebelum semua siklus",
                        tx_date=date(2026, 10, 1)),
        ])
        s.commit()


# --- pengenal perintah ------------------------------------------------------------

@pytest.mark.parametrize("text, module, scope, deleted", [
    ("ekspor csv", "finance", "cycle", False),
    ("Ekspor CSV!", "finance", "cycle", False),
    ("export csv", "finance", "cycle", False),
    ("tolong ekspor csv dong", "finance", "cycle", False),
    ("unduh csv keuangan", "finance", "cycle", False),
    ("ekspor csv siklus lalu", "finance", "last_cycle", False),
    ("ekspor csv siklus ini", "finance", "cycle", False),
    ("ekspor csv semua", "finance", "all", False),
    ("ekspor csv transaksi termasuk dihapus", "finance", "cycle", True),
    ("ekspor csv semua termasuk dihapus", "finance", "all", True),
    ("ekspor csv tanpa dihapus", "finance", "cycle", False),
    ("ekspor csv tugas", "tasks", "cycle", False),
    ("download csv to-do", "tasks", "cycle", False),
    ("ekspor csv lowongan", "jobs", "cycle", False),
])
def test_perintah_dikenali(text, module, scope, deleted):
    assert parse_export_command(text) == ExportRequest(module, scope, deleted)


@pytest.mark.parametrize("text", [
    None, "", "halo", "ekspor", "csv", "ekspor laporan ke bos besok", "ekspor laporan csv ke bos",
    "ekspor csv 2026", "ekspor csv tugas lowongan", "bikin csv", "kopi 25rb ekspor csv",
    "ekspor csv transaksi bulan november kemarin siang tadi pagi sebelum itu",
    "ekspor csv dan kirim ke bos",
])
def test_bukan_perintah(text):
    assert parse_export_command(text) is None


def test_csv_safe():
    assert csv_safe("=1+1") == "'=1+1"
    assert csv_safe("+62") == "'+62"
    assert csv_safe("-5") == "'-5"
    assert csv_safe("@x") == "'@x"
    assert csv_safe("\tx") == "'\tx"
    assert csv_safe("biasa") == "biasa"
    assert csv_safe(None) == "" and csv_safe("") == ""


# --- keuangan ---------------------------------------------------------------------

def test_keuangan_siklus_ini(session_factory):
    seed_finance(session_factory)
    with session_factory() as s:
        f = build_export(s, ExportRequest("finance"), NOW)
    assert f.filename == "transaksi_siklus-ini_20261217.csv"
    rows = read_csv(f.data)
    assert rows[0] == export.FINANCE_HEADER
    body = rows[1:]
    assert f.rows == len(body) == 5  # 17 Des; tanpa yang dihapus, tanpa siklus lalu
    assert [r[1] for r in body] == ["2026-12-17"] * 5
    assert {r[8] for r in body} == {"2026-12-17"}
    by_desc = {r[4]: r for r in body}
    assert by_desc["Kopi; susu \"oat\"\nlatte"][3] == "Makan & Minum"  # kutip/baris baru/titik koma selamat
    assert by_desc["Kopi; susu \"oat\"\nlatte"][5] == "18000"
    assert by_desc["'=HYPERLINK(\"http://x\")"][5] == "2000"  # injeksi dinetralkan
    assert (by_desc["Kiriman"][2], by_desc["Kiriman"][5], by_desc["Kiriman"][6]) == ("income", "5729000", "base")
    assert by_desc["Bonus"][6:8] == ["extra", "saving"]
    assert all(r[10] == "" for r in body)  # dihapus_wib kosong
    assert "Rp1.570.000" in f.caption  # 18.000 + 2.000 + 1.550.000
    assert "Rp5.929.000" in f.caption


def test_keuangan_siklus_lalu_batas_inklusif(session_factory):
    seed_finance(session_factory)
    with session_factory() as s:
        f = build_export(s, ExportRequest("finance", "last_cycle"), NOW)
    rows = read_csv(f.data)[1:]
    assert [(r[1], r[4]) for r in rows] == [("2026-12-16", "Makan siang")]
    assert rows[0][8] == "2026-11-17"
    assert f.filename.startswith("transaksi_siklus-lalu_")


def test_keuangan_semua_dan_di_luar_siklus(session_factory):
    seed_finance(session_factory)
    with session_factory() as s:
        f = build_export(s, ExportRequest("finance", "all"), NOW)
    rows = read_csv(f.data)[1:]
    assert len(rows) == 7  # 8 transaksi, 1 sudah dihapus
    old = [r for r in rows if r[4] == "Sebelum semua siklus"][0]
    assert old[8] == ""  # di luar semua siklus
    assert [r[1] for r in rows] == sorted(r[1] for r in rows)  # urut tanggal


def test_keuangan_termasuk_dihapus(session_factory):
    seed_finance(session_factory)
    with session_factory() as s:
        f = build_export(s, ExportRequest("finance", "cycle", include_deleted=True), NOW)
    rows = read_csv(f.data)[1:]
    assert len(rows) == 6
    gone = [r for r in rows if r[4] == "Salah catat"][0]
    assert gone[10].startswith("2026-12-17 10:00:00")  # dihapus_wib
    assert "Rp1.570.000" in f.caption  # yang dihapus tidak masuk total
    assert "dihapus ikut disertakan" in f.caption


def test_dicatat_wib(session_factory):
    seed_finance(session_factory)
    with session_factory() as s:
        tx = s.scalar(select(Transaction).where(Transaction.description == "Kos Des"))
        tx.created_at = datetime(2026, 12, 17, 3, 5, 9, tzinfo=UTC)  # 10.05.09 WIB
        s.commit()
        f = build_export(s, ExportRequest("finance"), NOW)
    row = [r for r in read_csv(f.data)[1:] if r[4] == "Kos Des"][0]
    assert row[9] == "2026-12-17 10:05:09"


def test_tanpa_siklus_berjalan_jatuh_ke_semua(session_factory):
    with session_factory() as s:
        s.add(Transaction(type="expense", amount=5_000, category_id=cat_id(s, "Lain-lain"), description="Ojek",
                          tx_date=date(2026, 12, 1)))
        s.commit()
        f = build_export(s, ExportRequest("finance"), NOW)
    assert "Belum ada siklus berjalan" in f.caption
    assert f.filename.startswith("transaksi_semua_")
    assert f.rows == 1


def test_kosong_dan_siklus_lalu_belum_ada(session_factory):
    with session_factory() as s:
        assert "Belum ada siklus yang sudah selesai" in build_export(s, ExportRequest("finance", "last_cycle"), NOW)
        assert "Belum ada transaksi" in build_export(s, ExportRequest("finance", "all"), NOW)
        assert build_export(s, ExportRequest("tasks"), NOW) == "Belum ada tugas untuk diekspor."
        assert build_export(s, ExportRequest("jobs"), NOW) == "Belum ada lowongan untuk diekspor."


def test_dipotong_di_batas_baris(session_factory, monkeypatch):
    seed_finance(session_factory)
    monkeypatch.setattr(export, "MAX_ROWS", 2)
    with session_factory() as s:
        f = build_export(s, ExportRequest("finance", "all"), NOW)
    assert f.truncated and f.rows == 2 and len(read_csv(f.data)) == 3
    assert "Dipotong di 2 baris" in f.caption


# --- tugas & lowongan -------------------------------------------------------------

def test_tugas(session_factory):
    with session_factory() as s:
        s.add_all([
            Task(title="=cmd|' /C calc'!A0", status="open", priority=1, due_date=date(2026, 12, 18),
                 due_at=datetime(2026, 12, 18, 7, 30, tzinfo=UTC), recurrence="weekly:mon", series_id=4),
            Task(title="Beli token listrik", status="done", priority=2, due_date=date(2026, 12, 17),
                 completed_at=datetime(2026, 12, 17, 5, 0, tzinfo=UTC)),
            Task(title="Tanpa tanggal", status="open", priority=3),
            Task(title="Dibatalkan", status="cancelled", priority=2, due_date=date(2026, 12, 19)),
        ])
        s.commit()
        f = build_export(s, ExportRequest("tasks"), NOW)
        with_cancelled = build_export(s, ExportRequest("tasks", include_deleted=True), NOW)
    rows = read_csv(f.data)
    assert rows[0] == export.TASK_HEADER
    assert [r[1] for r in rows[1:]] == ["Beli token listrik", "'=cmd|' /C calc'!A0", "Tanpa tanggal"]  # tanpa tanggal terakhir
    done, rec = rows[1], rows[2]
    assert done[2] == "done" and done[9] == "2026-12-17 12:00:00"
    assert rec[4:8] == ["2026-12-18", "14:30", "weekly:mon", "4"]  # 07.30 UTC = 14.30 WIB
    assert f.rows == 3 and "belum selesai 2, selesai 1" in f.caption
    assert with_cancelled.rows == 4 and "cancelled" in with_cancelled.caption


def test_lowongan(session_factory):
    with session_factory() as s:
        s.add_all([
            JobListing(source="email:linkedin", title="Data Analyst", company="PT Maju", location="Jakarta",
                       work_mode="hybrid", salary="Rp8.000.000", match_score=82, stage="scored", status="saved",
                       url="https://www.linkedin.com/jobs/view/123?trackingId=abc&utm_source=x",
                       posted_at=date(2026, 12, 15)),
            JobListing(source="remotive", title="Senior Data Scientist", company="Acme", stage="filtered",
                       filter_reason="senior", email_date=date(2026, 12, 16), url="https://remotive.com/job/1"),
            JobListing(source="email:glints", title="+Staf Data", stage="new", status="new"),
        ])
        s.commit()
        f = build_export(s, ExportRequest("jobs"), NOW)
    rows = read_csv(f.data)
    assert rows[0] == export.JOB_HEADER
    first = rows[1]
    assert first[2] == "Data Analyst" and first[7] == "82" and first[8] == "saved" and first[9] == "scored"
    assert first[11] == "2026-12-15"
    assert "trackingId" not in first[13] and "utm_source" not in first[13]  # tautan bersih
    assert rows[2][10] == "senior" and rows[2][11] == "2026-12-16"  # tanggal email bila posted_at kosong
    assert rows[3][2] == "'+Staf Data" and rows[3][7] == ""
    assert "dinilai 1, ditolak filter 1" in f.caption and "bukan isi email" in f.caption


# --- lewat webhook ----------------------------------------------------------------

def test_webhook_kirim_berkas(client, fake_tg, session_factory):
    seed_finance(session_factory)
    with session_factory() as s:
        before = s.scalar(select(func.count()).select_from(ActionLog))
    assert post_update(client, tg_update(1, "ekspor csv")).status_code == 200
    docs = fake_tg.docs()
    assert len(docs) == 1 and docs[0]["chat_id"] == "111"
    name = docs[0]["_filename"]  # tanggal = hari nyata (handler memakai jam sekarang)
    assert re.fullmatch(r"transaksi_siklus-ini_\d{8}\.csv", name)
    assert len(read_csv(docs[0]["_file"])) == 6
    assert "5 baris" in docs[0]["caption"]
    assert fake_tg.texts() == [
        f"📎 {name} terkirim (5 baris). Pemisah titik koma (;), buka di Excel/Sheets/Power BI."
    ]
    with session_factory() as s:
        assert s.get(MessageLog, ("telegram", "1")).intent == "export_csv"
        assert s.scalar(select(func.count()).select_from(ActionLog)) == before  # hanya baca: tanpa action_log


def test_webhook_tanpa_data_dibalas_teks(client, fake_tg):
    post_update(client, tg_update(1, "ekspor csv tugas"))
    assert fake_tg.docs() == []
    assert fake_tg.texts() == ["Belum ada tugas untuk diekspor."]


def test_webhook_non_pemilik_tidak_dapat_berkas(client, fake_tg, session_factory):
    seed_finance(session_factory)
    post_update(client, tg_update(1, "ekspor csv", sender=999))
    assert fake_tg.sent == []


def test_webhook_kalimat_todo_bukan_ekspor(client, fake_tg):
    post_update(client, tg_update(1, "ekspor laporan ke bos besok"))
    assert fake_tg.docs() == []


def test_webhook_error_kirim_berkas_dibalas_dan_dicatat(client, fake_tg, session_factory):
    from app.models import ErrorLog

    seed_finance(session_factory)
    fake_tg.queued.append((400, {"ok": False, "description": "Bad Request: chat not found"}))
    assert post_update(client, tg_update(1, "ekspor csv")).status_code == 200
    with session_factory() as s:
        assert s.scalars(select(ErrorLog.where_)).all() == ["agent"]
    assert "Waduh" in fake_tg.texts()[0]
