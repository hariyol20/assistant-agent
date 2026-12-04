"""Sprint 4: outbound_queue untuk pesan proaktif dari /internal/tick.

Dasar: HANDOFF bagian 4 (outbound_queue v0.4). Tambahan Sprint 4:
- dedup_key (unik): satu kejadian = satu baris, mis. "morning:2026-12-04",
  "reminder:12:2026-12-04T03:00:00+00:00". Producer memakai INSERT ... ON CONFLICT DO NOTHING,
  jadi tick ganda / jitter / tick terlewat tidak membuat kiriman ganda.
- due_at: kapan boleh dikirim. important: boleh menembus jam tenang.
- ref_id: rujukan (mis. id tugas untuk pengingat; dicek ulang saat dikirim).
- status: pending | sending | sent | expired | merged (digabung ke ringkasan pagi, lihat merged_into).

Revision ID: 0005_sprint4
Revises: 0004_sprint3
Create Date: 2026-12-03
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0005_sprint4"
down_revision: str | None = "0004_sprint3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "outbound_queue",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("dedup_key", sa.Text(), nullable=False),
        sa.Column("due_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True)),
        sa.Column("important", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("ref_id", sa.BigInteger()),
        sa.Column("status", sa.Text(), server_default="pending", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("sent_at", sa.DateTime(timezone=True)),
        sa.Column("merged_into", sa.BigInteger()),
        sa.CheckConstraint(
            "status in ('pending', 'sending', 'sent', 'expired', 'merged')", name="outbound_queue_status_valid"
        ),
        sa.PrimaryKeyConstraint("id", name="outbound_queue_pkey"),
        sa.UniqueConstraint("dedup_key", name="outbound_queue_dedup_key_key"),
    )
    op.create_index("ix_outbound_queue_status_due", "outbound_queue", ["status", "due_at"])


def downgrade() -> None:
    op.drop_index("ix_outbound_queue_status_due", table_name="outbound_queue")
    op.drop_table("outbound_queue")
