"""Tugas bisa disematkan (kolom tasks.pinned_at): muncul di ringkasan pagi dan tinjauan malam sampai selesai.

Aditif: kolom baru boleh kosong.

Revision ID: 0011_task_pin
Revises: 0010_savings_loan
Create Date: 2026-12-21
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0011_task_pin"
down_revision: str | None = "0010_savings_loan"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("tasks", sa.Column("pinned_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("tasks", "pinned_at")
