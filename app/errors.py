"""Pencatatan error ke tabel error_log, dengan rahasia disensor."""

import logging
import traceback
from collections.abc import Callable
from typing import Any

from app.config import Settings
from app.db import SessionFactory
from app.models import ErrorLog

log = logging.getLogger("assistant")


def redact(text: str, settings: Settings) -> str:
    for secret in settings.secret_values():
        text = text.replace(secret, "***")
    return text


def log_error(
    session_factory: SessionFactory | None,
    settings: Settings,
    where: str,
    exc: BaseException,
    detail: dict[str, Any] | None = None,
) -> None:
    """Catat exception. Tidak pernah melempar exception lagi."""
    message = redact(f"{type(exc).__name__}: {exc}", settings)[:1000]
    tb = redact("".join(traceback.format_exception(exc)), settings)[-4000:]
    log.error("error di %s: %s", where, type(exc).__name__)
    if session_factory is None:
        return
    try:
        with session_factory() as session:
            session.add(
                ErrorLog(where_=where, message=message, detail_json={**(detail or {}), "traceback": tb})
            )
            session.commit()
    except Exception as exc2:  # DB sendiri bermasalah: cukup log runtime
        log.error("gagal menulis error_log (%s): %s", where, type(exc2).__name__)


def resolve_factory(provider: Callable[[], SessionFactory]) -> SessionFactory | None:
    """Ambil sessionmaker tanpa melempar; None bila DB belum bisa dipakai."""
    try:
        return provider()
    except Exception:
        return None
