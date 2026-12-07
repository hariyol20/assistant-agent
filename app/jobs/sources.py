"""Sumber lowongan resmi (PRD bagian 9): email alert di label Gmail "Lowongan" + API Remotive dan Jooble.

Gmail: IMAP + App Password, READ-ONLY di sisi kode: folder dibuka dengan EXAMINE (select readonly=True)
dan isi diambil dengan BODY.PEEK (tidak menandai email terbaca). Tidak ada perintah STORE/COPY/EXPUNGE/
APPEND, tidak mengirim email, tidak membuka halaman LinkedIn (hanya isi email).

Remotive (https://github.com/remotive-com/remote-jobs-api, cek 4 Des 2026): GET /api/remote-jobs,
maks. 4x sehari (kita 1x), wajib menautkan URL Remotive dan menyebut Remotive sebagai sumber, data
tidak boleh diteruskan ke situs pihak ketiga. Hanya remote.
Jooble (https://jooble.org/api/about, cek 4 Des 2026): POST https://<domain negara>/api/<key>; key berlaku
per domain negara, gratis 100 request/hari. Cakupan Indonesia lewat id.jooble.org BELUM terverifikasi.
"""

import email
import imaplib
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from email import policy
from email.utils import parseaddr, parsedate_to_datetime
from typing import Any, Protocol
from urllib.parse import urlsplit

import httpx

from app.jobs.text import html_to_text, plain_with_refs, strip_html

GMAIL_HOST = "imap.gmail.com"
REMOTIVE_URL = "https://remotive.com/api/remote-jobs"
JOOBLE_QUERIES = [("data analyst", "Jakarta"), ("data scientist", "Jakarta"), ("data analyst", "Bekasi")]


class SourceError(Exception):
    """Kegagalan sumber (jaringan, login, format). Pesannya tanpa rahasia."""


@dataclass
class NewListing:
    source: str
    title: str
    url: str | None
    company: str | None = None
    location: str | None = None
    work_mode: str | None = None
    job_type: str | None = None
    salary: str | None = None
    external_id: str | None = None
    posted_at: date | None = None
    email_date: date | None = None
    text: str = ""  # deskripsi lengkap (untuk filter); disimpan dipotong sebagai snippet


@dataclass
class RawEmail:
    message_id: str
    sender: str
    subject: str
    received_at: datetime | None
    body: str  # teks dengan penanda [Ln]
    links: list[str] = field(default_factory=list)


class MailSource(Protocol):
    def fetch(self, since: date, seen: Callable[[str], bool], limit: int) -> list[RawEmail]:
        """Email baru (belum `seen`) di label sejak tanggal `since`, paling banyak `limit`."""


# --- Gmail IMAP ---------------------------------------------------------------------


def parse_email(raw: bytes) -> RawEmail | None:
    msg = email.message_from_bytes(raw, policy=policy.default)
    mid = str(msg.get("Message-ID") or "").strip()
    if not mid:
        return None
    try:
        received = parsedate_to_datetime(str(msg.get("Date"))) if msg.get("Date") else None
        if received is not None and received.tzinfo is None:
            received = received.replace(tzinfo=UTC)
    except (TypeError, ValueError):
        received = None
    body, links = "", []
    part = msg.get_body(preferencelist=("html", "plain"))
    if part is not None:
        try:
            content = part.get_content()
        except (LookupError, ValueError):
            content = part.get_payload(decode=True).decode("utf-8", "replace") if part.get_payload(decode=True) else ""
        if part.get_content_subtype() == "html":
            body, links = html_to_text(content)
        else:
            body, links = plain_with_refs(content)
    return RawEmail(mid, str(msg.get("From") or "")[:200], str(msg.get("Subject") or "")[:300], received, body, links)


class GmailImap:
    """Pembaca label Gmail lewat IMAP (read-only)."""

    def __init__(self, address: str, app_password: str, label: str = "Lowongan", timeout: float = 20.0,
                 factory: Callable[..., Any] | None = None) -> None:
        self._address = address
        self._password = app_password.replace(" ", "")  # Google menampilkan App Password berspasi
        self._label = label
        self._timeout = timeout
        self._factory = factory or imaplib.IMAP4_SSL

    def fetch(self, since: date, seen: Callable[[str], bool], limit: int) -> list[RawEmail]:
        try:
            conn = self._factory(GMAIL_HOST, 993, timeout=self._timeout)
        except Exception as exc:
            raise SourceError(f"gmail: koneksi gagal ({type(exc).__name__})") from None
        try:
            try:
                conn.login(self._address, self._password)
            except imaplib.IMAP4.error:
                raise SourceError("gmail: login ditolak (cek GMAIL_ADDRESS / App Password)") from None
            typ, _ = conn.select(f'"{self._label}"', readonly=True)  # EXAMINE: read-only
            if typ != "OK":
                raise SourceError(f"gmail: label {self._label!r} tidak ditemukan")
            typ, data = conn.uid("search", None, "SINCE", since.strftime("%d-%b-%Y"))
            if typ != "OK":
                raise SourceError("gmail: search gagal")
            uids = (data[0] or b"").split()
            out: list[RawEmail] = []
            for uid in reversed(uids):  # terbaru dulu
                if len(out) >= limit:
                    break
                typ, head = conn.uid("fetch", uid, "(BODY.PEEK[HEADER.FIELDS (MESSAGE-ID)])")
                mid = _header_value(head, b"message-id")
                if typ != "OK" or not mid or seen(mid):
                    continue
                typ, full = conn.uid("fetch", uid, "(BODY.PEEK[])")
                raw = _first_bytes(full)
                if typ != "OK" or raw is None:
                    continue
                parsed = parse_email(raw)
                if parsed is not None and not seen(parsed.message_id):
                    out.append(parsed)
            return out
        except imaplib.IMAP4.error as exc:
            raise SourceError(f"gmail: IMAP error ({type(exc).__name__})") from None
        except OSError as exc:
            raise SourceError(f"gmail: jaringan ({type(exc).__name__})") from None
        finally:
            try:
                conn.logout()
            except Exception:
                pass


def _first_bytes(data: Any) -> bytes | None:
    for item in data or []:
        if isinstance(item, tuple) and len(item) > 1 and isinstance(item[1], bytes):
            return item[1]
    return None


def _header_value(data: Any, name: bytes) -> str | None:
    raw = _first_bytes(data)
    if not raw:
        return None
    m = re.search(rb"^" + name + rb":\s*(.+?)\r?$", raw, re.I | re.M)
    return m.group(1).decode("utf-8", "replace").strip() if m else None


PLATFORMS = ("linkedin", "jobstreet", "glints", "kalibrr", "indeed", "karir", "dealls", "kitalulus")
# Domain pengirim/tautan yang tidak memuat nama platform (JobStreet di Indonesia dijalankan oleh SEEK).
_PLATFORM_ALIASES = {"seek.com": "jobstreet", "seek.com.au": "jobstreet", "seek.co.nz": "jobstreet"}


def _domain_platform(host: str) -> str | None:
    host = host.lower().strip(". ")
    for dom, name in _PLATFORM_ALIASES.items():
        if host == dom or host.endswith("." + dom):
            return name
    for name in PLATFORMS:
        if any(label.startswith(name) for label in host.split(".")[:-1]):
            return name
    return None


def platform_of(sender: str, links: list[str] | None = None) -> str:
    """Platform alert dari pengirim (domain dulu, lalu nama tampilan); bila tidak dikenal, dari tautan email."""
    _, addr = parseaddr(sender)
    found = _domain_platform(addr.rpartition("@")[2]) if "@" in addr else None
    if found is None:
        s = sender.lower()
        found = next((name for name in PLATFORMS if name in s), None)
    if found is None and links:
        hosts = [(urlsplit(u).hostname or "") for u in links]
        counts = {n: sum(1 for h in hosts if _domain_platform(h) == n) for n in PLATFORMS}
        best = max(counts, key=lambda n: counts[n])
        found = best if counts[best] else None
    return found or "lain"


# --- API ----------------------------------------------------------------------------


def _date(value: Any) -> date | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")[:19]).date()
    except ValueError:
        return None


def fetch_remotive(http: httpx.Client) -> list[NewListing]:
    try:
        r = http.get(REMOTIVE_URL, params={"category": "data", "limit": 100}, timeout=20.0)
        data = r.json() if r.status_code == 200 else None
    except (httpx.HTTPError, ValueError) as exc:
        raise SourceError(f"remotive: {type(exc).__name__}") from None
    if not isinstance(data, dict):
        raise SourceError(f"remotive: HTTP {r.status_code}")
    out = []
    for j in data.get("jobs") or []:
        if not isinstance(j, dict) or not j.get("title") or not j.get("url"):
            continue
        region = str(j.get("candidate_required_location") or "").strip()
        out.append(NewListing(
            source="remotive", title=str(j["title"])[:200], url=str(j["url"]),
            company=str(j.get("company_name") or "")[:120] or None,
            location=f"Remote ({region})" if region else "Remote", work_mode="remote",
            job_type=str(j.get("job_type") or "").replace("_", "-") or None,
            salary=str(j.get("salary") or "")[:80] or None, external_id=str(j.get("id") or "") or None,
            posted_at=_date(j.get("publication_date")), text=strip_html(j.get("description"), 6000),
        ))
    return out


def fetch_jooble(http: httpx.Client, host: str, key: str,
                 queries: list[tuple[str, str]] | None = None) -> list[NewListing]:
    out: list[NewListing] = []
    for keywords, location in queries or JOOBLE_QUERIES:
        try:
            r = http.post(f"https://{host}/api/{key}", json={"keywords": keywords, "location": location,
                                                            "page": 1, "ResultOnPage": 30}, timeout=20.0)
            data = r.json() if r.status_code == 200 else None
        except (httpx.HTTPError, ValueError) as exc:
            raise SourceError(f"jooble: {type(exc).__name__}") from None  # pesan tanpa URL (berisi key)
        if not isinstance(data, dict):
            raise SourceError(f"jooble: HTTP {r.status_code}")
        for j in data.get("jobs") or []:
            if not isinstance(j, dict) or not j.get("title") or not j.get("link"):
                continue
            out.append(NewListing(
                source="jooble", title=strip_html(str(j["title"]))[:200], url=str(j["link"]),
                company=str(j.get("company") or "")[:120] or None, location=str(j.get("location") or "")[:120] or None,
                job_type=str(j.get("type") or "")[:40] or None, salary=str(j.get("salary") or "")[:80] or None,
                external_id=str(j.get("id") or "") or None, posted_at=_date(j.get("updated")),
                text=strip_html(j.get("snippet"), 3000),
            ))
    return out
