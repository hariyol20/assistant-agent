"""Sprint 2: tabel tasks (to-do & jadwal).

Dasar: PRD v0.3 bagian 11, ditambah kolom v0.4 dari HANDOFF bagian 4
(`series_id`: tugas berulang = satu baris per kejadian; series_id = id kejadian
pertama). Tambahan Sprint 2: `source_msg_id` (pesan asal) dan check constraint
status/prioritas. Hapus tugas = status 'cancelled' (soft delete, bisa di-undo).

Revision ID: 0003_sprint2
Revises: 0002_sprint1
Create Date: 2026-12-03
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003_sprint2"
down_revision: str | None = "0002_sprint1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "tasks",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("notes", sa.Text()),
        sa.Column("due_at", sa.DateTime(timezone=True)),  # null = tanpa jam
        sa.Column("due_date", sa.Date()),  # tanggal WIB (juga diisi bila ada jam); null = tanpa tanggal
        sa.Column("priority", sa.SmallInteger(), server_default="2", nullable=False),  # 1 tinggi, 2 sedang, 3 rendah
        sa.Column("status", sa.Text(), server_default="open", nullable=False),  # open | done | cancelled
        sa.Column("recurrence", sa.Text()),  # null | daily | weekly:mon | monthly:1
        sa.Column("remind_before_min", sa.Integer(), server_default="60"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True)),
        sa.Column("series_id", sa.BigInteger()),
        sa.Column("source_msg_id", sa.Text()),
        sa.CheckConstraint("status in ('open', 'done', 'cancelled')", name="tasks_status_valid"),
        sa.CheckConstraint("priority between 1 and 3", name="tasks_priority_valid"),
        sa.PrimaryKeyConstraint("id", name="tasks_pkey"),
    )
    op.create_index(
        "ix_tasks_due_date_live",
        "tasks",
        ["due_date"],
        postgresql_where=sa.text("status <> 'cancelled'"),
    )
    op.create_index("ix_tasks_series_id", "tasks", ["series_id"], postgresql_where=sa.text("series_id IS NOT NULL"))


def downgrade() -> None:
    op.drop_index("ix_tasks_series_id", table_name="tasks")
    op.drop_index("ix_tasks_due_date_live", table_name="tasks")
    op.drop_table("tasks")
