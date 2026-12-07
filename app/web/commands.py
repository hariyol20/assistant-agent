"""Perintah chat untuk dashboard (pola KODE, tanpa LLM): minta tautan masuk dan cabut semua sesi."""

import re

from app.config import Settings
from app.finance.service import Ctx
from app.web import auth

LINK_INTENT = "web_link"
LOG_PLACEHOLDER = "[tautan dashboard dikirim]"  # tautan tidak disimpan di message_log

_OPEN_RE = re.compile(r"(?:(?:buka|link|tautan|login|masuk)\s+)?(?:dashboard|dasbor)")
_LOGOUT_RE = re.compile(r"(?:keluar|logout|cabut)\s+(?:(?:dari|semua)\s+)*(?:dashboard|dasbor)(?:\s+semua)?")


def route(ctx: Ctx, text: str, settings: Settings) -> tuple[str, str] | None:
    t = " ".join(text.lower().split()).strip(" .!?")
    opening = _OPEN_RE.fullmatch(t) is not None
    if not opening and _LOGOUT_RE.fullmatch(t) is None:
        return None
    if not settings.dashboard_enabled:
        return "web", "Dashboard lagi dimatikan."
    if not opening:
        count = auth.revoke_all(ctx.session, ctx.now)
        return "web_logout", f"🔒 Semua akses dashboard dicabut ({count} perangkat)."
    base = settings.public_base_url.rstrip("/")
    if not base.startswith("https://"):
        return "web", ("Alamat dashboard belum diisi. Isi PUBLIC_BASE_URL (https://...) di env Vercel, "
                       "redeploy, lalu ketik dashboard lagi.")
    token = auth.issue_link(ctx.session, ctx.now)
    return LINK_INTENT, (
        f"🔐 Tautan masuk (sekali pakai, {int(auth.LINK_TTL.total_seconds() // 60)} menit):\n"
        f"{base}/dashboard/masuk/{token}\n\n"
        f"Setelah masuk, perangkat itu diingat 30 hari. Cukup buka {base}/dashboard\n"
        'Cabut semua akses: "keluar semua dashboard". Jangan teruskan tautan ini ke orang lain.'
    )
