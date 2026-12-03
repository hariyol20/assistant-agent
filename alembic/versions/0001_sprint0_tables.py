"""Sprint 0: message_log, tick_log, error_log

Revision ID: 0001_sprint0
Revises:
Create Date: 2026-12-03
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0001_sprint0"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "message_log",
        sa.Column("channel", sa.Text(), nullable=False),
        sa.Column("msg_id", sa.Text(), nullable=False),  # Telegram: update_id
        sa.Column("direction", sa.Text(), nullable=False),  # in | out
        sa.Column("body", sa.Text()),
        sa.Column("intent", sa.Text()),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("channel", "msg_id", name="message_log_pkey"),
    )
    op.create_table(
        "tick_log",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("duration_ms", sa.Integer()),
        sa.PrimaryKeyConstraint("id", name="tick_log_pkey"),
    )
    op.create_table(
        "error_log",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("where_", sa.Text()),
        sa.Column("message", sa.Text()),
        sa.Column("detail_json", postgresql.JSONB()),
        sa.PrimaryKeyConstraint("id", name="error_log_pkey"),
    )
    op.create_index("ix_tick_log_started_at", "tick_log", ["started_at"])
    op.create_index("ix_error_log_created_at", "error_log", ["created_at"])


def downgrade() -> None:
    op.drop_index("ix_error_log_created_at", table_name="error_log")
    op.drop_index("ix_tick_log_started_at", table_name="tick_log")
    op.drop_table("error_log")
    op.drop_table("tick_log")
    op.drop_table("message_log")
