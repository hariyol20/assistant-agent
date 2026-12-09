"""Voice note: parsing update Telegram, panggilan transkripsi, dan alur di handler."""

from datetime import UTC, datetime

import httpx
import pytest
from sqlalchemy import select

from app.config import Settings
from app.core import voice
from app.core.handler import handle_incoming
from app.llm.base import LLMError
from app.llm.transcribe import GroqTranscriber
from app.messaging.base import IncomingMessage
from app.messaging.telegram import TelegramAdapter
from app.models import ErrorLog, MessageLog, Transaction
from tests.test_sprint4 import FakeAdapter

NOW = datetime(2026, 12, 18, 3, 0, tzinfo=UTC)
SETTINGS = Settings(_env_file=None, owner_telegram_id="111", database_url="", test_database_url="")


class VoiceAdapter(FakeAdapter):
    def __init__(self) -> None:
        super().__init__()
        self.downloads: list[str] = []

    def download_file(self, file_id, max_bytes):
        self.downloads.append(file_id)
        return b"OggS-rekaman"


class FakeTranscriber:
    def __init__(self, result: str | Exception) -> None:
        self.result = result
        self.calls = 0

    def transcribe(self, audio, filename="voice.ogg", mime="audio/ogg"):
        self.calls += 1
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


def voice_msg(msg_id: str = "1", sender: str = "111", duration: int = 4) -> IncomingMessage:
    return IncomingMessage(channel="telegram", msg_id=msg_id, sender_id=sender, text=None, chat_id=sender,
                           file_id="VOICE1", file_mime="audio/ogg", file_size=9000, is_voice=True,
                           duration=duration)


def send(factory, adapter, transcriber, msg=None) -> str:
    return handle_incoming(factory, adapter, SETTINGS, msg or voice_msg(), None, NOW, transcriber=transcriber)


def test_parse_update_voice():
    adapter = TelegramAdapter("1:t", "s")
    [m] = adapter.parse_incoming({"update_id": 7, "message": {
        "from": {"id": 111}, "chat": {"id": 111, "type": "private"},
        "voice": {"file_id": "abc", "duration": 5, "mime_type": "audio/ogg", "file_size": 1234}}})
    assert m.is_voice and m.file_id == "abc" and m.duration == 5 and m.file_size == 1234 and m.text is None


def test_transkripsi_mengirim_audio_dan_bahasa():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["path"], seen["auth"], seen["body"] = request.url.path, request.headers["authorization"], request.content
        return httpx.Response(200, json={"text": " halo "})

    t = GroqTranscriber("kunci", client=httpx.Client(transport=httpx.MockTransport(handler)))
    assert t.transcribe(b"AUDIO") == "halo"
    assert seen["path"].endswith("/audio/transcriptions") and seen["auth"] == "Bearer kunci"
    assert b"whisper-large-v3-turbo" in seen["body"] and b'name="language"' in seen["body"]
    assert b"AUDIO" in seen["body"] and b"voice.ogg" in seen["body"]


def test_transkripsi_gagal_tanpa_kunci_di_pesan():
    t = GroqTranscriber("kunci-rahasia", client=httpx.Client(
        transport=httpx.MockTransport(lambda r: httpx.Response(429, json={}))))
    with pytest.raises(LLMError) as info:
        t.transcribe(b"x")
    assert "429" in str(info.value) and "kunci-rahasia" not in str(info.value)


def test_voice_mencatat_pengeluaran(session_factory):
    box = VoiceAdapter()
    intent = send(session_factory, box, FakeTranscriber("Makan siang dua puluh lima ribu. Parkir dua ribu."))
    assert intent != "voice_failed" and box.downloads == ["VOICE1"]
    [reply] = box.sent
    assert reply.startswith('🎙️ Kedengarannya: "Makan siang 25.000, Parkir 2.000"')
    with session_factory() as s:
        assert sorted(int(t.amount) for t in s.scalars(select(Transaction))) == [2000, 25000]
        assert s.get(MessageLog, ("telegram", "1")).body == "Makan siang 25.000, Parkir 2.000"


def test_voice_dari_orang_lain_tidak_diunduh(session_factory):
    box, t = VoiceAdapter(), FakeTranscriber("apa saja")
    assert send(session_factory, box, t, voice_msg(sender="999")) == "ignored_sender"
    assert box.downloads == [] and t.calls == 0 and box.sent == []


@pytest.mark.parametrize(
    ("transcriber", "msg", "expected"),
    [
        (None, voice_msg(), voice.REPLY_OFF),
        (FakeTranscriber("x"), voice_msg(duration=500), voice.REPLY_TOO_LONG),
        (FakeTranscriber(" . "), voice_msg(), voice.REPLY_SILENT),
        (FakeTranscriber(LLMError("transkripsi: HTTP 429")), voice_msg(), voice.REPLY_FAILED),
    ],
)
def test_voice_tidak_terpakai(session_factory, transcriber, msg, expected):
    box = VoiceAdapter()
    assert send(session_factory, box, transcriber, msg) == "voice_failed"
    assert box.sent == [expected]
    with session_factory() as s:
        assert s.scalars(select(Transaction)).all() == []


def test_voice_gagal_dicatat_di_error_log(session_factory):
    send(session_factory, VoiceAdapter(), FakeTranscriber(LLMError("transkripsi: HTTP 500")))
    with session_factory() as s:
        assert [e.where_ for e in s.scalars(select(ErrorLog))] == ["llm:voice"]
