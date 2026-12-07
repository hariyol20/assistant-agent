"""Autentikasi dashboard: tautan sekali pakai dari bot, sandi (opsional), dan sesi perangkat.

Hanya hash SHA-256 token yang disimpan. Fungsi di sini memakai `Session` + `now` dan TIDAK commit
(kecuali disebut), supaya bisa dites dan digabung dalam satu transaksi.
"""

import base64
import hashlib
import hmac
import re
import secrets
from datetime import datetime, timedelta

from sqlalchemy import delete, func, select, text, update
from sqlalchemy.orm import Session

from app.models import WebLoginAttempt, WebSession

LINK_TTL = timedelta(minutes=10)
SESSION_TTL = timedelta(days=30)
TOUCH_EVERY = timedelta(hours=1)  # perpanjangan sesi paling sering sekali per jam (hemat tulis DB)
MAX_SESSIONS = 5
MAX_FAILURES = 5
LOCK_WINDOW = timedelta(minutes=15)
MIN_PASSWORD_LEN = 12
MAX_PASSWORD_LEN = 200
_SCRYPT_N, _SCRYPT_R, _SCRYPT_P = 2**14, 8, 1
_LOGIN_LOCK_ID = 7_090_001  # pg_advisory_xact_lock: percobaan sandi diproses satu per satu
_TOKEN_RE = re.compile(r"[A-Za-z0-9_-]{40,64}")


def valid_token_format(token: str | None) -> bool:
    """Diperiksa SEBELUM menyentuh database (endpoint publik tidak boleh membangunkan DB percuma)."""
    return bool(token) and _TOKEN_RE.fullmatch(token) is not None


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _new_token() -> str:
    return secrets.token_urlsafe(32)


def purge_expired(s: Session, now: datetime) -> None:
    old = now - timedelta(days=1)
    s.execute(delete(WebSession).where(WebSession.expires_at < old))
    s.execute(delete(WebLoginAttempt).where(WebLoginAttempt.created_at < old))


# --- tautan sekali pakai ------------------------------------------------------------


def issue_link(s: Session, now: datetime) -> str:
    purge_expired(s, now)
    token = _new_token()
    s.add(WebSession(id_hash=token_hash(token), kind="link", created_at=now, expires_at=now + LINK_TTL))
    s.flush()
    return token


def consume_link(s: Session, token: str, now: datetime) -> bool:
    """Atomik: hanya satu pemanggil yang menang."""
    if not valid_token_format(token):
        return False
    row = s.execute(
        update(WebSession)
        .where(
            WebSession.id_hash == token_hash(token), WebSession.kind == "link",
            WebSession.revoked_at.is_(None), WebSession.expires_at > now,
        )
        .values(revoked_at=now)
        .returning(WebSession.id_hash)
    ).first()
    return row is not None


# --- sesi perangkat -----------------------------------------------------------------


def create_session(s: Session, now: datetime, user_agent: str | None) -> str:
    token = _new_token()
    s.add(WebSession(
        id_hash=token_hash(token), kind="session", created_at=now, expires_at=now + SESSION_TTL,
        last_seen_at=now, user_agent=(user_agent or "")[:120] or None,
    ))
    s.flush()
    extra = [row.id_hash for row in active_sessions(s, now)[MAX_SESSIONS:]]  # yang paling lama tidak dipakai
    if extra:
        s.execute(update(WebSession).where(WebSession.id_hash.in_(extra)).values(revoked_at=now))
    return token


def active_sessions(s: Session, now: datetime) -> list[WebSession]:
    return list(s.scalars(
        select(WebSession)
        .where(WebSession.kind == "session", WebSession.revoked_at.is_(None), WebSession.expires_at > now)
        .order_by(WebSession.last_seen_at.desc(), WebSession.created_at.desc())
        .execution_options(populate_existing=True)
    ))


def check_session(s: Session, token: str | None, now: datetime) -> tuple[WebSession, bool] | None:
    """(sesi, diperpanjang?) atau None. Diperpanjang = sliding 30 hari; pemanggil commit dan
    memasang ulang cookie."""
    if not valid_token_format(token):
        return None
    row = s.get(WebSession, token_hash(token))
    if row is None or row.kind != "session" or row.revoked_at is not None or row.expires_at <= now:
        return None
    if row.last_seen_at is not None and now - row.last_seen_at < TOUCH_EVERY:
        return row, False
    row.last_seen_at = now
    row.expires_at = now + SESSION_TTL
    s.flush()
    return row, True


def revoke_session(s: Session, id_hash: str, now: datetime) -> bool:
    row = s.execute(
        update(WebSession)
        .where(WebSession.id_hash == id_hash, WebSession.kind == "session", WebSession.revoked_at.is_(None))
        .values(revoked_at=now)
        .returning(WebSession.id_hash)
    ).first()
    return row is not None


def revoke_all(s: Session, now: datetime) -> int:
    """Cabut semua sesi dan tautan yang belum dipakai. Mengembalikan jumlah sesi aktif yang dicabut."""
    count = len(active_sessions(s, now))
    s.execute(update(WebSession).where(WebSession.revoked_at.is_(None)).values(revoked_at=now))
    return count


# --- sandi --------------------------------------------------------------------------


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode("ascii").rstrip("=")


def _unb64(value: str) -> bytes:
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


def hash_password(password: str) -> str:
    """Format `scrypt:n:r:p:salt:hash` (tanpa karakter `$` agar aman di .env dan env Vercel)."""
    if not MIN_PASSWORD_LEN <= len(password) <= MAX_PASSWORD_LEN:
        raise ValueError(f"sandi harus {MIN_PASSWORD_LEN}-{MAX_PASSWORD_LEN} karakter")
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=_SCRYPT_N, r=_SCRYPT_R, p=_SCRYPT_P, dklen=32)
    return f"scrypt:{_SCRYPT_N}:{_SCRYPT_R}:{_SCRYPT_P}:{_b64(salt)}:{_b64(digest)}"


def verify_password(password: str, stored: str) -> bool:
    """False juga bila hash tidak terbaca (gagal tertutup)."""
    if not password or len(password) > MAX_PASSWORD_LEN:
        return False
    try:
        kind, n, r, p, salt, expected = stored.strip().split(":")
        if kind != "scrypt" or not (2 <= int(n) <= 2**16 and 1 <= int(r) <= 16 and 1 <= int(p) <= 4):
            return False
        want = _unb64(expected)
        got = hashlib.scrypt(
            password.encode("utf-8"), salt=_unb64(salt), n=int(n), r=int(r), p=int(p),
            maxmem=128 * 1024 * 1024, dklen=len(want),
        )
    except (ValueError, TypeError):
        return False
    return bool(want) and hmac.compare_digest(got, want)


def password_login(s: Session, password: str, stored: str, ip: str, now: datetime) -> str:
    """'ok' | 'wrong' | 'locked'. Kunci global (pengguna tunggal): setelah MAX_FAILURES gagal dalam
    LOCK_WINDOW, semua percobaan sandi ditolak; tautan dari bot tetap bisa dipakai."""
    s.execute(text("select pg_advisory_xact_lock(:id)"), {"id": _LOGIN_LOCK_ID})
    failures = s.scalar(
        select(func.count()).select_from(WebLoginAttempt).where(WebLoginAttempt.created_at > now - LOCK_WINDOW)
    )
    if failures >= MAX_FAILURES:
        return "locked"
    if verify_password(password, stored):
        s.execute(delete(WebLoginAttempt))
        return "ok"
    s.add(WebLoginAttempt(created_at=now, ip_hash=hashlib.sha256(ip.encode("utf-8")).hexdigest()[:16]))
    s.flush()
    return "wrong"
