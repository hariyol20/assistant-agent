"""Ekspor CSV tiga modul dan daftar perangkat yang sedang masuk."""

from dataclasses import dataclass
from datetime import datetime
from html import escape

from sqlalchemy.orm import Session

from app.finance.fmt import WIB, tgl
from app.web import auth
from app.web.layout import card
from app.web.modules.finance import EXPORT_FORM


@dataclass
class Device:
    id_hash: str
    name: str
    last_seen: str
    is_this: bool


def device_name(user_agent: str | None) -> str:
    ua = user_agent or ""
    system = next((label for key, label in (
        ("Android", "Android"), ("iPhone", "iPhone"), ("iPad", "iPad"), ("Windows", "Windows"),
        ("Mac OS", "Mac"), ("Linux", "Linux"),
    ) if key in ua), "Perangkat")
    browser = next((label for key, label in (
        ("Telegram", "Telegram"), ("Edg", "Edge"), ("Firefox", "Firefox"), ("Chrome", "Chrome"),
        ("Safari", "Safari"),
    ) if key in ua), "browser")
    return f"{system} · {browser}"


def load(s: Session, now: datetime, current_hash: str) -> list[Device]:
    out = []
    for row in auth.active_sessions(s, now):
        seen = (row.last_seen_at or row.created_at).astimezone(WIB)
        out.append(Device(row.id_hash, device_name(row.user_agent),
                          f"{tgl(seen.date())} {seen:%H.%M}", row.id_hash == current_hash))
    return out


def _download(module: str, label: str) -> str:
    return (f'<form class="row" method="get" action="/dashboard/export.csv">'
            f'<input type="hidden" name="modul" value="{module}"><button>{escape(label)}</button></form>')


def render(devices: list[Device]) -> str:
    rows = ""
    for d in devices:
        action = (
            '<span class="muted small">perangkat ini</span>' if d.is_this else
            f'<form method="post" action="/dashboard/akun/cabut"><input type="hidden" name="id" '
            f'value="{escape(d.id_hash)}"><button>Cabut</button></form>'
        )
        rows += (f"<tr><td>{escape(d.name)}<div class=\"muted small\">terakhir {escape(d.last_seen)} WIB</div></td>"
                 f'<td class="num">{action}</td></tr>')
    exports = (
        "<h2>Keuangan</h2>" + EXPORT_FORM
        + "<h2 style=\"margin-top:12px\">Lainnya</h2>"
        + '<div class="row" style="display:flex;gap:8px;flex-wrap:wrap">'
        + _download("tasks", "Unduh CSV tugas") + _download("jobs", "Unduh CSV lowongan") + "</div>"
        + '<p class="muted small">Pemisah titik koma (;). Bisa juga lewat bot: "ekspor csv".</p>'
    )
    devices_html = (
        f"<table><tbody>{rows}</tbody></table>"
        '<form class="row" method="post" action="/dashboard/logout" style="margin-top:12px">'
        "<button>Keluar dari perangkat ini</button></form>"
        '<form class="row" method="post" action="/dashboard/akun/keluar-semua" style="margin-top:8px">'
        "<button>Keluar dari semua perangkat</button></form>"
    )
    return "<h1>Ekspor & perangkat</h1>" + card("Unduh data", exports) + card("Perangkat yang masuk", devices_html)
