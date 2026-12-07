"""Kerangka HTML dashboard: CSS (terang/gelap), navigasi, kartu, tabel. Tanpa JavaScript.

Semua nilai dari database harus lewat `escape` sebelum masuk HTML; fungsi `table` melakukannya sendiri.
"""

from collections.abc import Sequence
from datetime import datetime
from html import escape

from app.finance.fmt import WIB, tgl

# Palet bawaan skill dataviz (sudah divalidasi untuk buta warna), dipilih terpisah untuk mode gelap.
CSS = """
:root{color-scheme:light dark;--page:#f9f9f9;--surface:#fff;--ink:#191919;--ink2:#666;--grid:#e7e7e7;
--axis:#c2c2c2;--ring:rgba(11,11,11,.10);--s1:#257de0;--s2:#f47230;--s3:#00b894;--rest:#c2c2c2;
--track:#e4eefb;--warn:#fbb315;--crit:#dc3c3d}
@media (prefers-color-scheme:dark){:root{--page:#0b0b0b;--surface:#191919;--ink:#efefef;--ink2:#9c9c9c;
--grid:#303030;--axis:#474747;--ring:rgba(255,255,255,.10);--s1:#338ced;--s2:#e76624;--s3:#00a888;
--rest:#474747;--track:#262d36}}
*{box-sizing:border-box}
body{margin:0;background:var(--page);color:var(--ink);
font:15px/1.45 system-ui,-apple-system,"Segoe UI",sans-serif}
header{position:sticky;top:0;background:var(--surface);border-bottom:1px solid var(--ring);z-index:1}
nav{display:flex;gap:4px;max-width:720px;margin:0 auto;padding:8px 12px;overflow-x:auto}
nav a,nav span{padding:6px 10px;border-radius:8px;white-space:nowrap;color:var(--ink2);text-decoration:none}
nav a[aria-current=page]{background:var(--ring);color:var(--ink);font-weight:600}
nav span{opacity:.55}
main{max-width:720px;margin:0 auto;padding:12px}
h1{font-size:20px;margin:8px 0 2px}
h2{font-size:15px;margin:0 0 8px}
.card{background:var(--surface);border:1px solid var(--ring);border-radius:12px;padding:14px;margin:12px 0}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:8px;margin:12px 0}
.tile{background:var(--surface);border:1px solid var(--ring);border-radius:12px;padding:12px}
.tile b{display:block;font-size:22px;font-weight:600}
.hero b{font-size:34px}
.muted{color:var(--ink2)}
.small{font-size:13px}
a{color:var(--s1)}
ul{margin:6px 0;padding-left:18px}
.meter{margin:10px 0}
.track{height:8px;background:var(--track);border-radius:4px;overflow:hidden;margin:4px 0}
.fill{height:100%;border-radius:0 4px 4px 0;background:var(--s1)}
.fill.warn{background:var(--warn)}
.fill.over{background:var(--crit)}
svg{width:100%;height:auto;display:block}
.grid{stroke:var(--grid);stroke-width:1}
.axis{stroke:var(--axis);stroke-width:1}
.tick{fill:var(--ink2);font-size:11px;font-variant-numeric:tabular-nums}
.value{fill:var(--ink);font-size:10px}
path.s1{fill:var(--s1)}
.st-good{fill:#0aac23;background:#0aac23}
.st-late{fill:var(--warn);background:var(--warn)}
.st-missed{fill:var(--crit);background:var(--crit)}
.st-next{fill:var(--rest);background:var(--rest)}
h3{font-size:13px;margin:10px 0 2px;color:var(--ink2)}
ul.tasks{list-style:none;padding:0;margin:0}
ul.tasks li{padding:6px 0;border-bottom:1px solid var(--grid);display:flex;gap:10px}
ul.tasks .clock{min-width:44px;color:var(--ink2);font-variant-numeric:tabular-nums}
.mark{stroke:var(--ink);stroke-width:2}
.line-s1{fill:none;stroke:var(--s1);stroke-width:2;stroke-linejoin:round;stroke-linecap:round}
.line-ref{fill:none;stroke:var(--axis);stroke-width:2}
.dot{fill:var(--s1);stroke:var(--surface);stroke-width:2}
.legend{display:flex;gap:14px;font-size:13px;color:var(--ink2);margin:0 0 6px}
.legend.wrap{flex-wrap:wrap;margin:8px 0 0}
.key{display:inline-block;width:10px;height:10px;border-radius:2px;margin-right:6px}
.key-s1{height:2px;vertical-align:middle;background:var(--s1)}
.key-ref{height:2px;vertical-align:middle;background:var(--axis)}
.key-box{background:var(--s1)}
.key-mark{height:2px;vertical-align:middle;background:var(--ink)}
.stack{display:flex;gap:2px;height:28px}
.seg{border-radius:4px;min-width:3px}
.c1{background:var(--s1);fill:var(--s1)}.c2{background:var(--s2);fill:var(--s2)}
.c3{background:var(--s3);fill:var(--s3)}.c0{background:var(--rest);fill:var(--rest)}
.job{padding:8px 0;border-bottom:1px solid var(--grid)}
.scroll{overflow-x:auto}
table{width:100%;border-collapse:collapse;font-size:13px;font-variant-numeric:tabular-nums}
th,td{padding:6px 8px 6px 0;border-bottom:1px solid var(--grid);text-align:left;vertical-align:top}
th.num,td.num{text-align:right}
details summary{cursor:pointer;color:var(--ink2);font-size:13px;margin-top:8px}
input,select,button{font:inherit;padding:8px 10px;border-radius:8px;border:1px solid var(--axis);
background:var(--surface);color:var(--ink)}
button{cursor:pointer;font-weight:600}
form.row{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin:0}
.chips{display:flex;gap:6px;overflow-x:auto;padding:2px 0}
.chips a{border:1px solid var(--ring);border-radius:999px;padding:4px 10px;white-space:nowrap;font-size:13px;
text-decoration:none;color:var(--ink2);background:var(--surface)}
.chips a[aria-current=true]{color:var(--ink);font-weight:600;border-color:var(--s1)}
footer{max-width:720px;margin:0 auto;padding:4px 12px 28px}
"""

# (kunci, label, tautan). Tautan None = halaman menyusul.
NAV: list[tuple[str, str, str | None]] = [
    ("home", "Beranda", "/dashboard"),
    ("finance", "Keuangan", "/dashboard/keuangan"),
    ("tasks", "To-Do", "/dashboard/tugas"),
    ("jobs", "Lowongan", "/dashboard/lowongan"),
    ("account", "Akun", "/dashboard/akun"),
]


def document(title: str, body: str) -> str:
    return (
        '<!doctype html><html lang="id"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        '<meta name="robots" content="noindex">'
        f"<title>{escape(title)}</title><style>{CSS}</style></head><body>{body}</body></html>"
    )


def page(title: str, active: str, content: str, now: datetime) -> str:
    """Halaman bernavigasi untuk pengguna yang sudah masuk."""
    links = []
    for key, label, href in NAV:
        if href is None:
            links.append(f'<span title="menyusul">{escape(label)}</span>')
        else:
            current = ' aria-current="page"' if key == active else ""
            links.append(f'<a href="{href}"{current}>{escape(label)}</a>')
    local = now.astimezone(WIB)
    footer = (
        f'<footer class="muted small">Diperbarui {tgl(local.date())} {local:%H.%M} WIB. '
        "Muat ulang halaman untuk data terbaru. Hanya baca: ubah data lewat bot.</footer>"
    )
    return document(title, f"<header><nav>{''.join(links)}</nav></header><main>{content}</main>{footer}")


def card(title: str, body: str) -> str:
    return f'<section class="card"><h2>{escape(title)}</h2>{body}</section>'


def tile(label: str, value: str, note: str = "", hero: bool = False) -> str:
    extra = f'<span class="muted small">{escape(note)}</span>' if note else ""
    cls = "tile hero" if hero else "tile"
    return f'<div class="{cls}"><span class="muted small">{escape(label)}</span><b>{escape(value)}</b>{extra}</div>'


def table(headers: Sequence[str], rows: Sequence[Sequence[object]], numeric: Sequence[int] = ()) -> str:
    def cell(tag: str, i: int, value: object) -> str:
        cls = ' class="num"' if i in numeric else ""
        return f"<{tag}{cls}>{escape(str(value))}</{tag}>"

    head = "".join(cell("th", i, h) for i, h in enumerate(headers))
    body = "".join("<tr>" + "".join(cell("td", i, v) for i, v in enumerate(row)) + "</tr>" for row in rows)
    return f'<div class="scroll"><table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>'


def details(summary: str, inner: str) -> str:
    return f"<details><summary>{escape(summary)}</summary>{inner}</details>"
