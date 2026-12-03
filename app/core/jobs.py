"""Pekerjaan terjadwal berbasis "jatuh tempo".

Aturan untuk sprint berikutnya (ringkasan pagi, pengingat, antrean jam tenang,
Gmail, laporan): setiap job memeriksa sendiri apa yang SUDAH jatuh tempo dan
BELUM dikerjakan (mis. status di outbound_queue), mengerjakannya, lalu
menandainya selesai di transaksi yang sama. Dengan begitu jitter 15 menit,
tick yang terlewat, atau tick ganda tidak merusak apa pun.
"""

from collections.abc import Callable
from datetime import datetime

from sqlalchemy.orm import Session

DueJob = Callable[[Session, datetime], None]

# Sprint 0: belum ada job. Tambahkan fungsi (session, now_utc) -> None di sini.
JOBS: list[DueJob] = []


def run_due_jobs(session: Session, now_utc: datetime) -> None:
    for job in JOBS:
        job(session, now_utc)
