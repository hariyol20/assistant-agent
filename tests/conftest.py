"""Fixture tes.

Database tes: TEST_DATABASE_URL (branch Neon "dev") dari env atau .env.
Jika kosong, tes memakai SQLite in-memory sebagai cadangan agar bisa jalan
tanpa jaringan; hasil yang sah untuk Postgres tetap dari branch "dev".
Tes TIDAK PERNAH memakai DATABASE_URL (produksi).
"""

import json
from collections.abc import Callable, Iterator
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, delete
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.config import Settings, get_settings
from app.db import get_session_factory, normalize_db_url
from app.main import app, get_adapter
from app.messaging.telegram import TelegramAdapter
from app.models import Base, ErrorLog, MessageLog, TickLog

OWNER_ID = 111
BOT_TOKEN = "123456:TEST_TOKEN_abcdef"
WEBHOOK_SECRET = "webhook_SECRET-123"
CRON_SECRET = "cron_secret_1234567890"


def _test_db_url() -> tuple[str, str]:
    env = Settings()  # membaca env + .env
    url = env.test_database_url.get_secret_value()
    prod = env.database_url.get_secret_value()
    if url and prod and normalize_db_url(url) == normalize_db_url(prod):
        pytest.exit("TEST_DATABASE_URL sama dengan DATABASE_URL (produksi). Tes dibatalkan.", 2)
    return (normalize_db_url(url), "postgres-dev") if url else ("sqlite://", "sqlite-fallback")


@pytest.fixture(scope="session")
def session_factory() -> Iterator[sessionmaker[Session]]:
    url, kind = _test_db_url()
    if kind == "sqlite-fallback":
        engine = create_engine(
            url, poolclass=StaticPool, connect_args={"check_same_thread": False}
        )
    else:
        # Pool biasa (bukan NullPool produksi) agar tes tidak membuka koneksi TLS
        # baru ke Neon untuk setiap query.
        engine = create_engine(url, pool_size=2, pool_pre_ping=True, hide_parameters=True)
    print(f"\n[tes] database: {kind}")
    Base.metadata.create_all(engine)
    yield sessionmaker(bind=engine, expire_on_commit=False)
    engine.dispose()


@pytest.fixture(autouse=True)
def _clean_tables(session_factory: sessionmaker[Session]) -> Iterator[None]:
    def wipe() -> None:
        with session_factory() as s:
            for model in (MessageLog, TickLog, ErrorLog):
                s.execute(delete(model))
            s.commit()

    wipe()
    yield
    wipe()


class FakeTelegram:
    """Pengganti api.telegram.org lewat httpx.MockTransport."""

    def __init__(self) -> None:
        self.sent: list[dict[str, Any]] = []
        self.queued: list[tuple[int, dict[str, Any]]] = []
        self.sleeps: list[float] = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        if self.queued:
            status, data = self.queued.pop(0)
            return httpx.Response(status, json=data)
        body = json.loads(request.content or b"{}")
        body["_method"] = request.url.path.rsplit("/", 1)[-1]
        self.sent.append(body)
        return httpx.Response(200, json={"ok": True, "result": {"message_id": len(self.sent)}})

    def texts(self) -> list[str]:
        return [m["text"] for m in self.sent if m["_method"] == "sendMessage"]


@pytest.fixture
def fake_tg() -> FakeTelegram:
    return FakeTelegram()


@pytest.fixture
def make_client(
    session_factory: sessionmaker[Session], fake_tg: FakeTelegram
) -> Iterator[Callable[..., TestClient]]:
    def factory(**overrides: Any) -> TestClient:
        values: dict[str, Any] = {
            "telegram_bot_token": BOT_TOKEN,
            "telegram_webhook_secret": WEBHOOK_SECRET,
            "owner_telegram_id": str(OWNER_ID),
            "cron_secret": CRON_SECRET,
            "database_url": "",
            "test_database_url": "",
        }
        values.update(overrides)
        settings = Settings(_env_file=None, **values)
        adapter = TelegramAdapter(
            settings.telegram_bot_token.get_secret_value(),
            settings.telegram_webhook_secret.get_secret_value(),
            client=httpx.Client(transport=httpx.MockTransport(fake_tg.handler)),
            sleep=fake_tg.sleeps.append,
        )
        app.dependency_overrides[get_settings] = lambda: settings
        app.dependency_overrides[get_adapter] = lambda: adapter
        app.dependency_overrides[get_session_factory] = lambda: (lambda: session_factory)
        return TestClient(app)

    yield factory
    app.dependency_overrides.clear()


@pytest.fixture
def client(make_client: Callable[..., TestClient]) -> TestClient:
    return make_client()


def tg_update(
    update_id: int,
    text: str | None = "halo",
    sender: int = OWNER_ID,
    chat_type: str = "private",
) -> dict[str, Any]:
    chat_id = sender if chat_type == "private" else -100123
    message: dict[str, Any] = {
        "message_id": update_id,
        "from": {"id": sender, "is_bot": False, "first_name": "Tes"},
        "chat": {"id": chat_id, "type": chat_type},
        "date": 1_765_000_000,
    }
    if text is None:
        message["sticker"] = {"file_id": "x"}
    else:
        message["text"] = text
    return {"update_id": update_id, "message": message}


def post_update(client: TestClient, update: dict[str, Any], secret: str | None = WEBHOOK_SECRET):
    headers = {} if secret is None else {"X-Telegram-Bot-Api-Secret-Token": secret}
    return client.post("/webhook/telegram", json=update, headers=headers)
