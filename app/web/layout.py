"""Kerangka HTML dashboard: sistem desain (CSS terang/gelap), navigasi, dan komponen. Tanpa JavaScript dan
tanpa CDN (CSP default-src 'none'): ikon SVG ditulis inline; font Fredoka (judul, angka) dan Noto Sans (isi)
disajikan server ini sendiri lewat /dashboard/font/ (app/web/static/fonts).

Gaya "bento hangat" (pilihan pengguna 31 Des 2026): latar krem, kartu putih dengan bayangan lembut, kobalt
sebagai warna utama. Warna pastel (butter, mint, peach, lavender, rose) hanya dipakai pada kotak ikon sebagai
penanda jenis, bukan latar kartu. Mode gelap memakai charcoal hangat, bukan hitam pekat.

Semua nilai dari database harus lewat `escape` sebelum masuk HTML. Komponen yang menerima teks biasa
meng-escape sendiri; parameter berakhiran `_html` berisi HTML yang sudah aman.
"""

from collections.abc import Sequence
from datetime import datetime
from html import escape
from urllib.parse import quote

from app.finance.fmt import WIB, tgl

TONES = ("butter", "mint", "peach", "lavender", "rose", "cobalt")

_LIGHT = """color-scheme:light;
--body-track:0em;--page:#f7f3ea;--surface:#fffefb;--soft:#f4f0e6;--soft2:#ebe4d3;--ink:#1c1d26;--ink2:#555869;--line:#e8e1d0;--axis:#bdb6a5;
--accent:#2447c4;--accent-text:#1e40af;--accent-soft:#e4e8ff;--link:#1e40af;
--bar:#7f8fda;--grad:linear-gradient(140deg,#1e40af,#3b3fbf 70%,#5b46c9);
--butter:#fcf0a6;--mint:#c6efd2;--peach:#fcdcba;--lavender:#e7dbfa;--rose:#f8d5e6;--cobalt:#1e40af;
--s1:#1e40af;--s2:#c2572a;--s3:#15803d;--rest:#cdc6b5;--track:#e9e2d1;
--good:#15803d;--warn:#b45309;--crit:#ba1a1a;
--warn-soft:#fde8c6;--crit-soft:#fadcd8;--good-soft:#d3efdb;
--shadow:0 1px 2px rgba(70,55,20,.05),0 10px 26px rgba(70,55,20,.05)"""
_DARK = """color-scheme:dark;
--body-track:.006em;--page:#17171c;--surface:#212228;--soft:#1c1d23;--soft2:#2b2c35;--ink:#ebe8e0;--ink2:#aaa7b0;--line:#30313b;--axis:#4b4c58;
--accent:#4b64d9;--accent-text:#aab8ff;--accent-soft:#2b3358;--link:#aab8ff;
--bar:#6672b5;--grad:linear-gradient(140deg,#2b3f99,#3a3590 70%,#4b3a94);
--butter:#38351f;--mint:#1f3a2f;--peach:#3f2f20;--lavender:#2f2a47;--rose:#3f2637;--cobalt:#32469a;
--s1:#8ea1ff;--s2:#e58d5e;--s3:#5fc48b;--rest:#4b4c58;--track:#30313b;
--good:#5fc48b;--warn:#e5a24c;--crit:#f08c82;
--warn-soft:#40301f;--crit-soft:#45272b;--good-soft:#1f3a2f;
--shadow:0 1px 2px rgba(0,0,0,.35)"""

# Tema: bawaan mengikuti perangkat; pilihan pengguna (atribut data-theme di <html>) menang dua arah.
_THEMES = (
    ":root{" + _LIGHT + "}"
    "@media (prefers-color-scheme:dark){:root:not([data-theme=light]){" + _DARK + "}"
    ":root:not([data-theme=light]) .to-dark{display:none}:root:not([data-theme=light]) .to-light{display:flex}}"
    ":root[data-theme=dark]{" + _DARK + "}"
    ":root[data-theme=dark] .to-dark{display:none}:root[data-theme=dark] .to-light{display:flex}"
)

# Nama berkas memuat versi (-v1): boleh di-cache selamanya; ganti nama bila isi font berubah.
FONT_FILES = ("fredoka-latin-v1.woff2", "noto-sans-latin-v1.woff2")
_FONT_URL = "/dashboard/font/"
# Berkas variabel: satu berkas melayani semua ketebalan dalam rentangnya.
_FONT_FACES = "".join(
    f'@font-face{{font-family:"{family}";font-style:normal;font-weight:{weights};font-display:swap;'
    f'src:url("{_FONT_URL}{name}") format("woff2")}}'
    for family, weights, name in (("Fredoka", "500 700", FONT_FILES[0]), ("Noto Sans", "400 700", FONT_FILES[1]))
)

# Warna data: kobalt, terakota, hijau (kontras cukup di terang dan gelap; status selalu disertai ikon/teks).
CSS = """
:root{--body:"Noto Sans",system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;
--display:"Fredoka",ui-rounded,"SF Pro Rounded","Segoe UI",system-ui,sans-serif;
--mono:ui-monospace,"Cascadia Mono","SF Mono","Cousine",Consolas,monospace;
--fs-cap:.8125rem;--fs-sm:.875rem;--fs-body:1rem;--fs-title:1.25rem}
*{box-sizing:border-box}
html{-webkit-text-size-adjust:100%}
body{margin:0;background:var(--page);color:var(--ink);font:var(--fs-body)/1.55 var(--body);letter-spacing:var(--body-track);-webkit-font-smoothing:antialiased}
a{color:var(--link);text-decoration:none}
a:hover{text-decoration:underline}
:focus-visible{outline:2px solid var(--accent);outline-offset:2px;border-radius:8px}
h1,h2{font-family:var(--display);margin:0;color:var(--ink)}
h1{font-size:clamp(28px,5.4vw,40px);line-height:1.1;font-weight:600;letter-spacing:-.008em;text-wrap:balance}
h2{font-size:var(--fs-title);line-height:1.25;font-weight:600}
h3{font-size:var(--fs-cap);font-weight:700;text-transform:uppercase;letter-spacing:.04em;color:var(--ink2);margin:18px 0 6px}
h3:first-child{margin-top:0}
p{margin:8px 0;text-wrap:pretty;max-width:68ch}
b{font-weight:700}
.muted{color:var(--ink2)}
.small{font-size:var(--fs-sm)}
.sr{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0);white-space:nowrap}
svg.ic{width:20px;height:20px;flex:none;fill:none;stroke:currentColor;stroke-width:1.8;
stroke-linecap:round;stroke-linejoin:round}

/* kerangka */
.wrap{max-width:1200px;margin:0 auto;padding:0 18px}
.topbar{position:sticky;top:0;z-index:5;background:var(--page)}
.topbar .wrap{display:flex;align-items:center;justify-content:space-between;gap:14px;min-height:64px}
.brand{display:flex;align-items:center;gap:10px;font:600 1.375rem/1 var(--display);color:var(--ink)}
.mark-logo{display:grid;place-items:center;width:40px;height:40px;border-radius:16px;color:#fff;background:var(--cobalt)}
.sync{width:10px;height:10px;border-radius:50%;background:var(--good);box-shadow:0 0 0 4px var(--good-soft)}
.iconbtn{display:flex;align-items:center;gap:8px;min-height:40px;padding:8px 16px;border-radius:999px;
background:var(--surface);color:var(--ink);font-size:var(--fs-sm);font-weight:600;box-shadow:var(--shadow)}
.iconbtn:hover{text-decoration:none;background:var(--soft2)}
.actions{display:flex;align-items:center;gap:8px}
.iconbtn.square{width:40px;padding:0;justify-content:center}
.to-light{display:none}
@media (max-width:359px){.iconbtn.refresh{width:40px;padding:0;justify-content:center}.iconbtn.refresh span{display:none}.tabs a{letter-spacing:-.025em}}
.tabs{position:fixed;left:0;right:0;bottom:0;z-index:6;display:grid;grid-template-columns:repeat(5,1fr);
background:var(--surface);border-radius:24px 24px 0 0;box-shadow:0 -6px 24px rgba(70,55,20,.08);
padding:8px 2px calc(8px + env(safe-area-inset-bottom))}
.tabs a{display:flex;flex-direction:column;align-items:center;gap:2px;min-height:52px;color:var(--ink2);
font-size:var(--fs-cap);font-weight:600}
.tabs a:hover{text-decoration:none;color:var(--ink)}
.tabs a i{display:grid;place-items:center;width:56px;height:30px;border-radius:999px}
.tabs a[aria-current=page]{color:var(--accent-text)}
.tabs a[aria-current=page] i{background:var(--accent);color:#fff}
main.wrap{padding-top:8px;padding-bottom:112px}
.head{display:flex;flex-wrap:wrap;align-items:flex-end;justify-content:space-between;gap:10px 16px;margin:10px 0 20px}
.head .muted{margin-top:6px;max-width:68ch}
.greet{margin:2px 0 14px}
.greet .stamp{font:500 var(--fs-sm)/1.4 var(--mono);color:var(--ink2);margin-bottom:4px}
.card-head.sect{margin:20px 0 12px}
footer.foot{display:flex;flex-wrap:wrap;justify-content:space-between;gap:4px 16px;padding:18px 4px 4px;
color:var(--ink2);font-size:var(--fs-cap)}
footer.foot .mono{font-family:var(--mono)}
@media (min-width:900px){
.topbar .wrap{min-height:76px}
.tabs{position:static;display:flex;gap:4px;padding:5px;border-radius:999px;background:var(--soft);box-shadow:none}
.tabs a{flex-direction:row;gap:8px;min-height:40px;padding:0 16px;border-radius:999px;font-size:var(--fs-sm);color:var(--ink2)}
.tabs a i{width:auto;height:auto;background:none!important;color:inherit!important}
.tabs a:hover{background:var(--soft2)}
.tabs a[aria-current=page]{background:var(--accent);color:#fff}
main.wrap{padding-bottom:36px}}
@media (min-width:900px) and (max-width:1099px){.tabs a i{display:none}.tabs a{padding:0 13px}}

/* kartu & panel pastel */
.card,.tile{background:var(--surface);border-radius:22px;box-shadow:var(--shadow)}
.card{position:relative;padding:20px;margin:0 0 14px}
.card-head{display:flex;align-items:center;gap:10px;margin-bottom:14px}
.card-head .aside{margin-left:auto;font-size:var(--fs-sm);color:var(--ink2);text-align:right}
.ci{display:grid;place-items:center;flex:none;color:var(--accent-text)}
.ci svg.ic{width:22px;height:22px}
.ci.warn{color:var(--warn)}
.card-head .ci{width:36px;height:36px;border-radius:12px;background:var(--accent-soft);color:var(--ink)}
.card-head .ci.warn{background:var(--warn-soft);color:var(--warn)}
.badge-ic{display:grid;place-items:center;width:38px;height:38px;border-radius:14px;background:var(--accent-soft);
color:var(--accent-text)}
.lic{display:grid;place-items:center;flex:none;width:42px;height:42px;border-radius:15px;color:var(--ink)}
.p-butter{background:var(--butter)!important}.p-mint{background:var(--mint)!important}
.p-peach{background:var(--peach)!important}.p-lavender{background:var(--lavender)!important}
.p-rose{background:var(--rose)!important}
/* kartu dan petak tetap putih; warna nadanya hanya di kotak ikon */
.card[class*=" p-"],.tile[class*=" p-"]{background:var(--surface)!important}
.card.p-butter>.card-head .ci,.tile.p-butter svg.ic{background:var(--butter)}
.card.p-mint>.card-head .ci,.tile.p-mint svg.ic{background:var(--mint)}
.card.p-peach>.card-head .ci,.tile.p-peach svg.ic{background:var(--peach)}
.card.p-lavender>.card-head .ci,.tile.p-lavender svg.ic{background:var(--lavender)}
.card.p-rose>.card-head .ci,.tile.p-rose svg.ic{background:var(--rose)}
.tile svg.ic{width:30px;height:30px;padding:5px;border-radius:10px;color:var(--ink)}
.p-cobalt{background:var(--grad)!important;color:#fff}
.tile.p-cobalt{background:var(--grad)!important}
.tile.p-cobalt svg.ic{background:rgba(255,255,255,.18);color:#fff}
.p-cobalt .sub,.tile.p-cobalt .tile-label,.tile.p-cobalt .note{color:inherit;opacity:.9}
.sticker{position:absolute;top:-9px;right:22px;transform:rotate(2deg);padding:5px 14px;border-radius:999px;
font-size:var(--fs-cap);font-weight:700;letter-spacing:.02em;text-transform:uppercase;white-space:nowrap;
transition:transform .18s cubic-bezier(.34,1.56,.64,1)}
.sticker:hover{transform:rotate(2deg) scale(1.05)}
.sticker.p-peach,.sticker.p-butter,.sticker.p-mint,.sticker.p-lavender,.sticker.p-rose{color:var(--ink)}
.cols{display:grid;grid-template-columns:minmax(0,1fr);column-gap:14px}
@media (min-width:900px){.cols{grid-template-columns:repeat(2,minmax(0,1fr));align-items:start}
.cols.r57{grid-template-columns:minmax(0,5fr) minmax(0,7fr)}
.cols.r75{grid-template-columns:minmax(0,7fr) minmax(0,5fr)}
.cols.tall{align-items:stretch}.cols.tall>div:first-child>.card{height:calc(100% - 16px);display:flex;flex-direction:column}
.cols.tall>div:first-child>.card>.more:last-child{margin-top:auto}}
.cols>div{min-width:0}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:12px;margin:0 0 14px}
.tile{display:flex;flex-direction:column;justify-content:space-between;gap:14px;padding:18px 20px;min-width:0}
.tile-label{display:flex;align-items:center;justify-content:space-between;gap:8px;font-size:var(--fs-sm);font-weight:600;
color:var(--ink2)}
.tile-val{display:flex;flex-wrap:wrap;align-items:baseline;gap:2px 10px}
.tile b{font:600 1.875rem/1.1 var(--display);letter-spacing:-.01em;overflow-wrap:anywhere;font-variant-numeric:tabular-nums}
.tile.strong b{font-size:2.375rem}
.tile .note{font-size:var(--fs-cap);color:var(--ink2);line-height:1.4}
.card .tiles{margin-bottom:0;grid-template-columns:repeat(auto-fit,minmax(110px,1fr))}
.card .tile{background:var(--soft);padding:16px 18px;box-shadow:none}
@media (max-width:899px){.tiles>.tile:last-child:nth-child(odd){grid-column:1/-1}}
@media (max-width:520px){.tile{padding:16px}.tile b{font-size:1.375rem;overflow-wrap:break-word}.tile.strong b{font-size:2rem}
.card{padding:20px}}
/* angka utama */
.hero{position:relative;overflow:hidden;color:#fff;border-radius:22px;padding:24px 24px 20px;margin:0 0 14px;
background:var(--grad)}
.hero::after{content:"";position:absolute;right:-60px;top:-80px;width:230px;height:230px;border-radius:50%;
background:rgba(255,255,255,.08)}
.hero-label{font-size:var(--fs-sm);font-weight:600;opacity:.9}
.hero-value{display:block;font:600 clamp(2.25rem,8vw,3.25rem)/1.1 var(--display);letter-spacing:-.02em;margin:6px 0 2px;
font-variant-numeric:tabular-nums}
.hero-note{font-size:var(--fs-sm);opacity:.9}
.hero-bar{height:10px;border-radius:99px;background:rgba(255,255,255,.24);margin:16px 0 8px;overflow:hidden}
.hero-bar i{display:block;height:100%;border-radius:99px;background:#fff}
.hero-bar i.over{background:#ffb9b0}
.hero-extra{position:relative;z-index:1;display:flex;flex-wrap:wrap;gap:8px;margin-top:14px}
.hero-extra div{flex:1 1 140px;background:rgba(255,255,255,.14);border-radius:18px;padding:10px 14px}
.hero-extra span{display:block;font-size:var(--fs-cap);opacity:.9}
.hero-extra b{font-size:1.125rem}
.hero.flat{background:var(--soft);color:var(--ink);border-radius:16px;padding:16px 18px;margin:0 0 12px}
.hero.flat::after{display:none}
.hero.flat .hero-value{font-size:2.125rem}
.hero.flat .hero-bar{background:var(--soft2)}
.hero.flat .hero-bar i{background:var(--accent)}
.hero.flat .hero-bar i.over{background:var(--crit)}
.hero.flat .hero-extra div{background:var(--surface)}

/* pil, tautan lanjut, kosong */
.pill{display:inline-block;padding:2px 11px;border-radius:999px;font-size:var(--fs-cap);font-weight:700;letter-spacing:.02em;
text-transform:uppercase;background:var(--soft2);color:var(--ink2);white-space:nowrap}
.pill.info{background:var(--accent-soft);color:var(--accent-text)}
.pill.good{background:var(--good-soft);color:var(--ink)}
.pill.warn{background:var(--warn-soft);color:var(--ink)}
.pill.crit{background:var(--crit-soft);color:var(--ink)}
.pill.solid{background:var(--accent);color:#fff}
.more{display:flex;align-items:center;justify-content:center;gap:8px;margin-top:14px;padding:11px 18px;
border-radius:999px;background:var(--soft);color:var(--ink);font-weight:600;font-size:var(--fs-sm);width:fit-content}
.more:hover{text-decoration:none;background:var(--soft2)}
.more.solid{background:var(--accent);color:#fff}
.more.solid:hover{background:var(--accent);filter:brightness(1.08)}
.more svg.ic{width:18px;height:18px}
main>a.more{margin:0 0 14px}
.empty{padding:14px 16px;border-radius:20px;background:var(--soft);color:var(--ink2);text-align:center;font-size:var(--fs-sm)}
.debt{margin:0 0 14px}.debt>.notice{margin:0 0 8px}
.notice{padding:11px 16px;border-radius:20px;background:var(--warn-soft);font-size:var(--fs-sm);margin:10px 0 0}
.searchbar{display:flex;align-items:center;gap:10px;margin:0 0 16px;padding:8px 8px 8px 18px;border-radius:999px;
background:var(--surface);color:var(--ink2);font-size:var(--fs-body)}
.searchbar:hover{text-decoration:none;background:var(--soft)}
.searchbar span{flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.searchbar b{padding:8px 18px;border-radius:999px;background:var(--accent);color:#fff;font-size:var(--fs-sm)}

/* daftar */
ul{margin:6px 0;padding-left:18px}
ul.list{list-style:none;margin:0;padding:0}
ul.list li{display:flex;align-items:flex-start;gap:12px;padding:12px 0;border-bottom:1px solid var(--line)}
ul.list li:last-child{border-bottom:0;padding-bottom:0}
.lead{flex:none;min-width:56px;text-align:center;border-radius:999px;padding:3px 10px;background:var(--accent-soft);
font:600 var(--fs-cap)/1.6 var(--mono);color:var(--accent-text);font-variant-numeric:tabular-nums}
.lead.high{background:var(--crit-soft);color:var(--ink)}
.grow{flex:1;min-width:0;overflow-wrap:anywhere}
.grow b{font-weight:650}
.sub{display:block;font-size:var(--fs-cap);color:var(--ink2)}
.amount{flex:none;font:600 1.0625rem/1.4 var(--display);font-variant-numeric:tabular-nums;white-space:nowrap}
.amount.in{color:var(--good)}
.score{flex:none;display:grid;place-items:center;width:46px;height:46px;border-radius:16px;font:600 1.125rem var(--display);
background:var(--soft2);font-variant-numeric:tabular-nums}
.score.good{background:var(--mint)}
.score.mid{background:var(--accent-soft)}

/* meter & batang */
.meter{margin:0 0 16px}
.meter:last-child{margin-bottom:0}
.meter-head{display:flex;align-items:center;justify-content:space-between;gap:8px;font-weight:600}
.meter-head b{margin-left:auto;font-family:var(--display)}
.meter-foot{display:flex;justify-content:space-between;flex-wrap:wrap;gap:4px 12px}
.track{height:12px;background:var(--track);border-radius:99px;overflow:hidden;margin:7px 0 5px}
.fill{height:100%;border-radius:99px;background:var(--s1)}
.fill.warn{background:var(--warn)}
.fill.over{background:var(--crit)}
.fill.neutral{background:var(--axis)}

/* grafik */
svg.chart{width:100%;max-width:520px;height:auto;display:block;margin:0 auto}
.grid{stroke:var(--line);stroke-width:1}
.axis{stroke:var(--axis);stroke-width:1.4}
.tick{fill:var(--ink2);font-size:10.5px;font-variant-numeric:tabular-nums}
.value{fill:var(--ink);font-size:11px;font-weight:700}
@media (max-width:899px){.tick{font-size:14px}.value{font-size:14px}}
path.s1{fill:var(--s1)}
.mark{stroke:var(--ink);stroke-width:2.5;stroke-linecap:round}
.area{fill:var(--s1);opacity:.1}
.line-s1{fill:none;stroke:var(--s1);stroke-width:2.6;stroke-linejoin:round;stroke-linecap:round}
.line-ref{fill:none;stroke:var(--axis);stroke-width:2;stroke-linecap:round;stroke-dasharray:1 5}
.dot{fill:var(--s1);stroke:var(--surface);stroke-width:2.5}
.legend{display:flex;gap:14px;font-size:var(--fs-cap);font-weight:600;color:var(--ink2);margin:0 0 8px}
.legend.wrap{flex-wrap:wrap;gap:6px 14px;margin:0 0 10px;padding:0;max-width:none}
.key{display:inline-block;width:10px;height:10px;border-radius:50%;margin-right:6px}
.key-s1{height:3px;border-radius:3px;width:14px;vertical-align:middle;background:var(--s1)}
.key-ref{height:3px;border-radius:3px;width:14px;vertical-align:middle;background:var(--axis)}
.key-box{background:var(--s1)}
.key-mark{height:3px;border-radius:3px;width:14px;vertical-align:middle;background:var(--ink)}
.st-good{fill:var(--good);background:var(--good)}
.st-late{fill:var(--warn);background:var(--warn)}
.st-missed{fill:var(--crit);background:var(--crit)}
.st-next{fill:var(--rest);background:var(--rest)}
.stack{display:flex;gap:3px;height:30px;margin:10px 0}
.seg{border-radius:10px;min-width:4px}
.c1{background:var(--s1);fill:var(--s1)}.c2{background:var(--s2);fill:var(--s2)}
.c3{background:var(--s3);fill:var(--s3)}.c0{background:var(--rest);fill:var(--rest)}

/* tabel & lipatan */
.scroll{overflow-x:auto}
table{width:100%;border-collapse:collapse;font-size:var(--fs-sm);font-variant-numeric:tabular-nums}
th{color:var(--ink2);font-weight:600;font-size:var(--fs-cap)}
th,td{padding:10px 10px 10px 0;border-bottom:1px solid var(--line);text-align:left;vertical-align:top}
tr:last-child td{border-bottom:0}
th.num,td.num{text-align:right}
th:last-child,td:last-child{padding-right:0}
details{margin-top:12px}
details summary{cursor:pointer;color:var(--accent-text);font-size:var(--fs-sm);font-weight:700;padding:6px 0}

/* form */
input,select,button{font:inherit;min-height:44px;border-radius:999px;border:1px solid transparent;
background:var(--soft);color:var(--ink);padding:8px 18px}
select{padding-right:14px}
input[type=checkbox]{min-height:0;width:18px;height:18px;padding:0;accent-color:var(--accent);vertical-align:-3px}
button{cursor:pointer;font-weight:650;background:var(--accent);color:#fff;
display:inline-flex;align-items:center;justify-content:center;gap:8px}
button:hover{filter:brightness(1.08)}
button.ghost{background:var(--soft2);color:var(--ink)}
button.danger{background:var(--crit-soft);color:var(--ink)}
button.block{width:100%}
form{margin:0}
form.row{display:flex;flex-wrap:wrap;gap:10px;align-items:center}

/* link, catatan, lampiran tugas */
.att-box{display:flex;flex-direction:column;align-items:flex-start;gap:6px;margin-top:8px}
.att-box .note{font-size:var(--fs-sm);color:var(--ink2);overflow-wrap:anywhere}
a.att{display:inline-block;max-width:100%;padding:6px 14px;border-radius:999px;background:var(--soft);
font:600 var(--fs-cap)/1.6 var(--mono);color:var(--accent-text);overflow-wrap:anywhere}
a.att:hover{text-decoration:none;background:var(--soft2)}
.att-img{display:block;max-width:100%;max-height:180px;border-radius:16px}

/* saringan & pencarian */
form.filters{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px}
.filters label{display:flex;flex-direction:column;gap:4px;min-width:0;font-size:var(--fs-cap);color:var(--ink2);
font-weight:600}
.filters input,.filters select{width:100%;min-width:0;font-weight:400;color:var(--ink);font-size:var(--fs-body)}
.filters .wide{grid-column:1/-1}
.filters label.check{flex-direction:row;align-items:center;gap:8px;font-size:var(--fs-sm)}
.filters label.check input{width:18px}
.filters label.search{position:relative;display:block}
.filters label.search svg.ic{position:absolute;left:16px;top:12px;color:var(--ink2);pointer-events:none}
.filters label.search input{padding-left:44px}
.filters .reset{text-align:center;font-size:var(--fs-sm)}

/* bento Beranda */
.bento{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px;margin:0 0 14px}
.bento .card{margin:0;min-width:0}
.bento .wide{grid-column:1/-1}
.bento>.b-ring{grid-row:span 2}
.bento>.side{display:contents}
.b-money{order:1}.b-ring{order:2}.b-tasks{order:3}.b-jobs{order:4}.b-debt{order:5}.b-week{order:6}
.b-todo{order:7}.b-pos{order:8}.b-bills{order:9}
.money{background:var(--grad)!important;color:#fff;display:flex;flex-direction:column}
.money .big{display:block;font:600 clamp(2.25rem,9vw,3rem)/1.1 var(--display);letter-spacing:-.015em;margin:8px 0 2px;
font-variant-numeric:tabular-nums;overflow-wrap:anywhere}
.money p{margin:0;font-size:var(--fs-sm);opacity:.92}
.money .cyc{height:6px;border-radius:99px;background:rgba(255,255,255,.26);margin:16px 0 0;overflow:hidden}
.money .cyc i{display:block;height:100%;border-radius:99px;background:#fff}
.money .split{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:8px;margin-top:auto;padding-top:14px}
.money .split div{background:rgba(255,255,255,.15);border-radius:14px;padding:9px 12px}
.money .split span{display:block;font-size:var(--fs-cap);opacity:.92}
.money .split b{font-size:var(--fs-body);font-variant-numeric:tabular-nums}
.money-top{display:flex;align-items:center;justify-content:space-between;gap:8px}
.money-top a{display:inline-flex;align-items:center;gap:4px;min-height:32px;color:inherit;font-size:var(--fs-cap);
font-weight:700}
.money-top svg.ic{width:16px;height:16px}
.top-line{display:flex;align-items:center;justify-content:space-between;gap:8px;margin-bottom:10px}
.top-line h2{font-size:1.05rem}
.top-line a{display:inline-flex;align-items:center;gap:4px;font-size:var(--fs-cap);font-weight:700;color:var(--accent-text);
min-height:32px}
.top-line a svg.ic{width:16px;height:16px}
.top-line>svg.ic{color:var(--accent-text)}
.ringbox{display:flex;flex-direction:column;align-items:center;text-align:center;gap:6px}
.ringbox .top-line{align-self:stretch}
.ring{width:132px;height:132px;max-width:100%;aspect-ratio:1;border-radius:50%;display:grid;place-items:center}
.ring>div{width:80%;height:80%;border-radius:50%;background:var(--surface);display:grid;place-content:center}
.ring b{font:600 1.5rem/1.1 var(--display);font-variant-numeric:tabular-nums}
.ring span{font-size:var(--fs-cap);color:var(--ink2)}
.ringbox .sub{font-size:var(--fs-cap)}
.stat{display:flex;flex-direction:column;justify-content:space-between;gap:6px}
.stat .num{font:600 2.25rem/1.1 var(--display);font-variant-numeric:tabular-nums}
.stat.accent .num{color:var(--accent-text)}
.stat .sub{font-size:var(--fs-cap)}
.week{display:flex;align-items:flex-end;gap:6px;margin-top:12px}
.week a{flex:1;min-width:0;display:flex;flex-direction:column;align-items:center;gap:4px;color:var(--ink2);border-radius:8px}
.week a:hover{text-decoration:none;background:var(--soft)}
.week em{font-style:normal;font-size:var(--fs-cap);font-weight:700;color:var(--ink);height:20px;white-space:nowrap}
.week i{display:block;width:100%;max-width:22px;border-radius:4px 4px 0 0;background:var(--bar)}
.week small{width:100%;text-align:center;font-size:var(--fs-cap);border-top:1px solid var(--axis);padding-top:4px}
.week a.now i{background:var(--accent-text)}
.week a.now small{color:var(--ink);font-weight:700}
.pos-row{display:block;color:inherit;margin-top:12px}
.pos-row:first-of-type{margin-top:4px}
.pos-row>span:first-child{display:flex;justify-content:space-between;flex-wrap:wrap;gap:2px 8px;font-size:var(--fs-sm)}
.pos-row .muted{font-variant-numeric:tabular-nums}
.pos-row .track{display:block;height:8px;margin:6px 0 0}
.pos-row .fill{display:block}
.fill.done{background:var(--good)}
.pin-head{display:flex;align-items:center;gap:8px;margin:14px 0 2px;color:var(--warn);font-size:var(--fs-sm);font-weight:700}
.b-debt{background:var(--warn-soft)!important}
.b-debt .debt{margin:0}.b-debt .notice{background:transparent;padding:0}
.b-debt ul.list li{border-color:rgba(120,90,20,.18)}
@media (min-width:900px){
.bento{grid-template-columns:repeat(12,minmax(0,1fr));gap:14px}
.bento .wide{grid-column:auto}
.bento>.b-ring{grid-row:auto}
.bento>*{order:0!important}
.bento>.b-money{grid-column:span 5}
.bento>.b-ring{grid-column:span 3}
.bento>.b-tasks{display:none}
.bento>.b-week{grid-column:span 4}
.bento>.b-todo{grid-column:span 5;align-self:start}
.bento>.b-pos{grid-column:span 4;align-self:start}
.bento>.side{display:grid;grid-column:span 3;gap:14px;align-content:start}
.side>*{order:0!important}
.b-bento-empty{grid-column:span 8!important}}

/* yang bisa diketuk: grafik dan meter menuju rincian */
a.tap{display:block;color:inherit;border-radius:16px;margin:0 0 16px;padding:4px 6px;margin-left:-6px;margin-right:-6px}
a.tap:hover{text-decoration:none;background:var(--soft)}
a.tap .meter{margin:0}
svg .hit{fill:transparent}
svg a:hover .hit,svg a:focus-visible .hit{fill:var(--accent-soft);opacity:.7}
.hint{font-size:var(--fs-cap);color:var(--ink2);margin:8px 0 0}

/* pilihan segmen */
.chips{display:flex;gap:4px;overflow-x:auto;padding:5px;margin:0 0 16px;background:var(--soft);
border-radius:999px;width:max-content;max-width:100%}
.chips a{border-radius:999px;padding:8px 16px;white-space:nowrap;font-size:var(--fs-sm);font-weight:650;color:var(--ink2)}
.chips a:hover{text-decoration:none;background:var(--soft2);color:var(--ink)}
.chips a[aria-current=true]{background:var(--accent);color:#fff}
.head .chips{margin:0}

/* halaman masuk */
.auth{max-width:420px;margin:0 auto;padding:56px 18px}
.auth .mark-logo{width:64px;height:64px;border-radius:22px;margin:0 auto 16px}
.auth .mark-logo svg.ic{width:32px;height:32px}
.auth h1{text-align:center;margin-bottom:22px}
.auth input{width:100%}
.auth form{display:grid;gap:10px}
"""

_ICONS = {
    "logo": '<rect x="4" y="8" width="16" height="11" rx="4"/><path d="M12 8V4.5M9 13h.01M15 13h.01M9.5 16.5h5"/>',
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
    "arrow": '<path d="M5 12h14M13 6l6 6-6 6"/>',
    "back": '<path d="M19 12H5M11 6l-6 6 6 6"/>',
    "search": '<circle cx="11" cy="11" r="6.500"/><path d="M20 20l-4.200-4.200"/>',
    "trend": '<path d="M3 17l6-6 4 4 8-8M15 7h6v6"/>',
    "pin": '<path d="M9 4h6l-1 6 3 3H7l3-3z"/><path d="M12 13v7"/>',
    "filter": '<path d="M4 5h16l-6 7v6l-4 2v-8z"/>',
    "bookmark": '<path d="M7 4h10v16l-5-4-5 4z"/>',
    "send": '<path d="M4 12l16-8-6 16-3-7z"/>',
    "spark": '<path d="M12 3l1.800 5.200L19 10l-5.200 1.800L12 17l-1.800-5.200L5 10l5.200-1.800zM18 16l.8 2.200L21 19l-2.200.8L18 22l-.8-2.200L15 19l2.200-.8z"/>',
}

_FAVICON = "data:image/svg+xml," + quote(
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32"><rect width="32" height="32" rx="10" '
    'fill="#1e40af"/><rect x="7" y="11" width="18" height="12" rx="4" fill="#fff"/>'
    '<circle cx="12.500" cy="17" r="1.700" fill="#1e40af"/><circle cx="19.500" cy="17" r="1.700" fill="#1e40af"/></svg>'
)

# "Pasang sebagai aplikasi" (laptop dan HP): manifest + ikon, disajikan lewat /dashboard/app/<nama> tanpa login.
APP_NAME = "Asisten"
APP_ICONS = {"icon-192.png": "192x192", "icon-512.png": "512x512", "apple-touch-icon.png": "180x180"}
_APP_URL = "/dashboard/app/"
APP_MANIFEST = {
    "name": APP_NAME, "short_name": APP_NAME, "start_url": "/dashboard", "scope": "/dashboard",
    "display": "standalone", "background_color": "#1e40af", "theme_color": "#1e40af", "lang": "id",
    "icons": [{"src": _APP_URL + name, "sizes": size, "type": "image/png", "purpose": "any maskable"}
              for name, size in APP_ICONS.items() if name.startswith("icon-")],
}
_APP_HEAD = (
    f'<link rel="manifest" href="{_APP_URL}manifest.webmanifest">'
    f'<link rel="apple-touch-icon" href="{_APP_URL}apple-touch-icon.png">'
    f'<meta name="apple-mobile-web-app-title" content="{APP_NAME}">'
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
    colors = {"light": "#faf6ee", "dark": "#17171c"}
    if theme in colors:
        return f'<meta name="theme-color" content="{colors[theme]}">'
    return "".join(
        f'<meta name="theme-color" content="{color}" media="(prefers-color-scheme: {name})">'
        for name, color in colors.items()
    )


def document(title: str, body: str, theme: str = "auto") -> str:
    forced = f' data-theme="{theme}"' if theme in ("light", "dark") else ""
    preload = "".join(f'<link rel="preload" href="{_FONT_URL}{name}" as="font" type="font/woff2" crossorigin>'
                      for name in FONT_FILES)
    return (
        f'<!doctype html><html lang="id"{forced}><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">'
        '<meta name="robots" content="noindex">'
        f"{_theme_color(theme)}"
        f'<link rel="icon" href="{_FAVICON}">{_APP_HEAD}{preload}'
        f"<title>{escape(title)}</title><style>{_FONT_FACES}{_THEMES}{CSS}</style></head><body>{body}</body></html>"
    )


def _brand() -> str:
    return (f'<span class="brand"><span class="mark-logo">{icon("logo")}</span>Asisten'
            '<i class="sync" role="status" aria-label="Data tersambung dengan bot" title="Data langsung dari bot"></i>'
            "</span>")


def page(title: str, active: str, content: str, now: datetime, theme: str = "auto") -> str:
    """Halaman bernavigasi untuk pengguna yang sudah masuk. Menu di bawah (HP) atau pil di atas (layar lebar)."""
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
        f'<header class="topbar"><div class="wrap">{_brand()}'
        f'<nav class="tabs" aria-label="Menu">{"".join(links)}</nav>'
        f'<div class="actions">{switch}'
        f'<a class="iconbtn refresh" href="" title="Muat ulang untuk data terbaru" aria-label="Segarkan">'
        f'{icon("refresh")}<span>Segarkan</span></a>'
        "</div></div></header>"
    )
    footer = (
        f'<footer class="foot"><span class="mono">Diperbarui {tgl(local.date())} {local:%H.%M} WIB</span>'
        "<span>Hanya baca: ubah data lewat bot.</span></footer>"
    )
    return document(title, f'{top}<main class="wrap">{content}{footer}</main>', theme)


def auth_page(title: str, content: str, theme: str = "auto") -> str:
    """Halaman masuk (tanpa menu)."""
    return document(
        title,
        f'<main class="auth"><div class="mark-logo">{icon("logo")}</div><h1>Dashboard asisten</h1>{content}</main>',
        theme,
    )


def heading(title: str, subtitle: str = "", badge_html: str = "") -> str:
    sub = f'<div class="muted">{escape(subtitle)}</div>' if subtitle else ""
    return f'<div class="head"><div><h1>{escape(title)}</h1>{sub}</div>{badge_html}</div>'


def sticker(text: str, tone: str = "cobalt") -> str:
    return f'<span class="sticker p-{tone if tone in TONES else "cobalt"}">{escape(text)}</span>'


def panel(inner_html: str, tone: str = "", sticker_html: str = "") -> str:
    """Kartu bebas isi. `tone` = warna pastel panel (kosong = putih)."""
    cls = f" panel p-{tone}" if tone in TONES else ""
    return f'<section class="card{cls}">{sticker_html}{inner_html}</section>'


def card_head(title: str, symbol: str = "", tone: str = "", aside: str = "") -> str:
    mark = f'<span class="ci {tone}">{icon(symbol)}</span>' if symbol else ""
    side = f'<span class="aside">{escape(aside)}</span>' if aside else ""
    return f'<div class="card-head">{mark}<h2>{escape(title)}</h2>{side}</div>'


def card(title: str, body_html: str, symbol: str = "", tone: str = "", panel_tone: str = "",
         sticker_html: str = "", aside: str = "") -> str:
    """`tone`: "warn" mewarnai ikon judul. `panel_tone`: warna pastel kartu (butter, mint, ...)."""
    return panel(card_head(title, symbol, tone, aside) + body_html, panel_tone, sticker_html)


def columns(left_html: str, right_html: str, ratio: str = "") -> str:
    """Dua kolom di layar lebar; di HP kiri dulu lalu kanan. `ratio`: "r57" (5:7), "r75" (7:5), "tall"."""
    extra = f" {ratio}" if ratio else ""
    return f'<div class="cols{extra}"><div>{left_html}</div><div>{right_html}</div></div>'


def tile(label: str, value: str, note: str = "", strong: bool = False, symbol: str = "", tone: str = "") -> str:
    mark = icon(symbol) if symbol else ""
    extra = f'<span class="note">{escape(note)}</span>' if note else ""
    cls = "tile" + (" strong" if strong else "") + (f" p-{tone}" if tone in TONES else "")
    return (f'<div class="{cls}"><span class="tile-label">{escape(label)}{mark}</span>'
            f'<div class="tile-val"><b>{escape(value)}</b>{extra}</div></div>')


def tiles(*items_html: str) -> str:
    return f'<div class="tiles">{"".join(items_html)}</div>'


def hero(label: str, value: str, note: str = "", share: float | None = None, over: bool = False,
         extras: Sequence[tuple[str, str]] = (), flat: bool = False) -> str:
    """Angka utama halaman. `share` (0-100) = batang pemakaian. `flat`: kotak putih di dalam panel pastel."""
    html = f'<section class="hero{" flat" if flat else ""}"><div class="hero-label">{escape(label)}</div>' \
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


def lead_icon(symbol: str, tone: str = "butter") -> str:
    """Kotak ikon berwarna di awal baris daftar (mis. jenis transaksi)."""
    return f'<span class="lic p-{tone if tone in TONES else "butter"}">{icon(symbol)}</span>'


def item(title_html: str, sub: str = "", lead_html: str = "", trail_html: str = "") -> str:
    """Satu baris daftar."""
    below = f'<span class="sub">{escape(sub)}</span>' if sub else ""
    return f'<li>{lead_html}<span class="grow">{title_html}{below}</span>{trail_html}</li>'


def item_list(items_html: Sequence[str]) -> str:
    return f'<ul class="list">{"".join(items_html)}</ul>'


def empty(text: str) -> str:
    return f'<div class="empty">{escape(text)}</div>'


def more(href: str, text: str, solid: bool = False) -> str:
    """Tombol pil menuju halaman lain. Teks berawalan "‹" = tautan kembali (panah ke kiri)."""
    if text.startswith("‹"):
        return f'<a class="more" href="{escape(href)}">{icon("back")}{escape(text.lstrip("‹ "))}</a>'
    cls = "more solid" if solid else "more"
    return f'<a class="{cls}" href="{escape(href)}">{escape(text)}{icon("arrow")}</a>'


def searchbar(href: str, text: str) -> str:
    """Kotak cari yang membuka halaman pencarian (tanpa JavaScript)."""
    return f'<a class="searchbar" href="{escape(href)}">{icon("search")}<span>{escape(text)}</span><b>Cari</b></a>'


def table(headers: Sequence[str], rows: Sequence[Sequence[object]], numeric: Sequence[int] = ()) -> str:
    def cell(tag: str, i: int, value: object) -> str:
        cls = ' class="num"' if i in numeric else ""
        return f"<{tag}{cls}>{escape(str(value))}</{tag}>"

    head = "".join(cell("th", i, h) for i, h in enumerate(headers))
    body = "".join("<tr>" + "".join(cell("td", i, v) for i, v in enumerate(row)) + "</tr>" for row in rows)
    return f'<div class="scroll"><table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>'


def details(summary: str, inner_html: str) -> str:
    return f"<details><summary>{escape(summary)}</summary>{inner_html}</details>"
