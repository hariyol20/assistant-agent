"""Lampiran tugas (foto/berkas Telegram) di tabel task_attachments.

Hanya penanda file_id Telegram yang disimpan, bukan isi berkas. Aditif.

Revision ID: 0009_task_attachments
Revises: 0008_four_categories
Create Date: 2026-12-09
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0009_task_attachments"
down_revision: str | None = "0008_four_categories"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "task_attachments",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("task_id", sa.BigInteger(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("file_id", sa.Text(), nullable=False),
        sa.Column("file_name", sa.Text(), nullable=False),
        sa.Column("mime", sa.Text()),
        sa.Column("size", sa.Integer()),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("source_msg_id", sa.Text()),
        sa.ForeignKeyConstraint(["task_id"], ["tasks.id"], name="task_attachments_task_id_fkey", ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name="task_attachments_pkey"),
        sa.CheckConstraint("kind in ('photo', 'document')", name="task_attachments_kind_valid"),
    )
    op.create_index("ix_task_attachments_task_id", "task_attachments", ["task_id"])


def downgrade() -> None:
    op.drop_index("ix_task_attachments_task_id", table_name="task_attachments")
    op.drop_table("task_attachments")
