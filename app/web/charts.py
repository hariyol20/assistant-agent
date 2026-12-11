"""Grafik dashboard sebagai HTML/SVG buatan server (fungsi murni, tanpa JavaScript dan tanpa CDN).

Warna lewat variabel CSS di layout.py (terang/gelap). Teks selalu di-escape; angka tiap grafik juga
tersedia sebagai tabel di halaman. Tooltip memakai <title>. Bila diberi tautan, batang/meter bisa
diketuk untuk membuka rinciannya (tautan biasa, tetap tanpa JavaScript).
"""

from dataclasses import dataclass
from html import escape

from app.finance.fmt import rp

WIDTH = 360  # viewBox mobile-first; diperbesar mengikuti lebar kartu
_LEFT, _RIGHT, _TOP, _BOTTOM = 46, 8, 16, 21  # ruang untuk huruf sumbu yang lebih besar di HP


def compact(value: float) -> str:
    """1500000 -> 1,5jt; 48400 -> 48rb; 900 -> 900."""
    n = int(round(value))
    sign, n = ("-" if n < 0 else ""), abs(n)
    if n >= 1_000_000:
        body = f"{n / 1_000_000:.1f}".rstrip("0").rstrip(".").replace(".", ",") + "jt"
    elif n >= 1_000:
        body = f"{round(n / 1_000)}rb"
    else:
        body = str(n)
    return sign + body


def nice_max(value: float) -> int:
    """Batas atas sumbu yang bulat (1, 2, 3, 4, 6, 8 x 10^k) dan tidak pernah 0."""
    if value <= 0:
        return 1000
    scale = 1
    while scale * 10 < value:
        scale *= 10
    for step in (1, 2, 3, 4, 6, 8, 10):
        if step * scale >= value:
            return int(step * scale)
    return int(10 * scale)


def percent(part: float, whole: float) -> int:
    return round(100 * part / whole) if whole else 0


def meter(label: str, spent: int, budget: int, href: str = "") -> str:
    """Terpakai vs anggaran satu kategori. >= 80% dan >= 100% diberi ikon + teks, bukan warna saja."""
    if budget <= 0:
        state, mark, share = "ok", "", 100 if spent else 0
        note = f"{rp(spent)} (tanpa anggaran)"
    else:
        ratio = spent / budget
        state = "over" if ratio > 1 else "warn" if ratio >= 0.8 else "ok"
        mark = "🚨 " if state == "over" else "⚠️ " if state == "warn" else ""
        share = min(100.0, 100 * ratio)
        tail = f"lewat {rp(spent - budget)}" if spent > budget else f"sisa {rp(budget - spent)}"
        note = f"{rp(spent)} dari {rp(budget)} · {percent(spent, budget)}% · {tail}"
    if budget > 0:
        tone = {"over": "crit", "warn": "warn", "ok": "info"}[state]
        badge = f'<span class="pill {tone}">{percent(spent, budget)}%</span>'
        foot = f"<span>{rp(spent)} dari {rp(budget)}</span><span>{tail}</span>"
    else:
        badge, foot = "", f"<span>{escape(note)}</span>"
    return _tap_block(href, (
        f'<div class="meter" title="{escape(label)}: {escape(note)}">'
        f'<div class="meter-head"><span>{mark}{escape(label)}</span>{badge}</div>'
        f'<div class="track"><div class="fill {state}" style="width:{share:.1f}%"></div></div>'
        f'<div class="meter-foot muted small">{foot}</div></div>'
    ))


def _tap_block(href: str, inner: str) -> str:
    return f'<a class="tap" href="{escape(href)}">{inner}</a>' if href else inner


def _tap(href: str | None, x: float, width: float, base: float, plot: float, inner: str, name: str) -> str:
    """Seluruh lajur (bukan hanya batangnya) bisa diketuk."""
    if not href:
        return inner
    return (f'<a href="{escape(href)}" aria-label="{escape(name)}"><rect class="hit" x="{x:.1f}" '
            f'y="{base - plot:.1f}" width="{width:.1f}" height="{plot:.1f}"/>{inner}</a>')


def _frame(height: int, top_value: int, label: str, linked: bool = False) -> tuple[list[str], float, float]:
    """Bingkai SVG + garis bantu. Mengembalikan (bagian, y_dasar, tinggi_plot)."""
    base = height - _BOTTOM
    plot = base - _TOP
    out = [f'<svg class="chart" viewBox="0 0 {WIDTH} {height}" role="{"group" if linked else "img"}" aria-label="{escape(label)}">']
    for frac in (0, 0.5, 1):
        y = base - plot * frac
        cls = "axis" if frac == 0 else "grid"
        out.append(f'<line class="{cls}" x1="{_LEFT}" x2="{WIDTH - _RIGHT}" y1="{y:.1f}" y2="{y:.1f}"/>')
        out.append(f'<text class="tick" x="{_LEFT - 4}" y="{y + 3:.1f}" text-anchor="end">'
                   f"{compact(top_value * frac)}</text>")
    return out, base, plot


def _column(x: float, width: float, base: float, height: float, cls: str, title: str) -> str:
    """Kolom dengan ujung atas membulat 7px dan dasar rata."""
    if height <= 0:
        return ""
    r = min(7.0, width / 2, height)
    top = base - height
    return (
        f'<path class="{cls}" d="M{x:.1f},{base:.1f} V{top + r:.1f} Q{x:.1f},{top:.1f} {x + r:.1f},{top:.1f} '
        f'H{x + width - r:.1f} Q{x + width:.1f},{top:.1f} {x + width:.1f},{top + r:.1f} V{base:.1f} Z">'
        f"<title>{escape(title)}</title></path>"
    )


def daily_columns(points: list[tuple[str, int | None]], label: str = "Pengeluaran per hari",
                  hrefs: list[str | None] | None = None) -> str:
    """points: (label tanggal, nominal | None bila belum terjadi)."""
    if not points:
        return ""
    top = nice_max(max((v for _, v in points if v), default=0))
    out, base, plot = _frame(170, top, label, linked=bool(hrefs))
    slot = (WIDTH - _LEFT - _RIGHT) / len(points)
    width = max(1.0, min(34.0, slot - 2))
    step = max(1, len(points) // 5)
    for i, (day, value) in enumerate(points):
        x = _LEFT + slot * i + (slot - width) / 2
        column = _column(x, width, base, plot * value / top, "s1", f"{day}: {rp(value)}") if value else ""
        href = hrefs[i] if hrefs else None
        out.append(_tap(href, _LEFT + slot * i, slot, base, plot, column, f"{day}: {rp(value or 0)}"))
        if i % step == 0:
            out.append(f'<text class="tick" x="{x + width / 2:.1f}" y="{base + 13:.1f}" text-anchor="middle">'
                       f"{escape(day)}</text>")
    out.append("</svg>")
    return "".join(out)


def cumulative_lines(days: list[str], actual: list[int | None], pace: list[float],
                     label: str = "Kumulatif terhadap jalur anggaran") -> str:
    """Dua garis pada sumbu yang sama: pengeluaran kumulatif dan jalur anggaran (rata per hari)."""
    if not days:
        return ""
    top = nice_max(max([v for v in actual if v is not None] + list(pace), default=0))
    out, base, plot = _frame(180, top, label)
    span = WIDTH - _LEFT - _RIGHT
    step = span / max(len(days) - 1, 1)

    def xy(i: int, v: float) -> str:
        return f"{_LEFT + step * i:.1f},{base - plot * v / top:.1f}"

    out.append(f'<polyline class="line-ref" points="{" ".join(xy(i, v) for i, v in enumerate(pace))}"/>')
    done = [(i, v) for i, v in enumerate(actual) if v is not None]
    if done:
        under = [xy(done[0][0], 0), *(xy(i, v) for i, v in done), xy(done[-1][0], 0)]
        out.append(f'<polygon class="area" points="{" ".join(under)}"/>')
        out.append(f'<polyline class="line-s1" points="{" ".join(xy(i, v) for i, v in done)}"/>')
        i, v = done[-1]
        x, y = xy(i, v).split(",")
        out.append(f'<circle class="dot" cx="{x}" cy="{y}" r="4"><title>'
                   f"{escape(days[i])}: {rp(v)} (jalur {rp(pace[i])})</title></circle>")
    for i in (0, len(days) - 1):
        anchor = "start" if i == 0 else "end"
        out.append(f'<text class="tick" x="{_LEFT + step * i:.1f}" y="{base + 13:.1f}" text-anchor="{anchor}">'
                   f"{escape(days[i])}</text>")
    out.append("</svg>")
    legend = ('<div class="legend"><span><i class="key key-s1"></i>Terpakai (kumulatif)</span>'
              '<span><i class="key key-ref"></i>Jalur anggaran</span></div>')
    return legend + "".join(out)


def _count_max(value: int) -> int:
    """Batas sumbu untuk jumlah (bilangan bulat): genap, supaya garis tengah juga bulat."""
    top = nice_max(value) if value > 0 else 2
    return top + top % 2


def hbar(label: str, value: int, top: int, note: str = "", href: str = "") -> str:
    """Satu batang horizontal (corong, peringkat): panjang relatif terhadap `top`."""
    share = min(100.0, 100 * value / top) if top > 0 else 0
    tail = f" · {note}" if note else ""
    return _tap_block(href, (
        f'<div class="meter" title="{escape(label)}: {value}{escape(tail)}">'
        f'<div class="meter-head"><span>{escape(label)}</span> <b>{value}</b>'
        f'<span class="muted small">{escape(tail)}</span></div>'
        f'<div class="track"><div class="fill ok" style="width:{share:.1f}%"></div></div></div>'
    ))


def count_columns(points: list[tuple[str, int, str]], label: str = "Jumlah per hari", unit: str = "tugas",
                  hrefs: list[str | None] | None = None) -> str:
    """points: (label sumbu, jumlah, keterangan tooltip)."""
    if not points:
        return ""
    top = _count_max(max(v for _, v, _ in points))
    out, base, plot = _frame(150, top, label, linked=bool(hrefs))
    slot = (WIDTH - _LEFT - _RIGHT) / len(points)
    width = max(1.0, min(34.0, slot - 4))
    for i, (tick, value, title) in enumerate(points):
        x = _LEFT + slot * i + (slot - width) / 2
        column = _column(x, width, base, plot * value / top, "s1", f"{title}: {value} {unit}")
        href = hrefs[i] if hrefs else None
        out.append(_tap(href, _LEFT + slot * i, slot, base, plot, column, f"{title}: {value} {unit}"))
        out.append(f'<text class="tick" x="{x + width / 2:.1f}" y="{base + 13:.1f}" text-anchor="middle">'
                   f"{escape(tick)}</text>")
    out.append("</svg>")
    return "".join(out)


def stacked_columns(columns: list[tuple[str, list[int]]], series: list[tuple[str, str]],
                    label: str = "Per minggu", unit: str = "tugas", hrefs: list[str | None] | None = None) -> str:
    """columns: (label, nilai per seri); series: (nama, kelas warna) urut dari bawah. Legenda selalu ada."""
    if not columns:
        return ""
    top = _count_max(max(sum(values) for _, values in columns))
    out, base, plot = _frame(180, top, label, linked=bool(hrefs))
    slot = (WIDTH - _LEFT - _RIGHT) / len(columns)
    width = min(34.0, slot * 0.6)
    # Label panjang (mis. "16 Nov") di kolom rapat: tampilkan selang-seling, kolom terbaru selalu berlabel.
    every = 2 if len(columns) > 6 and any(len(tick) > 3 for tick, _ in columns) else 1
    for i, (tick, values) in enumerate(columns):
        x = _LEFT + slot * i + (slot - width) / 2
        y = base
        start = len(out)
        present = [(v, name, cls) for v, (name, cls) in zip(values, series, strict=True) if v > 0]
        for n, (value, name, cls) in enumerate(present):
            height = plot * value / top
            title = f"{tick}, {name}: {value} {unit}"
            if n == len(present) - 1:
                out.append(_column(x, width, y, height, cls, title))
            else:  # celah 2px antar potongan
                out.append(f'<rect class="{cls}" x="{x:.1f}" y="{y - height + 2:.1f}" width="{width:.1f}" '
                           f'height="{max(height - 2, 1):.1f}"><title>{escape(title)}</title></rect>')
            y -= height
        if hrefs and hrefs[i]:
            out[start:] = [_tap(hrefs[i], _LEFT + slot * i, slot, base, plot, "".join(out[start:]), tick)]
        if (len(columns) - 1 - i) % every == 0:
            out.append(f'<text class="tick" x="{x + width / 2:.1f}" y="{base + 13:.1f}" text-anchor="middle">'
                       f"{escape(tick)}</text>")
    out.append("</svg>")
    legend = "".join(f'<span><i class="key {cls}"></i>{escape(name)}</span>' for name, cls in series)
    return f'<div class="legend wrap">{legend}</div>' + "".join(out)


@dataclass
class CycleBar:
    label: str
    spent: int
    budget: int
    note: str  # untuk tooltip
    href: str = ""  # ketuk -> halaman siklus itu


def cycle_columns(bars: list[CycleBar], label: str = "Perbandingan siklus") -> str:
    """Terpakai per siklus (kolom) dengan penanda anggaran siklus itu (garis pendek)."""
    if not bars:
        return ""
    top = nice_max(max(max(b.spent, b.budget) for b in bars))
    out, base, plot = _frame(180, top, label, linked=any(b.href for b in bars))
    slot = (WIDTH - _LEFT - _RIGHT) / len(bars)
    width = min(34.0, slot * 0.6)
    for i, b in enumerate(bars):
        center = _LEFT + slot * i + slot / 2
        height = plot * b.spent / top
        column = _column(center - width / 2, width, base, height, "s1", f"{b.label}: {b.note}")
        out.append(_tap(b.href, _LEFT + slot * i, slot, base, plot, column, f"{b.label}: {b.note}"))
        if b.budget:
            y = base - plot * b.budget / top
            out.append(f'<line class="mark" x1="{center - width / 2 - 5:.1f}" x2="{center + width / 2 + 5:.1f}" '
                       f'y1="{y:.1f}" y2="{y:.1f}"><title>{escape(b.label)}: anggaran {rp(b.budget)}</title></line>')
        label_y = base - height - 4  # di atas kolom; digeser bila menabrak penanda anggaran
        if b.budget and -4 < label_y - (base - plot * b.budget / top) < 12:
            label_y = base - plot * b.budget / top - 4
        out.append(f'<text class="value" x="{center:.1f}" y="{label_y:.1f}" text-anchor="middle">'
                   f"{compact(b.spent)}</text>")
        out.append(f'<text class="tick" x="{center:.1f}" y="{base + 13:.1f}" text-anchor="middle">'
                   f"{escape(b.label)}</text>")
    out.append("</svg>")
    legend = ('<div class="legend"><span><i class="key key-box"></i>Terpakai</span>'
              '<span><i class="key key-mark"></i>Anggaran</span></div>')
    return legend + "".join(out)


def stacked_bar(parts: list[tuple[str, int, str]], whole: int) -> str:
    """Satu keseluruhan dibagi bagian: (nama, nominal, kelas warna). Bagian nol tidak digambar."""
    total = max(whole, sum(v for _, v, _ in parts))
    if total <= 0:
        return ""
    segments = "".join(
        f'<div class="seg {cls}" style="flex:{value} 0 0" '
        f'title="{escape(name)}: {rp(value)} ({percent(value, total)}%)"></div>'
        for name, value, cls in parts if value > 0
    )
    legend = "".join(
        f'<span><i class="key {cls}"></i>{escape(name)} {rp(value)} ({percent(value, total)}%)</span>'
        for name, value, cls in parts if value > 0
    )
    return f'<div class="stack" role="img" aria-label="Pembagian uang siklus">{segments}</div>' \
           f'<div class="legend wrap">{legend}</div>'
