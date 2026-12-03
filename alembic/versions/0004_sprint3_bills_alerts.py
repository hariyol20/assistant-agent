"""Sprint 3: tagihan rutin (recurring_bills + bill_payments) dan status peringatan anggaran
(budget_alerts).

Dasar: PRD v0.3 bagian 11 (recurring_bills) dan HANDOFF bagian 3-4 (Kos Rp1.550.000 tiap tgl 20,
pengingat H-3). Tambahan Sprint 3:
- bill_payments: transaksi yang melunasi satu kejadian tagihan (due_date). Lunas = jumlah
  transaksi hidup >= nominal tagihan. Baris dihapus saat di-undo.
- budget_alerts: peringatan yang sudah dikirim per siklus per kategori per level
  ('pace' | '80' | '100'), agar tidak diulang terus. Baris dihapus saat di-undo.

Revision ID: 0004_sprint3
Revises: 0003_sprint2
Create Date: 2026-12-03
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004_sprint3"
down_revision: str | None = "0003_sprint2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Salinan literal app/finance/seed.py DEFAULT_BILLS (nama, nominal, kategori, tanggal, H-).
BILLS = [("Kos", 1_550_000, "Kos & Tempat Tinggal", 20, 3)]


def upgrade() -> None:
    op.create_table(
        "recurring_bills",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("amount", sa.Numeric(), nullable=False),
        sa.Column("category_id", sa.Integer()),
        sa.Column("day_of_month", sa.Integer(), nullable=False),
        sa.Column("remind_days_before", sa.Integer(), server_default="3", nullable=False),
        sa.Column("active", sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.CheckConstraint("day_of_month between 1 and 31", name="recurring_bills_day_valid"),
        sa.ForeignKeyConstraint(["category_id"], ["categories.id"], name="recurring_bills_category_id_fkey"),
        sa.PrimaryKeyConstraint("id", name="recurring_bills_pkey"),
    )
    op.create_table(
        "bill_payments",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("bill_id", sa.Integer(), nullable=False),
        sa.Column("due_date", sa.Date(), nullable=False),
        sa.Column("transaction_id", sa.BigInteger(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["bill_id"], ["recurring_bills.id"], name="bill_payments_bill_id_fkey"),
        sa.ForeignKeyConstraint(["transaction_id"], ["transactions.id"], name="bill_payments_transaction_id_fkey"),
        sa.PrimaryKeyConstraint("id", name="bill_payments_pkey"),
        sa.UniqueConstraint("transaction_id", name="bill_payments_transaction_id_key"),
    )
    op.create_index("ix_bill_payments_bill_due", "bill_payments", ["bill_id", "due_date"])
    op.create_table(
        "budget_alerts",
        sa.Column("cycle_id", sa.Integer(), nullable=False),
        sa.Column("category_id", sa.Integer(), nullable=False),
        sa.Column("level", sa.Text(), nullable=False),
        sa.Column("source_msg_id", sa.Text()),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("level in ('pace', '80', '100')", name="budget_alerts_level_valid"),
        sa.ForeignKeyConstraint(["cycle_id"], ["budget_cycles.id"], name="budget_alerts_cycle_id_fkey"),
        sa.ForeignKeyConstraint(["category_id"], ["categories.id"], name="budget_alerts_category_id_fkey"),
        sa.PrimaryKeyConstraint("cycle_id", "category_id", "level", name="budget_alerts_pkey"),
    )
    for name, amount, category, day, before in BILLS:
        op.execute(
            sa.text(
                "insert into recurring_bills (name, amount, category_id, day_of_month, remind_days_before) "
                "select :name, :amount, id, :day, :before from categories where name = :category"
            ).bindparams(name=name, amount=amount, day=day, before=before, category=category)
        )


def downgrade() -> None:
    op.drop_table("budget_alerts")
    op.drop_index("ix_bill_payments_bill_due", table_name="bill_payments")
    op.drop_table("bill_payments")
    op.drop_table("recurring_bills")
