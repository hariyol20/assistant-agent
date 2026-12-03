"""Hitungan siklus anggaran (fungsi murni, tanpa database).

Siklus mulai saat kiriman dicatat (sekitar tgl 16-18), BUKAN tgl 1. Perkiraan
siklus berikutnya = tanggal `expected_cycle_day` pertama yang jaraknya minimal
MIN_CYCLE_DAYS dari awal siklus. Panjang siklus asli (28-32 hari, bukan 30).
"""

import calendar
from dataclasses import dataclass
from datetime import date

MIN_CYCLE_DAYS = 20


def _on_day(year: int, month: int, day: int) -> date:
    return date(year, month, min(day, calendar.monthrange(year, month)[1]))


def expected_next_start(start: date, cycle_day: int) -> date:
    """17 Des -> 17 Jan (31 hari). 3 Des -> 17 Jan (17 Des terlalu dekat)."""
    year, month = start.year, start.month
    candidate = _on_day(year, month, cycle_day)
    while (candidate - start).days < MIN_CYCLE_DAYS:
        month += 1
        if month > 12:
            year, month = year + 1, 1
        candidate = _on_day(year, month, cycle_day)
    return candidate


@dataclass(frozen=True)
class CycleDays:
    start: date
    next_start: date  # perkiraan awal siklus berikutnya
    total: int  # panjang siklus (hari)
    day_no: int  # hari ke-berapa (1 = hari pertama)
    left: int  # sisa hari termasuk hari ini (minimal 1)
    overdue: bool  # sudah lewat perkiraan, kiriman baru belum dicatat


def cycle_days(start: date, today: date, cycle_day: int) -> CycleDays:
    next_start = expected_next_start(start, cycle_day)
    total = (next_start - start).days
    left = (next_start - today).days
    return CycleDays(
        start=start,
        next_start=next_start,
        total=total,
        day_no=(today - start).days + 1,
        left=max(left, 1),
        overdue=left < 1,
    )


def daily_allowance(budget: int, spent_before_today: int, days_left: int) -> float:
    """Jatah hari ini = sisa anggaran (per awal hari ini) / sisa hari termasuk hari ini."""
    return max(budget - spent_before_today, 0) / max(days_left, 1)
