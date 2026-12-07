"""Ekspor CSV tiga modul dan daftar perangkat yang sedang masuk."""

from dataclasses import dataclass
from datetime import datetime
from html import escape

from sqlalchemy.orm import Session

from app.finance.fmt import WIB, tgl
from app.web import auth
from app.web.layout import card, columns, heading, icon, item, item_list, pill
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
    return (f'<form method="get" action="/dashboard/export.csv"><input type="hidden" name="modul" value="{module}">'
            f'<button class="ghost block">{icon("download")}{escape(label)}</button></form>')


def _theme_card(theme: str) -> str:
    links = "".join(
        f'<a href="/dashboard/tema/{mode}"{" aria-current=\"true\"" if value == theme else ""}>{label}</a>'
        for mode, value, label in (
            ("terang", "light", "Terang"), ("gelap", "dark", "Gelap"), ("otomatis", "auto", "Ikuti HP"))
    )
    return card("Tampilan", f'<div class="chips">{links}</div>', "sun")


def render(devices: list[Device], theme: str = "auto") -> str:
    rows = []
    for d in devices:
        action = pill("perangkat ini", "good") if d.is_this else (
            f'<form method="post" action="/dashboard/akun/cabut"><input type="hidden" name="id" '
            f'value="{escape(d.id_hash)}"><button class="ghost">Cabut</button></form>'
        )
        rows.append(item(escape(d.name), f"terakhir {d.last_seen} WIB",
                         lead_html=f'<span class="badge-ic">{icon("phone")}</span>', trail_html=action))
    exports = (
        "<h3>Keuangan</h3>" + EXPORT_FORM + "<h3>Lainnya</h3>"
        + _download("tasks", "Unduh CSV tugas") + '<div style="height:8px"></div>'
        + _download("jobs", "Unduh CSV lowongan")
        + '<p class="muted small">Pemisah titik koma (;). Bisa juga lewat bot: "ekspor csv".</p>'
    )
    sessions = (
        item_list(rows)
        + '<form method="post" action="/dashboard/logout" style="margin-top:16px">'
        '<button class="ghost block">Keluar dari perangkat ini</button></form>'
        '<form method="post" action="/dashboard/akun/keluar-semua" style="margin-top:8px">'
        '<button class="danger block">Keluar dari semua perangkat</button></form>'
    )
    return heading("Akun") + columns(
        _theme_card(theme) + card("Perangkat yang masuk", sessions, "lock"), card("Unduh data", exports, "download"))
