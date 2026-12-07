import httpx
import pytest

from app.config import Settings
from app.db import normalize_db_url
from app.errors import redact
from app.messaging.telegram import TelegramAdapter, TelegramError, split_text


def test_split_pendek_tidak_dipecah():
    assert split_text("halo") == ["halo"]
    assert split_text("a" * 4096) == ["a" * 4096]


def test_split_tanpa_baris_baru():
    parts = split_text("a" * 9000)
    assert [len(p) for p in parts] == [4096, 4096, 808]


def test_split_utamakan_baris_baru():
    text = "x" * 3000 + "\n" + "y" * 3000
    assert split_text(text) == ["x" * 3000, "y" * 3000]


def test_error_jaringan_tidak_membocorkan_token():
    token = "999:RAHASIA_SEKALI"

    def boom(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError(f"gagal ke {request.url}")

    adapter = TelegramAdapter(token, "s", client=httpx.Client(transport=httpx.MockTransport(boom)))
    with pytest.raises(TelegramError) as info:
        adapter.send_text("1", "halo")
    assert token not in str(info.value)
    assert info.value.__suppress_context__


def test_429_terlalu_lama_tidak_ditunggu():
    sleeps: list[float] = []

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(429, json={"ok": False, "parameters": {"retry_after": 30}})

    adapter = TelegramAdapter(
        "1:t", "s", client=httpx.Client(transport=httpx.MockTransport(handler)), sleep=sleeps.append
    )
    with pytest.raises(TelegramError):
        adapter.send_text("1", "halo")
    assert sleeps == []


def test_redact_menyensor_semua_rahasia():
    s = Settings(
        _env_file=None,
        telegram_bot_token="tok123",
        cron_secret="cron456",
        database_url="postgresql://user:pw_rahasia@host-pooler/db?sslmode=require",
    )
    out = redact("tok123 cron456 pw_rahasia", s)
    assert "tok123" not in out and "cron456" not in out and "pw_rahasia" not in out


def test_normalize_db_url():
    assert normalize_db_url("postgresql://u:p@h/db").startswith("postgresql+psycopg://")
    assert normalize_db_url("postgres://u:p@h/db").startswith("postgresql+psycopg://")
    assert normalize_db_url("postgresql+psycopg://u:p@h/db") == "postgresql+psycopg://u:p@h/db"


# --- sendDocument (K-09 ekspor CSV) ---------------------------------------------------


def _doc_adapter(handler, sleeps=None):
    return TelegramAdapter("1:t", "s", client=httpx.Client(transport=httpx.MockTransport(handler)),
                           sleep=(sleeps.append if sleeps is not None else (lambda s: None)))


def test_send_document_multipart():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = request.url.path
        seen["ct"] = request.headers["content-type"]
        seen["body"] = request.content
        return httpx.Response(200, json={"ok": True, "result": {"message_id": 77}})

    assert _doc_adapter(handler).send_document("5", "a.csv", b"\xef\xbb\xbfid;x\r\n", "x" * 2000) == "77"
    assert seen["url"].endswith("/sendDocument") and seen["ct"].startswith("multipart/form-data")
    assert b'filename="a.csv"' in seen["body"] and b"id;x" in seen["body"]
    assert b"x" * 1024 in seen["body"] and b"x" * 1025 not in seen["body"]  # caption dipotong 1024


def test_send_document_429_dicoba_ulang_sekali():
    calls, sleeps = [], []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(1)
        if len(calls) == 1:
            return httpx.Response(429, json={"ok": False, "parameters": {"retry_after": 2}})
        return httpx.Response(200, json={"ok": True, "result": {"message_id": 5}})

    assert _doc_adapter(handler, sleeps).send_document("5", "a.csv", b"x") == "5"
    assert len(calls) == 2 and sleeps == [2.0]


def test_send_document_error_tanpa_token():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError(f"gagal ke {request.url}")

    with pytest.raises(TelegramError) as info:
        _doc_adapter(handler).send_document("5", "a.csv", b"x")
    assert "1:t" not in str(info.value)
