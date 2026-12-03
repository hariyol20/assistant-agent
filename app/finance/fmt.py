"""Format tampilan: rupiah dan tanggal WIB."""

from datetime import UTC, date, datetime, timedelta, timezone

# Asia/Jakarta = UTC+7 tanpa DST. Offset tetap: tidak butuh database tz (tzdata) di Windows.
WIB = timezone(timedelta(hours=7), "WIB")

_DAYS = ["Sen", "Sel", "Rab", "Kam", "Jum", "Sab", "Min"]
_MONTHS = ["Jan", "Feb", "Mar", "Apr", "Mei", "Jun", "Jul", "Agu", "Sep", "Okt", "Nov", "Des"]


def today_wib(now_utc: datetime) -> date:
    if now_utc.tzinfo is None:
        now_utc = now_utc.replace(tzinfo=UTC)
    return now_utc.astimezone(WIB).date()


def rp(amount: int | float) -> str:
    value = int(round(amount))
    sign = "-" if value < 0 else ""
    return f"{sign}Rp{abs(value):,}".replace(",", ".")


def rp_round(amount: float, step: int = 100) -> str:
    """Untuk jatah harian: dibulatkan ke Rp100 terdekat."""
    return rp(round(amount / step) * step)


def tgl(d: date, with_day: bool = True) -> str:
    base = f"{d.day} {_MONTHS[d.month - 1]}"
    return f"{_DAYS[d.weekday()]}, {base}" if with_day else base


def pct(part: float, whole: float) -> str:
    return f"{round(100 * part / whole)}%" if whole else "0%"
