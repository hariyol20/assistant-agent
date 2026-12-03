"""Model tabel. Sumber kebenaran skema produksi tetap migrasi Alembic
(alembic/versions); model ini dipakai kode aplikasi dan tes."""

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, BigInteger, DateTime, Integer, Text, func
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
