"""Parser tanggal + jam bahasa Indonesia dengan KODE (bukan LLM). Dipakai bersama.

Mendukung: hari ini, besok, lusa, kemarin, nanti; nama hari ("Senin", "Jumat depan",
"Senin kemarin"); "minggu depan"; "tgl 20", "20 Des", "20 Desember 2026", "20/12";
jam ("jam 9", "jam 09.30", "pukul 14:00", "14.30", "jam 3 sore", "jam setengah 8");
bagian hari setelah tanggal ("besok sore" = besok 15.00, "nanti malam", "sore ini").

prefer_past=False (to-do): tanggal yang sudah lewat digeser ke depan (bulan/tahun
berikutnya), nama hari = kejadian berikutnya. prefer_past=True (keuangan): ke belakang.

Aturan jam (ditampilkan ulang ke pengguna untuk konfirmasi):
- pagi/subuh: apa adanya; siang: 1-5 = +12; sore: 1-11 = +12; malam: 6-11 = +12,
  12 malam = 00.00 hari berikutnya.
- "jam N" tanpa keterangan: 1-5 = siang/sore (+12), selain itu apa adanya.
- "14.30" tanpa "jam": format 24 jam apa adanya.
- Bagian hari tanpa angka: pagi 08.00, siang 12.00, sore 15.00, malam 19.00, subuh 05.00.
"""

from __future__ import annotations

import calendar
import re
from dataclasses import dataclass, field
from datetime import date, time, timedelta

DAY_INDEX = {
    "senin": 0, "selasa": 1, "rabu": 2, "kamis": 3, "jumat": 4, "jum'at": 4, "sabtu": 5,
    "minggu": 6, "ahad": 6,
}
DAY_CODES = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
_DAY_RE_PART = r"senin|selasa|rabu|kamis|jum'?at|sabtu|minggu|ahad"

_MONTH_PATTERNS = [
    r"jan(?:uari)?", r"feb(?:ruari)?", r"mar(?:et)?", r"apr(?:il)?", r"mei", r"jun(?:i)?",
    r"jul(?:i)?", r"agu(?:stus)?|agt|ags", r"sep(?:t(?:ember)?)?", r"okt(?:ober)?",
    r"nov(?:ember)?", r"des(?:ember)?",
]
_MONTH_RE_PART = "|".join(f"(?:{p})" for p in _MONTH_PATTERNS)
_MONTH_FULL = [re.compile(rf"^(?:{p})$", re.I) for p in _MONTH_PATTERNS]

PERIODS = "subuh|pagi|siang|sore|malam"
PERIOD_DEFAULT = {"subuh": time(5), "pagi": time(8), "siang": time(12), "sore": time(15), "malam": time(19)}


def month_number(name: str) -> int | None:
    for i, rx in enumerate(_MONTH_FULL, 1):
        if rx.match(name):
            return i
    return None


# --- pola -------------------------------------------------------------------------

_RELATIVE = [
    (r"kemar[ie]n\s+lusa", -2, False),
    (r"kemar[ie]n|kmrn|kmarin|kmren", -1, False),
    (r"hari\s+ini|sekarang|nanti|ntar|nnti", 0, False),
    (r"tadi|barusan|td", 0, True),  # hanya untuk prefer_past (pencatatan)
    (r"besok|bsk|besuk|esok", 1, False),
    (r"lusa", 2, False),
]

_DATE_RE = re.compile(
    r"(?<![\w'-])(?:"
    r"(?P<pp>" + PERIODS + r")\s+ini"
    r"|(?P<week>(?:minggu|pekan)\s+depan)"
    r"|(?P<hari>hari\s+)?(?P<dn>" + _DAY_RE_PART + r")(?:\s+(?P<dq>depan|ini|lalu|kemar[ie]n))?"
    r"|(?:tgl|tanggal)\.?\s*(?P<td>\d{1,2})(?:\s+(?P<tm>" + _MONTH_RE_PART + r")(?![a-z]))?(?:\s+(?P<ty>\d{4}))?"
    r"|(?P<iso>\d{4}-\d{2}-\d{2})"
    r"|(?P<d2>\d{1,2})\s+(?P<m2>" + _MONTH_RE_PART + r")(?![a-z])(?:\s+(?P<y2>\d{4}))?"
    r"|(?P<d3>\d{1,2})/(?P<m3>\d{1,2})(?:/(?P<y3>\d{2,4}))?"
    + "".join(f"|(?P<r{i}>{p})" for i, (p, _, _) in enumerate(_RELATIVE))
    + r")(?![\w'-])",
    re.IGNORECASE,
)

_TIME_RE = re.compile(
    r"(?<![\w.,])(?:"
    r"(?:jam|jm|pukul|pkl)\.?\s*(?P<half>setengah\s+)?(?P<h>\d{1,2})(?:[.:](?P<m>\d{2}))?"
    r"(?:\s+(?P<p>" + PERIODS + r"))?"
    r"|(?P<h2>\d{1,2})[.:](?P<m2>\d{2})(?:\s+(?P<p2>" + PERIODS + r"))?"
    r")(?!\w|[.,:]\d)",
    re.IGNORECASE,
)
_PERIOD_BEFORE_RE = re.compile(r"(?<!\w)(?P<p>" + PERIODS + r")\s+$", re.IGNORECASE)  # "pagi jam 5"
_PERIOD_AFTER_DATE_RE = re.compile(r"\s+(?P<p>" + PERIODS + r")(?![\w])", re.IGNORECASE)

_RECUR_RE = re.compile(
    r"(?<![\w-])(?:tiap|setiap|saban)\s+(?:"
    r"(?P<daily>hari)(?!\s+(?:" + _DAY_RE_PART + r"))"
    r"|hari\s+(?P<dn>" + _DAY_RE_PART + r")"
    r"|(?P<dn2>senin|selasa|rabu|kamis|jum'?at|sabtu|ahad)"
    r"|(?P<weekly>minggu|pekan)"
    r"|(?:tgl|tanggal)\.?\s*(?P<md>\d{1,2})"
    r"|(?P<monthly>bulan)"
    r")(?![\w-])",
    re.IGNORECASE,
)


# --- hasil ------------------------------------------------------------------------


@dataclass(frozen=True)
class DateTok:
    start: int
    end: int
    value: date
    week: bool = False  # "minggu depan" (tanpa hari spesifik)


@dataclass(frozen=True)
class TimeTok:
    start: int
    end: int
    value: time
    day_shift: int = 0  # "jam 12 malam" = 00.00 hari berikutnya


@dataclass
class When:
    date: date | None = None
    time: time | None = None
    spans: list[tuple[int, int]] = field(default_factory=list)
    day_shift: int = 0  # jam 12 malam tanpa tanggal: tanggal (default) + 1


def _clamp_day(year: int, month: int, day: int) -> date | None:
    if 1 <= month <= 12 and 1 <= day <= calendar.monthrange(year, month)[1]:
        return date(year, month, day)
    return None


def _add_months(year: int, month: int, n: int) -> tuple[int, int]:
    idx = year * 12 + month - 1 + n
    return idx // 12, idx % 12 + 1


def _day_name_date(idx: int, qual: str | None, today: date, prefer_past: bool) -> date:
    q = (qual or "").lower()
    monday = today - timedelta(days=today.weekday())
    if q == "depan":
        return monday + timedelta(days=7 + idx)
    if q in ("lalu", "kemarin", "kemaren"):
        back = (today.weekday() - idx) % 7 or 7
        return today - timedelta(days=back)
    if q == "ini":
        d = monday + timedelta(days=idx)
        if not prefer_past and d < today:
            d += timedelta(days=7)
        return d
    if prefer_past:
        return today - timedelta(days=(today.weekday() - idx) % 7)
    return today + timedelta(days=(idx - today.weekday()) % 7 or 7)


def _explicit_date(year: int | None, month: int, day: int, today: date, prefer_past: bool) -> date | None:
    if year is not None:
        return _clamp_day(year, month, day)
    d = _clamp_day(today.year, month, day)
    if d is None:
        return None
    if prefer_past and d > today:
        return _clamp_day(today.year - 1, month, day)
    if not prefer_past and d < today:
        return _clamp_day(today.year + 1, month, day)
    return d


def _tgl_date(day: int, today: date, prefer_past: bool) -> date | None:
    year, month = today.year, today.month
    if prefer_past and day > today.day:
        year, month = _add_months(year, month, -1)
    elif not prefer_past and day < today.day:
        year, month = _add_months(year, month, 1)
    return _clamp_day(year, month, day)


def _year(text: str | None) -> int | None:
    if not text:
        return None
    y = int(text)
    return y + 2000 if y < 100 else y


def find_dates(text: str, today: date, prefer_past: bool = False) -> list[DateTok]:
    out: list[DateTok] = []
    for m in _DATE_RE.finditer(text):
        g = m.groupdict()
        value: date | None = None
        week = False
        if g["pp"]:
            value = today
        elif g["week"]:
            value = today - timedelta(days=today.weekday()) + timedelta(days=7)
            week = True
        elif g["dn"]:
            name = g["dn"].lower().replace("'", "")
            if name == "minggu" and not g["hari"] and (g["dq"] or "").lower() in ("ini", "lalu", "kemarin", "kemaren"):
                continue  # "minggu ini/lalu" = pekan, bukan hari Minggu
            value = _day_name_date(DAY_INDEX[name], g["dq"], today, prefer_past)
        elif g["td"]:
            day = int(g["td"])
            if g["tm"]:
                value = _explicit_date(_year(g["ty"]), month_number(g["tm"]) or 0, day, today, prefer_past)
            else:
                value = _tgl_date(day, today, prefer_past)
        elif g["iso"]:
            try:
                value = date.fromisoformat(g["iso"])
            except ValueError:
                value = None
        elif g["d2"]:
            value = _explicit_date(_year(g["y2"]), month_number(g["m2"]) or 0, int(g["d2"]), today, prefer_past)
        elif g["d3"]:
            value = _explicit_date(_year(g["y3"]), int(g["m3"]), int(g["d3"]), today, prefer_past)
        else:
            for i, (_, offset, past_only) in enumerate(_RELATIVE):
                if g[f"r{i}"]:
                    if past_only and not prefer_past:
                        break
                    value = today + timedelta(days=offset)
                    break
        if value is not None:
            out.append(DateTok(m.start(), m.end(), value, week))
    return out


def _hour(h: int, period: str | None, with_jam: bool) -> tuple[int, int] | None:
    """(jam 0-23, geser hari) dari angka jam + bagian hari."""
    p = (period or "").lower()
    if p in ("pagi", "subuh"):
        h = 0 if h == 12 else h
    elif p == "siang":
        h = h + 12 if 1 <= h <= 5 else h
    elif p == "sore":
        h = h + 12 if 1 <= h <= 11 else h
    elif p == "malam":
        if h == 12:
            return 0, 1
        h = h + 12 if 6 <= h <= 11 else h
    elif with_jam and 1 <= h <= 5:
        h += 12
    return (h, 0) if 0 <= h <= 23 else None


def find_times(text: str, dates: list[DateTok] | None = None) -> list[TimeTok]:
    out: list[TimeTok] = []
    for m in _TIME_RE.finditer(text):
        g = m.groupdict()
        if g["h"] is not None:
            h, minute = int(g["h"]), int(g["m"] or 0)
            if g["half"]:
                h, minute = (h - 1) % 24 or 12, 30
            before = _PERIOD_BEFORE_RE.search(text[: m.start()])
            hm = _hour(h, g["p"] or (before.group("p") if before else None), with_jam=True)
        else:
            h, minute = int(g["h2"]), int(g["m2"])
            hm = _hour(h, g["p2"], with_jam=False)
        if hm is None or not 0 <= minute <= 59:
            continue
        out.append(TimeTok(m.start(), m.end(), time(hm[0], minute), hm[1]))
    # "besok sore", "nanti malam", "Senin pagi", "sore ini"
    taken = [(t.start, t.end) for t in out]
    for d in dates or []:
        if d.week:
            continue
        pm = _PERIOD_AFTER_DATE_RE.match(text, d.end)
        if pm and not any(s < pm.end() and pm.start() < e for s, e in taken):
            # "besok pagi jam 05.00": jam yang disebut menang atas jam bawaan "pagi" (dan "pagi" ikut terbaca).
            clock = next((i for i, t in enumerate(out)
                          if t.start >= pm.end() and not text[pm.end(): t.start].strip()), None)
            if clock is None:
                out.append(TimeTok(pm.start(), pm.end(), PERIOD_DEFAULT[pm.group("p").lower()]))
            else:
                t = out[clock]
                value, shift = t.value, t.day_shift
                again = _TIME_RE.match(text, t.start)
                if again and again.group("h2") is not None and again.group("p2") is None:  # "sore 4.00"
                    hm = _hour(int(again.group("h2")), pm.group("p"), with_jam=False)
                    if hm:
                        value, shift = time(hm[0], value.minute), hm[1]
                out[clock] = TimeTok(pm.start(), t.end, value, shift)
    for m in _DATE_RE.finditer(text):
        if m.group("pp"):
            out.append(TimeTok(m.start(), m.end(), PERIOD_DEFAULT[m.group("pp").lower()]))
    return sorted(out, key=lambda t: t.start)


def _overlaps(a: tuple[int, int], b: tuple[int, int]) -> bool:
    return a[0] < b[1] and b[0] < a[1]


def parse_when(text: str, today: date, prefer_past: bool = False) -> When:
    """Tanggal pertama + jam pertama di teks (None bila tidak ada)."""
    times = find_times(text)
    # Tanggal yang bertabrakan dengan jam ("jam 10.30" bukan tanggal) dibuang.
    dates = [d for d in find_dates(text, today, prefer_past)
             if not any(_overlaps((d.start, d.end), (t.start, t.end)) for t in times)
             or any(d.start == t.start and d.end == t.end for t in times)]  # "sore ini"
    times = find_times(text, dates)
    w = When()
    if dates:
        w.date = dates[0].value
    if times:
        w.time = times[0].value
        if times[0].day_shift and w.date is not None:
            w.date += timedelta(days=times[0].day_shift)
        elif times[0].day_shift:
            w.day_shift = times[0].day_shift
    w.spans = sorted({(d.start, d.end) for d in dates} | {(t.start, t.end) for t in times})
    return w


def all_when(text: str, today: date, prefer_past: bool = False) -> tuple[set[date], set[time]]:
    """Semua tanggal dan jam yang benar-benar ada di teks (untuk validasi output LLM)."""
    times = find_times(text)
    dates = [d for d in find_dates(text, today, prefer_past)
             if not any(_overlaps((d.start, d.end), (t.start, t.end)) for t in times)
             or any(d.start == t.start and d.end == t.end for t in times)]
    times = find_times(text, dates)
    ds = {d.value for d in dates}
    ds |= {d.value + timedelta(days=1) for d in dates if any(t.day_shift for t in times)}
    return ds, {t.value for t in times}


# --- tugas berulang ---------------------------------------------------------------


@dataclass(frozen=True)
class Recurrence:
    rule: str  # daily | weekly:mon | monthly:1 | weekly:? (hari dari tanggal mulai) | monthly:?
    start: int
    end: int


def find_recurrence(text: str) -> Recurrence | None:
    m = _RECUR_RE.search(text)
    if not m:
        return None
    if m.group("daily"):
        rule = "daily"
    elif m.group("dn") or m.group("dn2"):
        name = (m.group("dn") or m.group("dn2")).lower().replace("'", "")
        rule = "weekly:" + DAY_CODES[DAY_INDEX[name]]
    elif m.group("weekly"):
        rule = "weekly:?"
    elif m.group("md"):
        day = int(m.group("md"))
        if not 1 <= day <= 31:
            return None
        rule = f"monthly:{day}"
    else:
        rule = "monthly:?"
    return Recurrence(rule, m.start(), m.end())


def resolve_rule(rule: str, start: date) -> str:
    """Isi '?' dengan hari/tanggal dari tanggal mulai."""
    if rule == "weekly:?":
        return "weekly:" + DAY_CODES[start.weekday()]
    if rule == "monthly:?":
        return f"monthly:{start.day}"
    return rule


def first_occurrence(rule: str, base: date) -> date:
    """Kejadian pertama >= base."""
    if rule.startswith("weekly:"):
        idx = DAY_CODES.index(rule.split(":")[1])
        return base + timedelta(days=(idx - base.weekday()) % 7)
    if rule.startswith("monthly:"):
        return next_occurrence(rule, base - timedelta(days=1))
    return base


def next_occurrence(rule: str, after: date) -> date:
    """Kejadian berikutnya setelah tanggal `after` (tanggal > after)."""
    if rule == "daily":
        return after + timedelta(days=1)
    if rule.startswith("weekly:"):
        idx = DAY_CODES.index(rule.split(":")[1])
        return after + timedelta(days=(idx - after.weekday()) % 7 or 7)
    day = int(rule.split(":")[1])
    year, month = after.year, after.month
    for _ in range(14):
        last = calendar.monthrange(year, month)[1]
        d = date(year, month, min(day, last))  # tgl 31 di bulan pendek = akhir bulan
        if d > after:
            return d
        year, month = _add_months(year, month, 1)
    raise ValueError(rule)  # pragma: no cover


def rule_label(rule: str) -> str:
    if rule == "daily":
        return "tiap hari"
    if rule.startswith("weekly:"):
        names = ["Senin", "Selasa", "Rabu", "Kamis", "Jumat", "Sabtu", "Minggu"]
        return "tiap " + names[DAY_CODES.index(rule.split(":")[1])]
    return f"tiap tgl {rule.split(':')[1]}"
