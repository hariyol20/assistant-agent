"""Data awal keuangan (HANDOFF bagian 3-4, direvisi 3b). Migrasi 0008 (kategori), 0002
(settings), dan 0004 (tagihan) memuat salinan literalnya; tests/test_seed.py menjaganya sama."""

from sqlalchemy import insert
from sqlalchemy.orm import Session

# (nama, anggaran per siklus, kind, masuk jatah harian?)
# Empat pos (keputusan pengguna 8 Des 2026, HANDOFF bagian 3b): selain Kos, Makan, dan
# Tabungan semuanya Lain-lain. Total = 5.729.000. Jatah harian: Makan + Lain-lain = 2.179.000.
DEFAULT_CATEGORIES: list[tuple[str, int, str, bool]] = [
    ("Kos & Tempat Tinggal", 1_550_000, "fixed", False),
    ("Makan & Minum", 1_500_000, "variable", True),
    ("Tabungan", 2_000_000, "saving", False),
    ("Lain-lain", 679_000, "variable", True),
]

DEFAULT_SETTINGS: dict[str, str] = {
    "expected_cycle_day": "17",
    "summary_time": "05:00",
    "quiet_hours": "22:00-03:00",
    "timezone": "Asia/Jakarta",
    "last_user_msg_at": "",
    "base_income": "5729000",
    "big_amount_threshold": "5000000",
}


# Tagihan rutin (HANDOFF bagian 3): (nama, nominal, kategori, tanggal jatuh tempo, pengingat H-).
# Migrasi 0004 memuat salinan literalnya.
DEFAULT_BILLS: list[tuple[str, int, str, int, int]] = [
    ("Kos", 1_550_000, "Kos & Tempat Tinggal", 20, 3),
]


def seed_defaults(session: Session) -> None:
    """Isi kategori, settings, dan tagihan rutin bawaan (dipakai tes; produksi lewat migrasi)."""
    from sqlalchemy import select

    from app.models import Category, RecurringBill, Setting

    session.execute(
        insert(Category),
        [
            {"name": n, "monthly_budget": b, "kind": k, "in_daily_allowance": d}
            for n, b, k, d in DEFAULT_CATEGORIES
        ],
    )
    session.execute(insert(Setting), [{"key": k, "value": v} for k, v in DEFAULT_SETTINGS.items()])
    cat_ids = dict(session.execute(select(Category.name, Category.id)).tuples().all())
    session.execute(
        insert(RecurringBill),
        [
            {"name": n, "amount": a, "category_id": cat_ids.get(c), "day_of_month": d, "remind_days_before": r}
            for n, a, c, d, r in DEFAULT_BILLS
        ],
    )
