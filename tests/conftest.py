"""Fixture tes.

Database tes: TEST_DATABASE_URL (branch Neon "dev") dari env atau .env, dengan
skema dari migrasi Alembic (`alembic -x target=dev upgrade head`). Tanpa
TEST_DATABASE_URL, tes yang butuh database di-skip (tidak ada lagi cadangan
SQLite: SQLite menyembunyikan bug Postgres). Tes TIDAK PERNAH memakai
DATABASE_URL (produksi).
"""

import json
from collections.abc import Callable, Iterator
from datetime import UTC, datetime
from itertools import count
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session, sessionmaker

from app.config import Settings, get_settings
from app.db import get_session_factory, normalize_db_url
from app.finance.seed import seed_defaults
from app.llm.base import LLMError, LLMProvider, LLMResult, ToolCall, ToolSpec
from app.main import app, get_adapter, get_job_search, get_llm
from app.messaging.telegram import TelegramAdapter

OWNER_ID = 111
BOT_TOKEN = "123456:TEST_TOKEN_abcdef"
WEBHOOK_SECRET = "webhook_SECRET-123"
CRON_SECRET = "cron_secret_1234567890"

# Semua tabel yang dikosongkan sebelum dan sesudah tiap tes yang memakai database.
TABLES = [
    "message_log", "tick_log", "error_log", "action_log", "transactions",
    "cycle_budgets", "budget_cycles", "categories", "settings", "task_attachments", "tasks",
    "bill_payments", "recurring_bills", "budget_alerts", "outbound_queue",
    "job_profile", "job_listings", "job_emails", "job_runs", "web_sessions", "web_login_attempts",
]
DB_FIXTURES = {"session_factory", "client", "make_client", "talk"}


def _test_db_url() -> str:
    env = Settings()  # membaca env + .env
    url = env.test_database_url.get_secret_value()
    prod = env.database_url.get_secret_value()
    if url and prod and normalize_db_url(url) == normalize_db_url(prod):
        pytest.exit("TEST_DATABASE_URL sama dengan DATABASE_URL (produksi). Tes dibatalkan.", 2)
    return normalize_db_url(url) if url else ""


def _alembic_head() -> str:
    from alembic.config import Config
    from alembic.script import ScriptDirectory

    from app.config import PROJECT_ROOT

    return ScriptDirectory.from_config(Config(str(PROJECT_ROOT / "alembic.ini"))).get_current_head()


@pytest.fixture(scope="session")
def session_factory() -> Iterator[sessionmaker[Session]]:
    url = _test_db_url()
    if not url:
        pytest.skip("TEST_DATABASE_URL kosong: tes database butuh branch Neon dev")
    # Pool biasa (bukan NullPool produksi) agar tes tidak membuka koneksi TLS baru tiap query.
    engine = create_engine(url, pool_size=2, hide_parameters=True)
    with engine.connect() as conn:
        version = conn.scalar(text("select version_num from alembic_version"))
    head = _alembic_head()
    if version != head:
        pytest.exit(f"DB dev di revisi {version}, head {head}. Jalankan: alembic -x target=dev upgrade head", 2)
    where = "postgres-lokal" if engine.url.host in ("127.0.0.1", "localhost") else "postgres-dev"
    print(f"\n[tes] database: {where}")
    yield sessionmaker(bind=engine, expire_on_commit=False)
    engine.dispose()


@pytest.fixture(autouse=True)
def _clean_tables(request: pytest.FixtureRequest) -> Iterator[None]:
    if not DB_FIXTURES & set(request.fixturenames):
        yield
        return
    factory: sessionmaker[Session] = request.getfixturevalue("session_factory")

    def reset() -> None:
        with factory() as s:
            s.execute(text(f"TRUNCATE {', '.join(TABLES)} RESTART IDENTITY CASCADE"))
            seed_defaults(s)
            s.commit()

    reset()  # cukup sebelum tes: sisa data di branch dev tidak masalah
    yield


class FakeLLM(LLMProvider):
    """LLM tiruan: antrean hasil (LLMResult atau exception) per panggilan."""

    name = "fake"

    def __init__(self) -> None:
        self.queue: list[LLMResult | Exception] = []
        self.prompts: list[str] = []
        self.systems: list[str] = []

    def push_calls(self, *calls: tuple[str, dict[str, Any]], text: str | None = None) -> None:
        self.queue.append(LLMResult([ToolCall(n, a) for n, a in calls], text))

    def complete(self, system: str, user_text: str, tools: list[ToolSpec],
                 max_tokens: int = 1024, force_tool: bool = False) -> LLMResult:
        self.prompts.append(user_text)
        self.systems.append(system)
        if not self.queue:
            raise LLMError("fake: antrean kosong")
        item = self.queue.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


@pytest.fixture
def fake_llm() -> FakeLLM:
    return FakeLLM()


# 17 Des 2026 10.00 WIB: awal siklus biasa (17 Des - 16 Jan = 31 hari).
DEFAULT_NOW = datetime(2026, 12, 17, 3, 0, tzinfo=UTC)


class Talk:
    """Kirim teks langsung ke agent (tanpa HTTP) dengan jam yang bisa diatur."""

    def __init__(self, factory: sessionmaker[Session], llm: LLMProvider | None) -> None:
        self.factory = factory
        self.llm = llm
        self.now = DEFAULT_NOW
        self.settings = Settings(_env_file=None, database_url="", test_database_url="")
        self._ids = count(1000)
        self.intents: list[str] = []

    def __call__(self, text: str) -> str:
        from app.core.agent import respond

        intent, reply = respond(self.factory, self.settings, str(next(self._ids)), text, self.llm, self.now)
        self.intents.append(intent)
        return reply


@pytest.fixture
def talk(session_factory: sessionmaker[Session]) -> Talk:
    return Talk(session_factory, None)


@pytest.fixture
def talk_llm(session_factory: sessionmaker[Session], fake_llm: FakeLLM, talk: Talk) -> Talk:
    talk.llm = fake_llm
    return talk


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
        content_type = request.headers.get("content-type", "")
        if content_type.startswith("multipart/form-data"):
            body = _parse_multipart(content_type, request.content)
        else:
            body = json.loads(request.content or b"{}")
        body["_method"] = request.url.path.rsplit("/", 1)[-1]
        self.sent.append(body)
        return httpx.Response(200, json={"ok": True, "result": {"message_id": len(self.sent)}})

    def texts(self) -> list[str]:
        return [m["text"] for m in self.sent if m["_method"] == "sendMessage"]

    def docs(self) -> list[dict[str, Any]]:
        """Dokumen terkirim: chat_id, caption, _filename, _file (bytes)."""
        return [m for m in self.sent if m["_method"] == "sendDocument"]


def _parse_multipart(content_type: str, content: bytes) -> dict[str, Any]:
    """Isi permintaan multipart/form-data (sendDocument) menjadi dict field + _filename/_file."""
    from email import message_from_bytes
    from email.policy import HTTP

    msg = message_from_bytes(f"Content-Type: {content_type}\r\n\r\n".encode() + content, policy=HTTP)
    out: dict[str, Any] = {}
    for part in msg.iter_parts():
        name = part.get_param("name", header="content-disposition")
        payload = part.get_payload(decode=True) or b""
        if part.get_filename():
            out["_filename"], out["_file"] = part.get_filename(), payload
        else:
            out[str(name)] = payload.decode("utf-8")
    return out


@pytest.fixture
def fake_tg() -> FakeTelegram:
    return FakeTelegram()


@pytest.fixture
def make_client(
    session_factory: sessionmaker[Session], fake_tg: FakeTelegram, fake_llm: FakeLLM
) -> Iterator[Callable[..., TestClient]]:
    def factory(use_llm: bool = False, job_search: Any = None, **overrides: Any) -> TestClient:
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
        app.dependency_overrides[get_llm] = lambda: (fake_llm if use_llm else None)
        # Tick di tes: tanpa sumber lowongan (jangan pernah memanggil Gmail/Remotive/Jooble sungguhan).
        app.dependency_overrides[get_job_search] = lambda: job_search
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
