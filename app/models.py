"""Model tabel. Sumber kebenaran skema produksi tetap migrasi Alembic
(alembic/versions); model ini dipakai kode aplikasi dan tes."""

from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    SmallInteger,
    Text,
    false,
    func,
    true,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

# Postgres: BIGSERIAL / JSONB. SQLite (tes lokal): INTEGER autoincrement / JSON.
BigIntPK = BigInteger().with_variant(Integer(), "sqlite")
JsonType = JSON().with_variant(JSONB(), "postgresql")


class Base(DeclarativeBase):
    pass


class MessageLog(Base):
    """Log pesan masuk/keluar. PK (channel, msg_id) = kunci idempotensi.
    Telegram: msg_id pesan masuk = update_id; pesan keluar = "out:<message_id>"."""

    __tablename__ = "message_log"

    channel: Mapped[str] = mapped_column(Text, primary_key=True)
    msg_id: Mapped[str] = mapped_column(Text, primary_key=True)
    direction: Mapped[str] = mapped_column(Text, nullable=False)  # in | out
    body: Mapped[str | None] = mapped_column(Text)
    intent: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class TickLog(Base):
    __tablename__ = "tick_log"

    id: Mapped[int] = mapped_column(BigIntPK, primary_key=True, autoincrement=True)
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    duration_ms: Mapped[int | None] = mapped_column(Integer)


class ErrorLog(Base):
    """Wajib ada: log runtime Vercel Hobby hanya disimpan 1 jam."""

    __tablename__ = "error_log"

    id: Mapped[int] = mapped_column(BigIntPK, primary_key=True, autoincrement=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    where_: Mapped[str | None] = mapped_column(Text)
    message: Mapped[str | None] = mapped_column(Text)
    detail_json: Mapped[dict[str, Any] | None] = mapped_column(JsonType)


# --- Sprint 1: keuangan (PRD v0.3 bagian 11 + perubahan v0.4 di HANDOFF) ---------


class Category(Base):
    __tablename__ = "categories"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(Text, unique=True, nullable=False)
    monthly_budget: Mapped[Decimal] = mapped_column(Numeric, nullable=False, server_default="0")
    kind: Mapped[str] = mapped_column(Text, nullable=False, server_default="variable")  # fixed | variable | saving
    # Masuk hitungan jatah harian? (Makan dan Lain-lain; Kos dan Tabungan tidak.)
    in_daily_allowance: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=true())


class BudgetCycle(Base):
    __tablename__ = "budget_cycles"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    end_date: Mapped[date | None] = mapped_column(Date)  # null = siklus berjalan
    income_amount: Mapped[Decimal] = mapped_column(Numeric, server_default="5729000")
    savings_target_min: Mapped[Decimal] = mapped_column(Numeric, server_default="2000000")
    savings_target_ideal: Mapped[Decimal] = mapped_column(Numeric, server_default="2000000")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class CycleBudget(Base):
    """Snapshot anggaran per siklus (agar perbandingan siklus lalu tetap valid)."""

    __tablename__ = "cycle_budgets"

    cycle_id: Mapped[int] = mapped_column(ForeignKey("budget_cycles.id"), primary_key=True)
    category_id: Mapped[int] = mapped_column(ForeignKey("categories.id"), primary_key=True)
    amount: Mapped[Decimal] = mapped_column(Numeric, nullable=False)


class Transaction(Base):
    __tablename__ = "transactions"
    __table_args__ = (
        CheckConstraint("amount > 0", name="transactions_amount_positive"),
        CheckConstraint("type in ('expense', 'income', 'loan', 'repay')", name="transactions_type_valid"),
    )

    id: Mapped[int] = mapped_column(BigIntPK, primary_key=True, autoincrement=True)
    type: Mapped[str] = mapped_column(Text, nullable=False, server_default="expense")  # expense | income | loan | repay
    amount: Mapped[Decimal] = mapped_column(Numeric, nullable=False)
    category_id: Mapped[int | None] = mapped_column(ForeignKey("categories.id"))
    description: Mapped[str | None] = mapped_column(Text)
    tx_date: Mapped[date] = mapped_column(Date, nullable=False)
    payment_method: Mapped[str | None] = mapped_column(Text)
    source_msg_id: Mapped[str | None] = mapped_column(Text)
    income_kind: Mapped[str | None] = mapped_column(Text)  # base | extra
    extra_alloc: Mapped[str | None] = mapped_column(Text)  # saving | reserve | spend
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # soft delete


class Setting(Base):
    __tablename__ = "settings"

    key: Mapped[str] = mapped_column(Text, primary_key=True)
    value: Mapped[str | None] = mapped_column(Text)


class ActionLog(Base):
    """Undo untuk create/update/delete. Satu pesan = satu grup (source_msg_id)."""

    __tablename__ = "action_log"

    id: Mapped[int] = mapped_column(BigIntPK, primary_key=True, autoincrement=True)
    entity: Mapped[str] = mapped_column(Text, nullable=False)  # transaction | category | cycle | cycle_budget
    entity_id: Mapped[int | None] = mapped_column(BigInteger)
    action: Mapped[str] = mapped_column(Text, nullable=False)  # create | update | delete
    before_json: Mapped[dict[str, Any] | None] = mapped_column(JsonType)
    after_json: Mapped[dict[str, Any] | None] = mapped_column(JsonType)
    source_msg_id: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    undone_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


# --- Sprint 3: tagihan rutin & peringatan anggaran ------------------------------


class RecurringBill(Base):
    """Tagihan rutin bulanan (Kos tiap tgl 20). PRD v0.3 bagian 11."""

    __tablename__ = "recurring_bills"
    __table_args__ = (CheckConstraint("day_of_month between 1 and 31", name="recurring_bills_day_valid"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric, nullable=False)
    category_id: Mapped[int | None] = mapped_column(ForeignKey("categories.id"))
    day_of_month: Mapped[int] = mapped_column(Integer, nullable=False)
    remind_days_before: Mapped[int] = mapped_column(Integer, nullable=False, server_default="3")
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=true())


class BillPayment(Base):
    """Transaksi yang membayar satu kejadian tagihan (due_date). Lunas = jumlah transaksi hidup
    >= nominal tagihan."""

    __tablename__ = "bill_payments"

    id: Mapped[int] = mapped_column(BigIntPK, primary_key=True, autoincrement=True)
    bill_id: Mapped[int] = mapped_column(ForeignKey("recurring_bills.id"), nullable=False)
    due_date: Mapped[date] = mapped_column(Date, nullable=False)
    transaction_id: Mapped[int] = mapped_column(ForeignKey("transactions.id"), unique=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class BudgetAlert(Base):
    """Peringatan anggaran yang sudah dikirim (sekali per siklus per kategori per level)."""

    __tablename__ = "budget_alerts"
    __table_args__ = (CheckConstraint("level in ('pace', '80', '100')", name="budget_alerts_level_valid"),)

    cycle_id: Mapped[int] = mapped_column(ForeignKey("budget_cycles.id"), primary_key=True)
    category_id: Mapped[int] = mapped_column(ForeignKey("categories.id"), primary_key=True)
    level: Mapped[str] = mapped_column(Text, primary_key=True)  # pace | 80 | 100
    source_msg_id: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


# --- Sprint 2: to-do & jadwal (PRD v0.3 bagian 11 + series_id v0.4) -------------


class Task(Base):
    """Satu baris = satu kejadian. Tugas berulang: beberapa baris dengan series_id sama
    (= id kejadian pertama). Hapus = status 'cancelled' (bisa di-undo)."""

    __tablename__ = "tasks"
    __table_args__ = (
        CheckConstraint("status in ('open', 'done', 'cancelled')", name="tasks_status_valid"),
        CheckConstraint("priority between 1 and 3", name="tasks_priority_valid"),
    )

    id: Mapped[int] = mapped_column(BigIntPK, primary_key=True, autoincrement=True)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    notes: Mapped[str | None] = mapped_column(Text)
    due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # null = tanpa jam
    due_date: Mapped[date | None] = mapped_column(Date)  # tanggal WIB; null = tanpa tanggal
    priority: Mapped[int] = mapped_column(SmallInteger, nullable=False, server_default="2")
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="open")
    recurrence: Mapped[str | None] = mapped_column(Text)  # daily | weekly:mon | monthly:1
    remind_before_min: Mapped[int | None] = mapped_column(Integer, server_default="60")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    series_id: Mapped[int | None] = mapped_column(BigInteger)
    source_msg_id: Mapped[str | None] = mapped_column(Text)
    pinned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # disematkan: pengingat ekstra tiap hari


class TaskAttachment(Base):
    """Lampiran tugas: foto/berkas yang dikirim lewat Telegram. Isi berkas TIDAK disimpan di sini; hanya
    penanda `file_id` Telegram (bot mengirim ulang dengan itu, dashboard mengambilnya lewat getFile).
    Link disimpan di tasks.notes."""

    __tablename__ = "task_attachments"
    __table_args__ = (CheckConstraint("kind in ('photo', 'document')", name="task_attachments_kind_valid"),)

    id: Mapped[int] = mapped_column(BigIntPK, primary_key=True, autoincrement=True)
    task_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("tasks.id", ondelete="CASCADE"), nullable=False, index=True
    )
    kind: Mapped[str] = mapped_column(Text, nullable=False)  # photo | document
    file_id: Mapped[str] = mapped_column(Text, nullable=False)
    file_name: Mapped[str] = mapped_column(Text, nullable=False)
    mime: Mapped[str | None] = mapped_column(Text)
    size: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    source_msg_id: Mapped[str | None] = mapped_column(Text)


# --- Sprint 4: antrean pesan proaktif (HANDOFF bagian 4 + dedup_key) ---------------


class OutboundQueue(Base):
    """Pesan proaktif dari tick. Satu kejadian = satu baris (dedup_key unik), jadi tick ganda atau
    terlewat tidak membuat kiriman ganda. Jam tenang: ditahan lalu digabung ke ringkasan pagi."""

    __tablename__ = "outbound_queue"
    __table_args__ = (
        CheckConstraint(
            "status in ('pending', 'sending', 'sent', 'expired', 'merged')", name="outbound_queue_status_valid"
        ),
    )

    id: Mapped[int] = mapped_column(BigIntPK, primary_key=True, autoincrement=True)
    # morning | reminder | evening | night | weekly | cycle_report | income_check | bill | job_digest | job_digest_none | backup
    kind: Mapped[str] = mapped_column(Text, nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    dedup_key: Mapped[str] = mapped_column(Text, unique=True, nullable=False)
    due_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    important: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=false())
    ref_id: Mapped[int | None] = mapped_column(BigInteger)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="pending")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    merged_into: Mapped[int | None] = mapped_column(BigInteger)


# --- Sprint 5: pencari kerja (PRD v0.3 bagian 11 + HANDOFF bagian 4) ----------------


class JobProfile(Base):
    """Profil kualifikasi (satu baris, id=1). Tidak menyimpan kontak pribadi dari CV."""

    __tablename__ = "job_profile"
    __table_args__ = (CheckConstraint("id = 1", name="job_profile_single_row"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, server_default="1")
    summary: Mapped[str | None] = mapped_column(Text)
    skills: Mapped[list[str] | None] = mapped_column(JsonType)
    target_roles: Mapped[list[str] | None] = mapped_column(JsonType)
    preferences: Mapped[dict[str, Any] | None] = mapped_column(JsonType)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class JobListing(Base):
    """Satu lowongan. Dedup: url_normalized dan dedup_key (company|title|location), keduanya unik
    parsial. stage = alur sistem (new -> filtered | scored); status = pilihan pengguna."""

    __tablename__ = "job_listings"
    __table_args__ = (
        CheckConstraint("stage in ('new', 'filtered', 'scored')", name="job_listings_stage_valid"),
        CheckConstraint(
            "status in ('new', 'saved', 'applied', 'interview', 'rejected', 'ignored')",
            name="job_listings_status_valid",
        ),
    )

    id: Mapped[int] = mapped_column(BigIntPK, primary_key=True, autoincrement=True)
    source: Mapped[str] = mapped_column(Text, nullable=False)  # email:linkedin | remotive | jooble | ...
    external_id: Mapped[str | None] = mapped_column(Text)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    company: Mapped[str | None] = mapped_column(Text)
    location: Mapped[str | None] = mapped_column(Text)
    work_mode: Mapped[str | None] = mapped_column(Text)  # onsite | hybrid | remote
    job_type: Mapped[str | None] = mapped_column(Text)
    salary: Mapped[str | None] = mapped_column(Text)
    url: Mapped[str | None] = mapped_column(Text)
    url_normalized: Mapped[str | None] = mapped_column(Text)
    dedup_key: Mapped[str | None] = mapped_column(Text)
    posted_at: Mapped[date | None] = mapped_column(Date)
    email_date: Mapped[date | None] = mapped_column(Date)  # pengganti posted_at bila kosong
    snippet: Mapped[str | None] = mapped_column(Text)
    stage: Mapped[str] = mapped_column(Text, nullable=False, server_default="new")
    filter_reason: Mapped[str | None] = mapped_column(Text)
    match_score: Mapped[int | None] = mapped_column(Integer)
    match_reason: Mapped[str | None] = mapped_column(Text)
    score_by: Mapped[str | None] = mapped_column(Text)  # llm | code
    score_attempts: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="new")
    digest_date: Mapped[date | None] = mapped_column(Date)
    digest_no: Mapped[int | None] = mapped_column(SmallInteger)
    found_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    scored_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class JobEmail(Base):
    """Email label "Lowongan" yang sudah diambil lewat IMAP (read-only). body/links dikosongkan
    setelah diekstrak."""

    __tablename__ = "job_emails"
    __table_args__ = (CheckConstraint("status in ('pending', 'done', 'error')", name="job_emails_status_valid"),)

    message_id: Mapped[str] = mapped_column(Text, primary_key=True)
    sender: Mapped[str | None] = mapped_column(Text)
    subject: Mapped[str | None] = mapped_column(Text)
    received_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    body: Mapped[str | None] = mapped_column(Text)
    links: Mapped[list[str] | None] = mapped_column(JsonType)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="pending")
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    n_found: Mapped[int | None] = mapped_column(Integer)
    last_error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class JobRun(Base):
    """Pengambilan sumber yang sudah dijalankan (kunci per jam/hari)."""

    __tablename__ = "job_runs"

    key: Mapped[str] = mapped_column(Text, primary_key=True)
    ran_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    found: Mapped[int | None] = mapped_column(Integer)
    note: Mapped[str | None] = mapped_column(Text)


# --- K-09: dashboard web ------------------------------------------------------------


class WebSession(Base):
    """Tautan masuk sekali pakai (kind 'link') atau sesi perangkat (kind 'session').
    id_hash = SHA-256 token; token asli tidak pernah disimpan."""

    __tablename__ = "web_sessions"
    __table_args__ = (CheckConstraint("kind in ('link', 'session')", name="web_sessions_kind_valid"),)

    id_hash: Mapped[str] = mapped_column(Text, primary_key=True)
    kind: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    user_agent: Mapped[str | None] = mapped_column(Text)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class WebLoginAttempt(Base):
    """Percobaan sandi dashboard yang gagal (kunci sementara)."""

    __tablename__ = "web_login_attempts"

    id: Mapped[int] = mapped_column(BigIntPK, primary_key=True, autoincrement=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    ip_hash: Mapped[str | None] = mapped_column(Text)
