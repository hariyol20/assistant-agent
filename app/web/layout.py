"""Kerangka HTML dashboard: sistem desain (CSS terang/gelap), navigasi, dan komponen. Tanpa JavaScript,
tanpa CDN/font luar (CSP default-src 'none'): ikon SVG ditulis inline.

Semua nilai dari database harus lewat `escape` sebelum masuk HTML. Komponen yang menerima teks biasa
meng-escape sendiri; parameter berakhiran `_html` berisi HTML yang sudah aman.
"""

from collections.abc import Sequence
from datetime import datetime
from html import escape
from urllib.parse import quote

from app.finance.fmt import WIB, tgl

_LIGHT = """color-scheme:light;
--page:#f3f5f9;--surface:#fff;--soft:#f6f8fc;--ink:#101828;--ink2:#5d6779;--line:#e9ecf2;--axis:#cdd3de;
--accent:#2563eb;--accent-soft:#e8effd;--link:#1d5bd0;
--s1:#257de0;--s2:#f47230;--s3:#00b894;--rest:#cdd3de;--track:#e9eef8;
--good:#0aac23;--warn:#fbb315;--crit:#dc3c3d;
--warn-soft:#fff3d6;--crit-soft:#fde6e6;--good-soft:#e2f6e5;
--shadow:0 1px 2px rgba(16,24,40,.04),0 6px 20px rgba(16,24,40,.06)"""
_DARK = """color-scheme:dark;
--page:#0e1116;--surface:#171b22;--soft:#1d222b;--ink:#e9ecf2;--ink2:#9aa4b5;--line:#262c36;--axis:#3a424f;
--accent:#3b7ff0;--accent-soft:#1c2a44;--link:#82b4fa;
--s1:#338ced;--s2:#e76624;--s3:#00a888;--rest:#3a424f;--track:#252b35;
--warn-soft:#3a2f12;--crit-soft:#3d1f22;--good-soft:#16321d;
--shadow:0 1px 2px rgba(0,0,0,.4)"""

# Tema: bawaan mengikuti perangkat; pilihan pengguna (atribut data-theme di <html>) menang dua arah.
_THEMES = (
    ":root{" + _LIGHT + "}"
    "@media (prefers-color-scheme:dark){:root:not([data-theme=light]){" + _DARK + "}"
    ":root:not([data-theme=light]) .to-dark{display:none}:root:not([data-theme=light]) .to-light{display:flex}}"
    ":root[data-theme=dark]{" + _DARK + "}"
    ":root[data-theme=dark] .to-dark{display:none}:root[data-theme=dark] .to-light{display:flex}"
)

# Warna data memakai palet bawaan skill dataviz (sudah divalidasi untuk buta warna).
CSS = """
*{box-sizing:border-box}
html{-webkit-text-size-adjust:100%}
body{margin:0;background:var(--page);color:var(--ink);
font:15px/1.5 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;-webkit-font-smoothing:antialiased}
a{color:var(--link);text-decoration:none}
a:hover{text-decoration:underline}
:focus-visible{outline:2px solid var(--accent);outline-offset:2px;border-radius:6px}
h1{font-size:24px;line-height:1.25;letter-spacing:-.02em;margin:0}
h2{font-size:15px;letter-spacing:-.005em;margin:0}
h3{font-size:12px;font-weight:600;text-transform:uppercase;letter-spacing:.06em;color:var(--ink2);margin:16px 0 4px}
p{margin:8px 0}
.muted{color:var(--ink2)}
.small{font-size:13px}
svg.ic{width:20px;height:20px;flex:none;fill:none;stroke:currentColor;stroke-width:1.8;
stroke-linecap:round;stroke-linejoin:round}

/* kerangka */
.wrap{max-width:1080px;margin:0 auto;padding:0 16px}
.topbar{position:sticky;top:0;z-index:5;background:var(--page);border-bottom:1px solid var(--line)}
.topbar .wrap{display:flex;align-items:center;justify-content:space-between;height:56px}
.brand{display:flex;align-items:center;gap:10px;font-weight:700;letter-spacing:-.01em;color:var(--ink)}
.mark-logo{display:grid;place-items:center;width:32px;height:32px;border-radius:10px;color:#fff;
background:linear-gradient(135deg,#2563eb,#5b3fd6)}
.iconbtn{display:flex;align-items:center;gap:6px;min-height:36px;padding:6px 12px;border-radius:999px;
background:var(--surface);box-shadow:var(--shadow);color:var(--ink2);font-size:13px;font-weight:600}
.iconbtn:hover{text-decoration:none;color:var(--ink)}
.actions{display:flex;align-items:center;gap:8px}
.iconbtn.square{width:36px;padding:0;justify-content:center}
.to-light{display:none}
.tabs{position:fixed;left:0;right:0;bottom:0;z-index:6;display:grid;grid-template-columns:repeat(5,1fr);
background:var(--surface);border-top:1px solid var(--line);padding:6px 4px calc(6px + env(safe-area-inset-bottom))}
.tabs a{display:flex;flex-direction:column;align-items:center;gap:2px;min-height:48px;color:var(--ink2);
font-size:11px;font-weight:600}
.tabs a:hover{text-decoration:none;color:var(--ink)}
.tabs a i{display:grid;place-items:center;width:52px;height:28px;border-radius:999px}
.tabs a[aria-current=page]{color:var(--accent)}
.tabs a[aria-current=page] i{background:var(--accent-soft)}
.tabs .brand{display:none}
main.wrap{padding-top:20px;padding-bottom:104px}
.head{margin:0 0 16px}
.head .muted{margin-top:2px}
footer{padding:8px 0;text-align:center;color:var(--ink2);font-size:12px}
@media (min-width:900px){
body{padding-left:232px}
.tabs{top:0;right:auto;width:232px;display:flex;flex-direction:column;gap:4px;padding:20px 14px;
border-top:0;border-right:1px solid var(--line)}
.tabs .brand{display:flex;padding:0 8px 18px}
.tabs a{flex-direction:row;justify-content:flex-start;gap:12px;min-height:44px;padding:0 10px;border-radius:12px;
font-size:14px}
.tabs a i{width:24px;height:24px}
.tabs a[aria-current=page]{background:var(--accent-soft)}
.tabs a:hover{background:var(--soft)}
.topbar .brand{visibility:hidden}
main.wrap{padding-bottom:32px}}

/* kartu */
.card,.tile{background:var(--surface);border-radius:18px;box-shadow:var(--shadow)}
.card{padding:18px;margin:0 0 14px}
.card-head{display:flex;align-items:center;gap:10px;margin-bottom:12px}
.badge-ic{display:grid;place-items:center;width:34px;height:34px;border-radius:11px;background:var(--accent-soft);
color:var(--accent)}
.badge-ic.warn{background:var(--warn-soft);color:var(--ink)}
.cols{display:grid;grid-template-columns:minmax(0,1fr);column-gap:14px}
@media (min-width:900px){.cols{grid-template-columns:repeat(2,minmax(0,1fr));align-items:start}}
.cols>div{min-width:0}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(148px,1fr));gap:10px;margin:0 0 14px}
.tile{padding:14px 16px;min-width:0}
.tile-label{display:flex;align-items:center;gap:6px;font-size:13px;color:var(--ink2)}
.tile b{display:block;font-size:22px;font-weight:700;letter-spacing:-.02em;margin:4px 0 0;overflow-wrap:anywhere}
.tile .note{display:block;font-size:12px;color:var(--ink2);line-height:1.4}
.tile.strong b{font-size:32px}
.card .tiles{margin-bottom:0}
.card .tile{background:var(--soft);box-shadow:none}
@media (max-width:899px){.tiles>.tile:last-child:nth-child(odd){grid-column:1/-1}}

/* angka utama */
.hero{position:relative;overflow:hidden;color:#fff;border-radius:22px;padding:20px 20px 18px;margin:0 0 14px;
background:linear-gradient(135deg,#1f5fcf 0%,#4a3cc4 100%);box-shadow:0 10px 28px rgba(37,72,190,.28)}
.hero::after{content:"";position:absolute;right:-56px;top:-72px;width:200px;height:200px;border-radius:50%;
background:rgba(255,255,255,.09)}
.hero-label{font-size:13px;font-weight:600;opacity:.88}
.hero-value{display:block;font-size:42px;line-height:1.15;font-weight:750;letter-spacing:-.03em;margin:4px 0 2px}
.hero-note{font-size:13px;opacity:.88}
.hero-bar{height:8px;border-radius:99px;background:rgba(255,255,255,.22);margin:14px 0 6px;overflow:hidden}
.hero-bar i{display:block;height:100%;border-radius:99px;background:#fff}
.hero-bar i.over{background:#ffb4b4}
.hero-extra{position:relative;z-index:1;display:flex;flex-wrap:wrap;gap:8px;margin-top:14px}
.hero-extra div{flex:1 1 130px;background:rgba(255,255,255,.14);border-radius:14px;padding:10px 12px}
.hero-extra span{display:block;font-size:12px;opacity:.85}
.hero-extra b{font-size:17px;letter-spacing:-.01em}

/* pil, tautan lanjut, kosong */
.pill{display:inline-block;padding:2px 10px;border-radius:999px;font-size:12px;font-weight:700;
background:var(--soft);color:var(--ink2);white-space:nowrap}
.pill.info{background:var(--accent-soft);color:var(--accent)}
.pill.good{background:var(--good-soft);color:var(--ink)}
.pill.warn{background:var(--warn-soft);color:var(--ink)}
.pill.crit{background:var(--crit-soft);color:var(--ink)}
.more{display:flex;justify-content:center;margin-top:12px;padding:10px;border-radius:12px;background:var(--soft);
font-weight:600;font-size:14px}
.more:hover{text-decoration:none;background:var(--accent-soft)}
main>a.more{margin:0 0 12px}
.empty{padding:14px;border-radius:14px;background:var(--soft);color:var(--ink2);text-align:center;font-size:14px}
.notice{padding:10px 14px;border-radius:14px;background:var(--warn-soft);font-size:14px;margin:10px 0 0}

/* daftar */
ul{margin:6px 0;padding-left:18px}
ul.list{list-style:none;margin:0;padding:0}
ul.list li{display:flex;align-items:flex-start;gap:12px;padding:11px 0;border-bottom:1px solid var(--line)}
ul.list li:last-child{border-bottom:0;padding-bottom:0}
.lead{flex:none;min-width:54px;text-align:center;border-radius:10px;padding:3px 8px;background:var(--soft);
font-size:12px;font-weight:700;color:var(--ink2);font-variant-numeric:tabular-nums}
.lead.high{background:var(--crit-soft);color:var(--ink)}
.grow{flex:1;min-width:0;overflow-wrap:anywhere}
.sub{display:block;font-size:12px;color:var(--ink2)}
.amount{flex:none;font-weight:700;font-variant-numeric:tabular-nums;white-space:nowrap}
.amount.in{color:var(--good)}
.score{flex:none;display:grid;place-items:center;width:42px;height:42px;border-radius:13px;font-weight:750;
background:var(--soft);font-variant-numeric:tabular-nums}
.score.good{background:var(--good-soft)}
.score.mid{background:var(--accent-soft)}

/* meter & batang */
.meter{margin:0 0 14px}
.meter:last-child{margin-bottom:0}
.meter-head{display:flex;align-items:center;justify-content:space-between;gap:8px}
.meter-head b{margin-left:auto}
.meter-foot{display:flex;justify-content:space-between;flex-wrap:wrap;gap:4px 12px}
.track{height:10px;background:var(--track);border-radius:99px;overflow:hidden;margin:6px 0 4px}
.fill{height:100%;border-radius:99px;background:var(--s1)}
.fill.warn{background:var(--warn)}
.fill.over{background:var(--crit)}
.fill.neutral{background:var(--axis)}

/* grafik */
svg.chart{width:100%;max-width:620px;height:auto;display:block;margin:0 auto}
.grid{stroke:var(--line);stroke-width:1}
.axis{stroke:var(--axis);stroke-width:1}
.tick{fill:var(--ink2);font-size:11px;font-variant-numeric:tabular-nums}
.value{fill:var(--ink);font-size:11px;font-weight:700}
path.s1{fill:var(--s1)}
.mark{stroke:var(--ink);stroke-width:2.5;stroke-linecap:round}
.area{fill:var(--s1);opacity:.1}
.line-s1{fill:none;stroke:var(--s1);stroke-width:2.5;stroke-linejoin:round;stroke-linecap:round}
.line-ref{fill:none;stroke:var(--axis);stroke-width:2;stroke-linecap:round}
.dot{fill:var(--s1);stroke:var(--surface);stroke-width:2.5}
.legend{display:flex;gap:14px;font-size:12px;color:var(--ink2);margin:0 0 8px}
.legend.wrap{flex-wrap:wrap;gap:6px 14px;margin:0 0 10px}
.key{display:inline-block;width:10px;height:10px;border-radius:3px;margin-right:6px}
.key-s1{height:3px;vertical-align:middle;background:var(--s1)}
.key-ref{height:3px;vertical-align:middle;background:var(--axis)}
.key-box{background:var(--s1)}
.key-mark{height:3px;vertical-align:middle;background:var(--ink)}
.st-good{fill:var(--good);background:var(--good)}
.st-late{fill:var(--warn);background:var(--warn)}
.st-missed{fill:var(--crit);background:var(--crit)}
.st-next{fill:var(--rest);background:var(--rest)}
.stack{display:flex;gap:2px;height:28px;margin:10px 0}
.seg{border-radius:6px;min-width:3px}
.c1{background:var(--s1);fill:var(--s1)}.c2{background:var(--s2);fill:var(--s2)}
.c3{background:var(--s3);fill:var(--s3)}.c0{background:var(--rest);fill:var(--rest)}

/* tabel & lipatan */
.scroll{overflow-x:auto}
table{width:100%;border-collapse:collapse;font-size:13px;font-variant-numeric:tabular-nums}
th{color:var(--ink2);font-weight:600;font-size:12px}
th,td{padding:9px 10px 9px 0;border-bottom:1px solid var(--line);text-align:left;vertical-align:top}
tr:last-child td{border-bottom:0}
th.num,td.num{text-align:right}
th:last-child,td:last-child{padding-right:0}
details{margin-top:10px}
details summary{cursor:pointer;color:var(--link);font-size:13px;font-weight:600;padding:6px 0}

/* form */
input,select,button{font:inherit;min-height:42px;border-radius:12px;border:1px solid var(--axis);
background:var(--surface);color:var(--ink);padding:8px 14px}
input[type=checkbox]{min-height:0;width:18px;height:18px;padding:0;accent-color:var(--accent);vertical-align:-3px}
button{cursor:pointer;font-weight:600;border-color:transparent;background:var(--accent);color:#fff;
display:inline-flex;align-items:center;justify-content:center;gap:8px}
button:hover{filter:brightness(1.07)}
button.ghost{background:var(--soft);color:var(--ink)}
button.danger{background:var(--crit-soft);color:var(--ink)}
button.block{width:100%}
form{margin:0}
form.row{display:flex;flex-wrap:wrap;gap:10px;align-items:center}

/* link, catatan, lampiran tugas */
.att-box{display:flex;flex-direction:column;align-items:flex-start;gap:6px;margin-top:8px}
.att-box .note{font-size:13px;color:var(--ink2);overflow-wrap:anywhere}
a.att{display:inline-block;max-width:100%;padding:6px 12px;border-radius:999px;background:var(--accent-soft);
font-size:13px;font-weight:600;overflow-wrap:anywhere}
a.att:hover{text-decoration:none;filter:brightness(1.05)}
.att-img{display:block;max-width:100%;max-height:180px;border-radius:12px;box-shadow:var(--shadow)}

/* saringan & pencarian */
form.filters{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px}
.filters label{display:flex;flex-direction:column;gap:4px;min-width:0;font-size:12px;color:var(--ink2);
font-weight:600}
.filters input,.filters select{width:100%;min-width:0;font-weight:400;color:var(--ink);font-size:15px}
.filters .wide{grid-column:1/-1}
.filters label.check{flex-direction:row;align-items:center;gap:8px;font-size:13px}
.filters label.check input{width:18px}
.filters .reset{text-align:center;font-size:13px}

/* yang bisa diketuk: grafik dan meter menuju rincian */
a.tap{display:block;color:inherit;border-radius:10px;margin:0 0 14px}
a.tap:hover{text-decoration:none;background:var(--soft)}
a.tap .meter{margin:0}
svg .hit{fill:transparent}
svg a:hover .hit,svg a:focus-visible .hit{fill:var(--accent-soft);opacity:.6}
.hint{font-size:12px;color:var(--ink2);margin:6px 0 0}

/* pilihan segmen */
.chips{display:flex;gap:4px;overflow-x:auto;padding:4px;margin:0 0 14px;background:var(--surface);
border-radius:999px;box-shadow:var(--shadow);width:max-content;max-width:100%}
.chips a{border-radius:999px;padding:7px 14px;white-space:nowrap;font-size:13px;font-weight:600;color:var(--ink2)}
.chips a:hover{text-decoration:none;color:var(--ink)}
.chips a[aria-current=true]{background:var(--accent);color:#fff}

/* halaman masuk */
.auth{max-width:400px;margin:0 auto;padding:48px 16px}
.auth .mark-logo{width:56px;height:56px;border-radius:18px;margin:0 auto 14px}
.auth .mark-logo svg.ic{width:30px;height:30px}
.auth h1{text-align:center;margin-bottom:20px}
.auth input{width:100%}
.auth form{display:grid;gap:10px}
"""

_ICONS = {
    "logo": '<path d="M4 6a2 2 0 012-2h12a2 2 0 012 2v8a2 2 0 01-2 2H9l-5 4z"/><path d="M9 10h6"/>',
    "home": '<path d="M3 11l9-7 9 7"/><path d="M5 10v10h14V10"/>',
    "wallet": '<rect x="3" y="6" width="18" height="13" rx="3"/><path d="M3 10h18M16 15h1"/>',
    "check": '<rect x="4" y="4" width="16" height="16" rx="5"/><path d="M8.5 12.5l2.5 2.5 4.5-5.5"/>',
    "briefcase": '<rect x="3" y="8" width="18" height="12" rx="3"/><path d="M9 8V5h6v3M3 13h18"/>',
    "user": '<circle cx="12" cy="8" r="4"/><path d="M4 20c1.5-3.500 4.500-5 8-5s6.500 1.500 8 5"/>',
    "sun": '<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M2 12h2M20 12h2M5 5l1.5 1.5M17.5 17.5L19 19M19 5l-1.5 1.5M6.5 17.5L5 19"/>',
    "moon": '<path d="M20 14.5A8 8 0 019.5 4a8 8 0 1010.5 10.5z"/>',
    "refresh": '<path d="M20 12a8 8 0 11-2.4-5.7"/><path d="M20 4v5h-5"/>',
    "download": '<path d="M12 4v11M7 11l5 5 5-5M5 20h14"/>',
    "phone": '<rect x="7" y="3" width="10" height="18" rx="3"/><path d="M11 17h2"/>',
    "chart": '<path d="M5 20v-8M12 20V4M19 20v-11"/>',
    "calendar": '<rect x="4" y="5" width="16" height="16" rx="4"/><path d="M4 10h16M8 3v4M16 3v4"/>',
    "alert": '<path d="M12 4l9 16H3z"/><path d="M12 10v4M12 17h.01"/>',
    "clock": '<circle cx="12" cy="12" r="8"/><path d="M12 8v4l3 2"/>',
    "list": '<path d="M9 6h11M9 12h11M9 18h11M4 6h.01M4 12h.01M4 18h.01"/>',
    "lock": '<rect x="5" y="11" width="14" height="10" rx="3"/><path d="M8 11V8a4 4 0 018 0v3"/>',
    "star": '<path d="M12 4l2.4 5 5.600.7-4.100 3.800 1.100 5.500-5-2.800-5 2.800 1.100-5.500L4 9.700 9.600 9z"/>',
}

_FAVICON = "data:image/svg+xml," + quote(
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32"><rect width="32" height="32" rx="9" '
    'fill="#2563eb"/><path d="M8 10h16v10H15l-5 4v-4H8z" fill="#fff"/></svg>'
)

# (kunci, label, tautan, ikon)
NAV: list[tuple[str, str, str, str]] = [
    ("home", "Beranda", "/dashboard", "home"),
    ("finance", "Keuangan", "/dashboard/keuangan", "wallet"),
    ("tasks", "To-Do", "/dashboard/tugas", "check"),
    ("jobs", "Lowongan", "/dashboard/lowongan", "briefcase"),
    ("account", "Akun", "/dashboard/akun", "user"),
]


def icon(name: str) -> str:
    return f'<svg class="ic" viewBox="0 0 24 24" aria-hidden="true">{_ICONS[name]}</svg>'


# Pilihan tema: nilai di URL -> nilai atribut data-theme ("auto" = ikuti perangkat).
THEMES = {"terang": "light", "gelap": "dark", "otomatis": "auto"}


def _theme_color(theme: str) -> str:
    colors = {"light": "#f3f5f9", "dark": "#0e1116"}
    if theme in colors:
        return f'<meta name="theme-color" content="{colors[theme]}">'
    return "".join(
        f'<meta name="theme-color" content="{color}" media="(prefers-color-scheme: {name})">'
        for name, color in colors.items()
    )


def document(title: str, body: str, theme: str = "auto") -> str:
    forced = f' data-theme="{theme}"' if theme in ("light", "dark") else ""
    return (
        f'<!doctype html><html lang="id"{forced}><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">'
        '<meta name="robots" content="noindex">'
        f"{_theme_color(theme)}"
        f'<link rel="icon" href="{_FAVICON}">'
        f"<title>{escape(title)}</title><style>{_THEMES}{CSS}</style></head><body>{body}</body></html>"
    )


def _brand() -> str:
    return f'<span class="brand"><span class="mark-logo">{icon("logo")}</span>Asisten</span>'


def page(title: str, active: str, content: str, now: datetime, theme: str = "auto") -> str:
    """Halaman bernavigasi untuk pengguna yang sudah masuk. Menu di bawah (HP) atau samping (layar lebar)."""
    links = []
    for key, label, href, symbol in NAV:
        current = ' aria-current="page"' if key == active else ""
        links.append(f'<a href="{href}"{current}><i>{icon(symbol)}</i>{escape(label)}</a>')
    local = now.astimezone(WIB)
    switch = "".join(  # CSS menampilkan salah satu: yang berlawanan dengan tema yang sedang tampil
        f'<a class="iconbtn square {cls}" href="/dashboard/tema/{mode}" aria-label="{label}" title="{label}">'
        f"{icon(symbol)}</a>"
        for cls, mode, label, symbol in (
            ("to-light", "terang", "Ganti ke mode terang", "sun"), ("to-dark", "gelap", "Ganti ke mode gelap", "moon"))
    )
    top = (
        f'<header class="topbar"><div class="wrap">{_brand()}<div class="actions">{switch}'
        f'<a class="iconbtn" href="" title="Muat ulang untuk data terbaru">{icon("refresh")}Segarkan</a>'
        "</div></div></header>"
    )
    footer = (
        f"<footer>Diperbarui {tgl(local.date())} {local:%H.%M} WIB · Hanya baca: ubah data lewat bot.</footer>"
    )
    return document(
        title,
        f'{top}<nav class="tabs" aria-label="Menu">{_brand()}{"".join(links)}</nav>'
        f'<main class="wrap">{content}{footer}</main>',
        theme,
    )


def auth_page(title: str, content: str, theme: str = "auto") -> str:
    """Halaman masuk (tanpa menu)."""
    return document(
        title,
        f'<main class="auth"><div class="mark-logo">{icon("logo")}</div><h1>Dashboard asisten</h1>{content}</main>',
        theme,
    )


def heading(title: str, subtitle: str = "") -> str:
    sub = f'<div class="muted">{escape(subtitle)}</div>' if subtitle else ""
    return f'<div class="head"><h1>{escape(title)}</h1>{sub}</div>'


def card(title: str, body_html: str, symbol: str = "", tone: str = "") -> str:
    badge = f'<span class="badge-ic {tone}">{icon(symbol)}</span>' if symbol else ""
    return f'<section class="card"><div class="card-head">{badge}<h2>{escape(title)}</h2></div>{body_html}</section>'


def columns(left_html: str, right_html: str) -> str:
    """Dua kolom di layar lebar; di HP kiri dulu lalu kanan."""
    return f'<div class="cols"><div>{left_html}</div><div>{right_html}</div></div>'


def tile(label: str, value: str, note: str = "", strong: bool = False, symbol: str = "") -> str:
    mark = icon(symbol) if symbol else ""
    extra = f'<span class="note">{escape(note)}</span>' if note else ""
    cls = "tile strong" if strong else "tile"
    return f'<div class="{cls}"><span class="tile-label">{mark}{escape(label)}</span><b>{escape(value)}</b>{extra}</div>'


def tiles(*items_html: str) -> str:
    return f'<div class="tiles">{"".join(items_html)}</div>'


def hero(label: str, value: str, note: str = "", share: float | None = None, over: bool = False,
         extras: Sequence[tuple[str, str]] = ()) -> str:
    """Angka utama halaman. `share` (0-100) = batang pemakaian."""
    html = f'<section class="hero"><div class="hero-label">{escape(label)}</div>' \
           f'<span class="hero-value">{escape(value)}</span>'
    if share is not None:
        cls = ' class="over"' if over else ""
        html += f'<div class="hero-bar"><i{cls} style="width:{max(0.0, min(share, 100.0)):.1f}%"></i></div>'
    if note:
        html += f'<div class="hero-note">{escape(note)}</div>'
    if extras:
        boxes = "".join(f"<div><span>{escape(k)}</span><b>{escape(v)}</b></div>" for k, v in extras)
        html += f'<div class="hero-extra">{boxes}</div>'
    return html + "</section>"


def pill(text: str, tone: str = "") -> str:
    return f'<span class="pill {tone}">{escape(text)}</span>'


def item(title_html: str, sub: str = "", lead_html: str = "", trail_html: str = "") -> str:
    """Satu baris daftar."""
    below = f'<span class="sub">{escape(sub)}</span>' if sub else ""
    return f'<li>{lead_html}<span class="grow">{title_html}{below}</span>{trail_html}</li>'


def item_list(items_html: Sequence[str]) -> str:
    return f'<ul class="list">{"".join(items_html)}</ul>'


def empty(text: str) -> str:
    return f'<div class="empty">{escape(text)}</div>'


def more(href: str, text: str) -> str:
    return f'<a class="more" href="{escape(href)}">{escape(text)}</a>'


def table(headers: Sequence[str], rows: Sequence[Sequence[object]], numeric: Sequence[int] = ()) -> str:
    def cell(tag: str, i: int, value: object) -> str:
        cls = ' class="num"' if i in numeric else ""
        return f"<{tag}{cls}>{escape(str(value))}</{tag}>"

    head = "".join(cell("th", i, h) for i, h in enumerate(headers))
    body = "".join("<tr>" + "".join(cell("td", i, v) for i, v in enumerate(row)) + "</tr>" for row in rows)
    return f'<div class="scroll"><table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>'


def details(summary: str, inner_html: str) -> str:
    return f"<details><summary>{escape(summary)}</summary>{inner_html}</details>"
