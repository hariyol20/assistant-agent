"""Sprint 1: keuangan (categories, budget_cycles, cycle_budgets, transactions,
settings, action_log) + data awal kategori/settings.

Dasar: PRD v0.3 bagian 11, dengan perubahan v0.4 dari HANDOFF bagian 3-4
(action_log, cycle_budgets, income_kind/extra_alloc, kategori Listrik, angka
anggaran baru, quiet_hours 22:00-03:00). Tambahan Sprint 1: kolom
categories.in_daily_allowance dan settings base_income/big_amount_threshold.

Revision ID: 0002_sprint1
Revises: 0001_sprint0
Create Date: 2026-12-03
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0002_sprint1"
down_revision: str | None = "0001_sprint0"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Salinan literal app/finance/seed.py (migrasi tidak mengimpor kode aplikasi).
CATEGORIES = [
    ("Kos & Tempat Tinggal", 1_550_000, "fixed", False),
    ("Makan & Minum", 1_500_000, "variable", True),
    ("Tabungan", 1_800_000, "saving", False),
    ("Kebutuhan Harian", 220_000, "variable", True),
    ("Transport", 130_000, "variable", True),
    ("Pulsa & Internet", 100_000, "variable", True),
    ("Hiburan & Sosial", 80_000, "variable", True),
    ("Kesehatan", 40_000, "variable", True),
    ("Karier & Belajar", 40_000, "variable", True),
    ("Cadangan", 119_000, "variable", False),
    ("Listrik", 150_000, "variable", False),
]
SETTINGS = {
    "expected_cycle_day": "17",
    "summary_time": "05:00",
    "quiet_hours": "22:00-03:00",
    "timezone": "Asia/Jakarta",
    "last_user_msg_at": "",
    "base_income": "5729000",
    "big_amount_threshold": "5000000",
}


def upgrade() -> None:
    categories = op.create_table(
        "categories",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("monthly_budget", sa.Numeric(), server_default="0", nullable=False),
        sa.Column("kind", sa.Text(), server_default="variable", nullable=False),
        sa.Column("in_daily_allowance", sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.PrimaryKeyConstraint("id", name="categories_pkey"),
        sa.UniqueConstraint("name", name="categories_name_key"),
    )
    op.create_table(
        "budget_cycles",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("end_date", sa.Date()),
        sa.Column("income_amount", sa.Numeric(), server_default="5729000"),
        sa.Column("savings_target_min", sa.Numeric(), server_default="1800000"),
        sa.Column("savings_target_ideal", sa.Numeric(), server_default="2000000"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id", name="budget_cycles_pkey"),
    )
    # Paling banyak satu siklus berjalan (end_date null).
    op.create_index(
        "ux_budget_cycles_open",
        "budget_cycles",
        [sa.text("(end_date IS NULL)")],
        unique=True,
        postgresql_where=sa.text("end_date IS NULL"),
    )
    op.create_table(
        "cycle_budgets",
        sa.Column("cycle_id", sa.Integer(), nullable=False),
        sa.Column("category_id", sa.Integer(), nullable=False),
        sa.Column("amount", sa.Numeric(), nullable=False),
        sa.ForeignKeyConstraint(["cycle_id"], ["budget_cycles.id"], name="cycle_budgets_cycle_id_fkey"),
        sa.ForeignKeyConstraint(["category_id"], ["categories.id"], name="cycle_budgets_category_id_fkey"),
        sa.PrimaryKeyConstraint("cycle_id", "category_id", name="cycle_budgets_pkey"),
    )
    op.create_table(
        "transactions",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("type", sa.Text(), server_default="expense", nullable=False),
        sa.Column("amount", sa.Numeric(), nullable=False),
        sa.Column("category_id", sa.Integer()),
        sa.Column("description", sa.Text()),
        sa.Column("tx_date", sa.Date(), nullable=False),
        sa.Column("payment_method", sa.Text()),
        sa.Column("source_msg_id", sa.Text()),
        sa.Column("income_kind", sa.Text()),
        sa.Column("extra_alloc", sa.Text()),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint("amount > 0", name="transactions_amount_positive"),
        sa.CheckConstraint("type in ('expense', 'income')", name="transactions_type_valid"),
        sa.ForeignKeyConstraint(["category_id"], ["categories.id"], name="transactions_category_id_fkey"),
        sa.PrimaryKeyConstraint("id", name="transactions_pkey"),
    )
    op.create_index(
        "ix_transactions_tx_date_live",
        "transactions",
        ["tx_date"],
        postgresql_where=sa.text("deleted_at IS NULL"),
    )
    settings = op.create_table(
        "settings",
        sa.Column("key", sa.Text(), nullable=False),
        sa.Column("value", sa.Text()),
        sa.PrimaryKeyConstraint("key", name="settings_pkey"),
    )
    op.create_table(
        "action_log",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("entity", sa.Text(), nullable=False),
        sa.Column("entity_id", sa.BigInteger()),
        sa.Column("action", sa.Text(), nullable=False),
        sa.Column("before_json", postgresql.JSONB()),
        sa.Column("after_json", postgresql.JSONB()),
        sa.Column("source_msg_id", sa.Text()),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("undone_at", sa.DateTime(timezone=True)),
        sa.PrimaryKeyConstraint("id", name="action_log_pkey"),
    )
    op.create_index(
        "ix_action_log_not_undone",
        "action_log",
        ["id"],
        postgresql_where=sa.text("undone_at IS NULL"),
    )

    op.bulk_insert(
        categories,
        [
            {"name": n, "monthly_budget": b, "kind": k, "in_daily_allowance": d}
            for n, b, k, d in CATEGORIES
        ],
    )
    op.bulk_insert(settings, [{"key": k, "value": v} for k, v in SETTINGS.items()])


def downgrade() -> None:
    op.drop_index("ix_action_log_not_undone", table_name="action_log")
    op.drop_table("action_log")
    op.drop_table("settings")
    op.drop_index("ix_transactions_tx_date_live", table_name="transactions")
    op.drop_table("transactions")
    op.drop_table("cycle_budgets")
    op.drop_index("ux_budget_cycles_open", table_name="budget_cycles")
    op.drop_table("budget_cycles")
    op.drop_table("categories")
