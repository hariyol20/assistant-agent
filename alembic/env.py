import sys
from logging.config import fileConfig
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from alembic import context  # noqa: E402
from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.pool import NullPool  # noqa: E402

from app.config import Settings  # noqa: E402
from app.db import normalize_db_url  # noqa: E402
from app.models import Base  # noqa: E402

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def _database_url() -> str:
    settings = Settings()
    target = context.get_x_argument(as_dictionary=True).get("target", "prod")
    if target == "dev":
        url, name = settings.test_database_url.get_secret_value(), "TEST_DATABASE_URL"
    elif target == "prod":
        url, name = settings.database_url.get_secret_value(), "DATABASE_URL"
    else:
        raise SystemExit(f"-x target harus 'dev' atau 'prod', bukan {target!r}")
    if not url:
        raise SystemExit(f"{name} belum diisi di .env")
    print(f"Alembic memakai {name} (target={target})", file=sys.stderr)
    return normalize_db_url(url)


def run_migrations_offline() -> None:
    """`alembic upgrade head --sql`: cetak SQL tanpa koneksi database."""
    context.configure(
        dialect_name="postgresql",
        target_metadata=target_metadata,
        literal_binds=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    engine = create_engine(_database_url(), poolclass=NullPool, hide_parameters=True)
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
