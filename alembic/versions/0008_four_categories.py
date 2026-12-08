"""Anggaran disederhanakan jadi 4 pos (keputusan pengguna 8 Des 2026, HANDOFF 3b).

Kos 1.550.000 | Makan & Minum 1.500.000 | Tabungan 2.000.000 | Lain-lain 679.000.
Semua kategori lama selain tiga yang pertama digabung ke Lain-lain (transaksi, snapshot
anggaran siklus, dan catatan undo ikut dipindahkan).

Revision ID: 0008_four_categories
Revises: 0007_web
Create Date: 2026-12-08
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0008_four_categories"
down_revision: str | None = "0007_web"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Salinan literal app/finance/seed.py (migrasi tidak mengimpor kode aplikasi).
CATEGORIES = [
    ("Kos & Tempat Tinggal", 1_550_000, "fixed", False),
    ("Makan & Minum", 1_500_000, "variable", True),
    ("Tabungan", 2_000_000, "saving", False),
    ("Lain-lain", 679_000, "variable", True),
]
KEEP = "('Kos & Tempat Tinggal', 'Makan & Minum', 'Tabungan', 'Lain-lain')"
# Kategori lama (0002), untuk downgrade.
OLD = [
    ("Kebutuhan Harian", 220_000, True), ("Transport", 130_000, True), ("Pulsa & Internet", 100_000, True),
    ("Hiburan & Sosial", 80_000, True), ("Kesehatan", 40_000, True), ("Karier & Belajar", 40_000, True),
    ("Cadangan", 119_000, False), ("Listrik", 150_000, False),
]


def upgrade() -> None:
    for name, budget, kind, daily in CATEGORIES:
        op.execute(sa.text(
            "INSERT INTO categories (name, monthly_budget, kind, in_daily_allowance) "
            "VALUES (:n, :b, :k, :d) ON CONFLICT (name) DO UPDATE SET monthly_budget = :b, kind = :k, "
            "in_daily_allowance = :d"
        ).bindparams(n=name, b=budget, k=kind, d=daily))
    lain = "(SELECT id FROM categories WHERE name = 'Lain-lain')"
    old = f"(SELECT id FROM categories WHERE name NOT IN {KEEP})"

    # Snapshot siklus: jumlahkan anggaran kategori lama ke Lain-lain.
    op.execute(f"""
        INSERT INTO cycle_budgets (cycle_id, category_id, amount)
        SELECT cycle_id, {lain}, SUM(amount) FROM cycle_budgets WHERE category_id IN {old} GROUP BY cycle_id
        ON CONFLICT (cycle_id, category_id) DO UPDATE SET amount = cycle_budgets.amount + EXCLUDED.amount
    """)
    op.execute(f"DELETE FROM cycle_budgets WHERE category_id IN {old}")
    op.execute(f"DELETE FROM budget_alerts WHERE category_id IN {old}")
    op.execute(f"UPDATE transactions SET category_id = {lain} WHERE category_id IN {old}")
    op.execute(f"UPDATE recurring_bills SET category_id = {lain} WHERE category_id IN {old}")
    # Undo lama tidak boleh menunjuk kategori yang sudah dihapus.
    for column in ("before_json", "after_json"):
        op.execute(f"""
            UPDATE action_log SET {column} = jsonb_set({column}, '{{category_id}}', to_jsonb({lain}))
            WHERE entity = 'transaction' AND ({column} ->> 'category_id')::int IN {old}
        """)
    op.execute("UPDATE action_log SET undone_at = now() "
               "WHERE entity IN ('category', 'cycle_budget', 'budget_alert') AND undone_at IS NULL")
    op.execute(f"DELETE FROM categories WHERE name NOT IN {KEEP}")
    for column in ("savings_target_min", "savings_target_ideal"):
        op.alter_column("budget_cycles", column, server_default="2000000")


def downgrade() -> None:
    op.alter_column("budget_cycles", "savings_target_min", server_default="1800000")
    op.alter_column("budget_cycles", "savings_target_ideal", server_default="2000000")
    for name, budget, daily in OLD:
        op.execute(sa.text(
            "INSERT INTO categories (name, monthly_budget, kind, in_daily_allowance) "
            "VALUES (:n, :b, 'variable', :d) ON CONFLICT (name) DO NOTHING"
        ).bindparams(n=name, b=budget, d=daily))
    op.execute("UPDATE categories SET monthly_budget = 1800000 WHERE name = 'Tabungan'")
    # Transaksi yang sudah digabung tetap di Lain-lain (asal kategorinya tidak disimpan).
