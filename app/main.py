"""Entrypoint FastAPI (Vercel mendeteksi app/main.py dengan variabel `app`)."""

import sys
from pathlib import Path

# Pastikan paket `app` bisa diimpor apa pun cara runtime memuat file ini.
_ROOT = str(Path(__file__).resolve().parent.parent)
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

import hmac  # noqa: E402
import json  # noqa: E402
import logging  # noqa: E402
import time  # noqa: E402
from collections.abc import Callable  # noqa: E402
from datetime import UTC, datetime  # noqa: E402

import httpx  # noqa: E402
from fastapi import Depends, FastAPI, Header, Request  # noqa: E402
from fastapi.concurrency import run_in_threadpool  # noqa: E402
from fastapi.responses import JSONResponse  # noqa: E402

from app.config import Settings, get_settings  # noqa: E402
from app.core.handler import handle_incoming  # noqa: E402
from app.core.jobs import Outbox, run_due_jobs  # noqa: E402
from app.db import SessionFactory, get_session_factory  # noqa: E402
from app.jobs.collect import JobSearch  # noqa: E402
from app.jobs.sources import GmailImap  # noqa: E402
from app.errors import log_error, resolve_factory  # noqa: E402
from app.llm import build_llm  # noqa: E402
from app.llm.base import LLMProvider  # noqa: E402
from app.llm.transcribe import GroqTranscriber  # noqa: E402
from app.llm.vision import DEFAULT_MODEL as DEFAULT_VISION_MODEL  # noqa: E402
from app.llm.vision import GroqVision  # noqa: E402
from app.messaging.base import MessagingAdapter  # noqa: E402
from app.messaging.telegram import TelegramAdapter  # noqa: E402
from app.models import TickLog  # noqa: E402
from app.web.routes import router as dashboard_router  # noqa: E402

logging.basicConfig(level=logging.INFO)
# httpx mencatat URL permintaan (berisi token bot) di level INFO: matikan.
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)
log = logging.getLogger("assistant")

app = FastAPI(title="assistant-agent", docs_url=None, redoc_url=None, openapi_url=None)
app.include_router(dashboard_router)  # K-09: dashboard web (hanya baca)

_http_client = httpx.Client(timeout=10.0)
_llm_client = httpx.Client(timeout=get_settings().llm_timeout_seconds)


def get_adapter(settings: Settings = Depends(get_settings)) -> MessagingAdapter:
    return TelegramAdapter(
        settings.telegram_bot_token.get_secret_value(),
        settings.telegram_webhook_secret.get_secret_value(),
        client=_http_client,
    )


def get_llm(settings: Settings = Depends(get_settings)) -> LLMProvider | None:
    """None jika LLM_PROVIDER=none atau API key kosong (bot memakai pengenal pola kode)."""
    return build_llm(settings, client=_llm_client)


def get_transcriber(settings: Settings = Depends(get_settings)) -> GroqTranscriber | None:
    """Voice note butuh key Groq (apa pun LLM_PROVIDER yang dipakai untuk teks)."""
    key = settings.groq_api_key.get_secret_value()
    return GroqTranscriber(key, client=_llm_client) if key else None


def get_vision(settings: Settings = Depends(get_settings)) -> GroqVision | None:
    """Baca foto struk (model preview: bisa diganti lewat VISION_MODEL)."""
    key = settings.groq_api_key.get_secret_value()
    model = settings.vision_model.strip() or DEFAULT_VISION_MODEL
    return GroqVision(key, model, client=_llm_client) if key else None


def get_job_search(settings: Settings = Depends(get_settings),
                   llm: LLMProvider | None = Depends(get_llm)) -> JobSearch | None:
    """Sumber lowongan untuk tick (Sprint 5). Gmail hanya bila alamat + App Password terisi."""
    mail = None
    if settings.gmail_address and settings.gmail_app_password.get_secret_value():
        mail = GmailImap(settings.gmail_address, settings.gmail_app_password.get_secret_value(),
                         settings.gmail_label or "Lowongan")
    return JobSearch(llm=llm, mail=mail, http=_http_client,
                     jooble_key=settings.jooble_api_key.get_secret_value(),
                     jooble_host=settings.jooble_host or "id.jooble.org", remotive=settings.remotive_enabled)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/webhook/telegram")
async def telegram_webhook(
    request: Request,
    settings: Settings = Depends(get_settings),
    adapter: MessagingAdapter = Depends(get_adapter),
    factory_provider: Callable[[], SessionFactory] = Depends(get_session_factory),
    llm: LLMProvider | None = Depends(get_llm),
    transcriber: GroqTranscriber | None = Depends(get_transcriber),
    vision: GroqVision | None = Depends(get_vision),
) -> JSONResponse:
    raw_body = await request.body()
    if not adapter.verify_request(request.headers, raw_body):
        return JSONResponse({"ok": False}, status_code=401)
    # Proses SEBELUM membalas 200: serverless tidak menjamin kerja setelah respons.
    await run_in_threadpool(
        _process_update, raw_body, settings, adapter, factory_provider, llm, transcriber, vision
    )
    # Selalu 200 agar Telegram tidak mengulang update tanpa henti; error ada di error_log.
    return JSONResponse({"ok": True})


def _process_update(
    raw_body: bytes,
    settings: Settings,
    adapter: MessagingAdapter,
    factory_provider: Callable[[], SessionFactory],
    llm: LLMProvider | None = None,
    transcriber: GroqTranscriber | None = None,
    vision: GroqVision | None = None,
) -> None:
    session_factory: SessionFactory | None = None
    update_id = None
    try:
        payload = json.loads(raw_body)
        if not isinstance(payload, dict):
            raise ValueError("payload webhook bukan objek JSON")
        update_id = payload.get("update_id")
        session_factory = factory_provider()
        for msg in adapter.parse_incoming(payload):
            outcome = handle_incoming(
                session_factory, adapter, settings, msg, llm, transcriber=transcriber, vision=vision
            )
            log.info("update %s: %s", msg.msg_id, outcome)
    except Exception as exc:
        log_error(
            session_factory or resolve_factory(factory_provider),
            settings,
            "webhook/telegram",
            exc,
            {"update_id": update_id},
        )


def _bearer_ok(authorization: str | None, secret: str) -> bool:
    if not secret or not authorization:
        return False
    expected = f"Bearer {secret}"
    return hmac.compare_digest(authorization.encode("utf-8"), expected.encode("utf-8"))


@app.post("/internal/tick")
def internal_tick(
    authorization: str | None = Header(default=None),
    settings: Settings = Depends(get_settings),
    adapter: MessagingAdapter = Depends(get_adapter),
    factory_provider: Callable[[], SessionFactory] = Depends(get_session_factory),
    search: JobSearch | None = Depends(get_job_search),
) -> JSONResponse:
    # Vercel Schedules (target path) mengirim "Authorization: Bearer <CRON_SECRET>".
    # Pemicu eksternal cadangan cukup mengirim header yang sama.
    if not _bearer_ok(authorization, settings.cron_secret.get_secret_value()):
        return JSONResponse({"ok": False}, status_code=401)

    started_at = datetime.now(UTC)
    t0 = time.perf_counter()
    session_factory: SessionFactory | None = None
    try:
        session_factory = factory_provider()
        # Mode setup (OWNER_TELEGRAM_ID kosong): antrean diisi tapi belum dikirim ke siapa pun.
        outbox = None if settings.setup_mode else Outbox(adapter, settings.owner_telegram_id)
        with session_factory() as session:
            errors = run_due_jobs(session, started_at, outbox, search)
            session.add(
                TickLog(started_at=started_at, duration_ms=int((time.perf_counter() - t0) * 1000))
            )
            session.commit()
        for name, exc in errors:
            log_error(session_factory, settings, f"tick:{name}", exc)
        if errors:
            return JSONResponse({"ok": False}, status_code=500)
        return JSONResponse({"ok": True})
    except Exception as exc:
        log_error(session_factory or resolve_factory(factory_provider), settings, "internal/tick", exc)
        return JSONResponse({"ok": False}, status_code=500)
