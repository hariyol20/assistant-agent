"""Cek status produksi (READ-ONLY): revisi migrasi, tick_log, outbound_queue, error_log, siklus.

Pakai: .\\.venv\\Scripts\\python.exe scripts\\prod_status.py
Tidak mencetak rahasia; transaksi dibuka read only.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import create_engine, text  # noqa: E402
from sqlalchemy.pool import NullPool  # noqa: E402

from app.config import Settings  # noqa: E402
from app.db import normalize_db_url  # noqa: E402

WIB = "at time zone 'Asia/Jakarta'"


def main() -> None:
    url = Settings().database_url.get_secret_value()
    if not url:
        raise SystemExit("DATABASE_URL belum diisi di .env")
    engine = create_engine(normalize_db_url(url), poolclass=NullPool, hide_parameters=True)
    with engine.connect() as c:
        c.execute(text("set transaction read only"))
        print("revisi alembic:", c.scalar(text("select version_num from alembic_version")))
        print("siklus:", [tuple(map(str, r)) for r in c.execute(text(
            "select id, start_date, end_date from budget_cycles order by id"))])
        n, last = c.execute(text(
            f"select count(*), max(started_at) {WIB} from tick_log where started_at > now() - interval '24 hours'"
        )).one()
        print(f"tick 24 jam: {n} (terakhir {last} WIB)")
        has_queue = c.scalar(text("select to_regclass('outbound_queue') is not null"))
        if has_queue:
            print("outbound_queue (20 terakhir):")
            for r in c.execute(text(
                f"select id, kind, dedup_key, status, due_at {WIB}, sent_at {WIB} "
                "from outbound_queue order by id desc limit 20"
            )):
                print("  ", r[0], r[1], r[2], r[3], f"due {r[4]:%d/%m %H:%M}",
                      f"kirim {r[5]:%d/%m %H:%M}" if r[5] else "")
        print("error_log 24 jam:")
        for r in c.execute(text(
            f"select created_at {WIB}, where_, left(message, 150) from error_log "
            "where created_at > now() - interval '24 hours' order by id desc limit 10"
        )):
            print(f"   {r[0]:%d/%m %H:%M} {r[1]}: {r[2]}")
        print("seri tugas berulang:", [tuple(map(str, r)) for r in c.execute(text(
            "select series_id, recurrence, count(*) filter (where status = 'open'), max(due_date) "
            "from tasks where series_id is not null group by 1, 2 order by 1"))])


if __name__ == "__main__":
    main()
