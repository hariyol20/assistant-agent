"""Koneksi database (Neon Postgres lewat pooler).

Serverless: tidak ada pool di sisi aplikasi (NullPool); pooling dikerjakan
PgBouncer milik Neon (host dengan akhiran -pooler).
"""

from collections.abc import Callable
from functools import lru_cache
from typing import Any

from sqlalchemy import Engine, Table, create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import NullPool

from app.config import get_settings

SessionFactory = sessionmaker[Session]


def normalize_db_url(url: str) -> str:
    """Neon memberi `postgresql://...`; SQLAlchemy + psycopg v3 butuh `postgresql+psycopg://`."""
    url = url.strip()
    if url.startswith("postgres://"):
        url = "postgresql://" + url[len("postgres://") :]
    if url.startswith("postgresql://"):
        url = "postgresql+psycopg://" + url[len("postgresql://") :]
    return url


def make_engine(url: str) -> Engine:
    if not url:
        raise RuntimeError("DATABASE_URL belum diisi")
    # hide_parameters: parameter SQL (isi pesan) tidak ikut masuk pesan exception.
    return create_engine(normalize_db_url(url), poolclass=NullPool, hide_parameters=True)


@lru_cache
def get_sessionmaker() -> SessionFactory:
    url = get_settings().database_url.get_secret_value()
    return sessionmaker(bind=make_engine(url), expire_on_commit=False)


def get_session_factory() -> Callable[[], SessionFactory]:
    """Dependency FastAPI. Mengembalikan pembuat sessionmaker (bukan sessionmaker-nya)
    agar error koneksi/konfigurasi terjadi di dalam blok try endpoint dan tercatat."""
    return get_sessionmaker


def insert_ignore(
    session: Session, table: Table, values: dict[str, Any], conflict_cols: list[str]
) -> bool:
    """INSERT ... ON CONFLICT DO NOTHING. True jika baris baru benar-benar masuk."""
    dialect = session.get_bind().dialect.name
    if dialect == "postgresql":
        from sqlalchemy.dialects.postgresql import insert
    elif dialect == "sqlite":  # hanya untuk tes lokal tanpa Neon
        from sqlalchemy.dialects.sqlite import insert
    else:  # pragma: no cover
        raise RuntimeError(f"dialect tidak didukung: {dialect}")
    # RETURNING, bukan rowcount: rowcount INSERT tidak bisa diandalkan di semua driver
    # (psycopg + ON CONFLICT DO NOTHING tidak mengembalikan 1 meski baris masuk).
    stmt = (
        insert(table)
        .values(**values)
        .on_conflict_do_nothing(index_elements=conflict_cols)
        .returning(table.c[conflict_cols[0]])
    )
    return session.execute(stmt).first() is not None
