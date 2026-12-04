"""Sprint 5: modul pencari kerja (profil CV, lowongan, email Gmail, catatan pengambilan sumber).

Dasar: PRD v0.3 bagian 11 (job_profile, job_listings) + HANDOFF bagian 4 (url_normalized, dedup_key,
email_date). Perubahan:
- job_listings.url TIDAK unik (URL email alert penuh parameter tracking). Dedup lewat indeks unik
  parsial url_normalized dan dedup_key (lower(company|title|location)); insert memakai
  ON CONFLICT DO NOTHING, jadi lowongan yang sama dari sumber lain tidak masuk dua kali.
- stage: new (menunggu skor) | filtered (ditolak filter KODE, filter_reason) | scored.
- status (pilihan pengguna): new | saved | applied | interview | rejected | ignored.
- digest_date + digest_no: nomor di digest 08.00 ("simpan 2" merujuk digest terakhir).
- job_emails: email label "Lowongan" yang sudah diambil (message_id unik; isi dikosongkan setelah diproses).
- job_runs: kunci per pengambilan sumber (mis. "gmail:2026120408", "remotive:2026-12-04") agar
  tick ganda/jitter tidak memanggil API berulang.

Revision ID: 0006_sprint5
Revises: 0005_sprint4
Create Date: 2026-12-04
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0006_sprint5"
down_revision: str | None = "0005_sprint4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "job_profile",
        sa.Column("id", sa.Integer(), server_default="1", nullable=False),
        sa.Column("summary", sa.Text()),
        sa.Column("skills", JSONB()),
        sa.Column("target_roles", JSONB()),
        sa.Column("preferences", JSONB()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("id = 1", name="job_profile_single_row"),
        sa.PrimaryKeyConstraint("id", name="job_profile_pkey"),
    )
    op.create_table(
        "job_listings",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("source", sa.Text(), nullable=False),
        sa.Column("external_id", sa.Text()),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("company", sa.Text()),
        sa.Column("location", sa.Text()),
        sa.Column("work_mode", sa.Text()),
        sa.Column("job_type", sa.Text()),
        sa.Column("salary", sa.Text()),
        sa.Column("url", sa.Text()),
        sa.Column("url_normalized", sa.Text()),
        sa.Column("dedup_key", sa.Text()),
        sa.Column("posted_at", sa.Date()),
        sa.Column("email_date", sa.Date()),
        sa.Column("snippet", sa.Text()),
        sa.Column("stage", sa.Text(), server_default="new", nullable=False),
        sa.Column("filter_reason", sa.Text()),
        sa.Column("match_score", sa.Integer()),
        sa.Column("match_reason", sa.Text()),
        sa.Column("score_by", sa.Text()),
        sa.Column("score_attempts", sa.Integer(), server_default="0", nullable=False),
        sa.Column("status", sa.Text(), server_default="new", nullable=False),
        sa.Column("digest_date", sa.Date()),
        sa.Column("digest_no", sa.SmallInteger()),
        sa.Column("found_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("scored_at", sa.DateTime(timezone=True)),
        sa.Column("status_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint("stage in ('new', 'filtered', 'scored')", name="job_listings_stage_valid"),
        sa.CheckConstraint(
            "status in ('new', 'saved', 'applied', 'interview', 'rejected', 'ignored')",
            name="job_listings_status_valid",
        ),
        sa.PrimaryKeyConstraint("id", name="job_listings_pkey"),
    )
    op.create_index("ux_job_listings_url_normalized", "job_listings", ["url_normalized"], unique=True,
                    postgresql_where=sa.text("url_normalized is not null"))
    op.create_index("ux_job_listings_dedup_key", "job_listings", ["dedup_key"], unique=True,
                    postgresql_where=sa.text("dedup_key is not null"))
    op.create_index("ix_job_listings_stage", "job_listings", ["stage", "found_at"])
    op.create_index("ix_job_listings_digest", "job_listings", ["digest_date", "digest_no"])
    op.create_table(
        "job_emails",
        sa.Column("message_id", sa.Text(), nullable=False),
        sa.Column("sender", sa.Text()),
        sa.Column("subject", sa.Text()),
        sa.Column("received_at", sa.DateTime(timezone=True)),
        sa.Column("body", sa.Text()),
        sa.Column("links", JSONB()),
        sa.Column("status", sa.Text(), server_default="pending", nullable=False),
        sa.Column("attempts", sa.Integer(), server_default="0", nullable=False),
        sa.Column("n_found", sa.Integer()),
        sa.Column("last_error", sa.Text()),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("processed_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint("status in ('pending', 'done', 'error')", name="job_emails_status_valid"),
        sa.PrimaryKeyConstraint("message_id", name="job_emails_pkey"),
    )
    op.create_table(
        "job_runs",
        sa.Column("key", sa.Text(), nullable=False),
        sa.Column("ran_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("found", sa.Integer()),
        sa.Column("note", sa.Text()),
        sa.PrimaryKeyConstraint("key", name="job_runs_pkey"),
    )


def downgrade() -> None:
    op.drop_table("job_runs")
    op.drop_table("job_emails")
    op.drop_index("ix_job_listings_digest", table_name="job_listings")
    op.drop_index("ix_job_listings_stage", table_name="job_listings")
    op.drop_index("ux_job_listings_dedup_key", table_name="job_listings")
    op.drop_index("ux_job_listings_url_normalized", table_name="job_listings")
    op.drop_table("job_listings")
    op.drop_table("job_profile")
