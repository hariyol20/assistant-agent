"""Jenis transaksi 'loan' (pakai uang tabungan) dan 'repay' (bayar utang tabungan).

Hanya melonggarkan CHECK kolom transactions.type. Data lama tidak disentuh.

Revision ID: 0010_savings_loan
Revises: 0009_task_attachments
Create Date: 2026-12-17
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0010_savings_loan"
down_revision: str | None = "0009_task_attachments"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.drop_constraint("transactions_type_valid", "transactions", type_="check")
    op.create_check_constraint(
        "transactions_type_valid", "transactions", "type in ('expense', 'income', 'loan', 'repay')")


def downgrade() -> None:
    op.drop_constraint("transactions_type_valid", "transactions", type_="check")
    op.create_check_constraint("transactions_type_valid", "transactions", "type in ('expense', 'income')")
