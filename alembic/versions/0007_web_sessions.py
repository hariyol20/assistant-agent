"""K-09 fase B1: sesi dashboard web.

- web_sessions: tautan masuk sekali pakai (kind 'link', dari bot) dan sesi perangkat (kind 'session').
  Hanya hash SHA-256 token yang disimpan, tidak pernah tokennya.
- web_login_attempts: percobaan sandi yang GAGAL (kunci sementara setelah terlalu banyak).

Aditif: tidak mengubah tabel yang sudah ada.

Revision ID: 0007_web
Revises: 0006_sprint5
Create Date: 2026-12-07
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0007_web"
down_revision: str | None = "0006_sprint5"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "web_sessions",
        sa.Column("id_hash", sa.Text(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(timezone=True)),
        sa.Column("user_agent", sa.Text()),
        sa.Column("revoked_at", sa.DateTime(timezone=True)),
        sa.PrimaryKeyConstraint("id_hash"),
        sa.CheckConstraint("kind in ('link', 'session')", name="web_sessions_kind_valid"),
    )
    op.create_table(
        "web_login_attempts",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("ip_hash", sa.Text()),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_web_login_attempts_created_at", "web_login_attempts", ["created_at"])


def downgrade() -> None:
    op.drop_index("ix_web_login_attempts_created_at", table_name="web_login_attempts")
    op.drop_table("web_login_attempts")
    op.drop_table("web_sessions")
