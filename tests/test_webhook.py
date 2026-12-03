from sqlalchemy import func, select

from app.core.agent import HELP
from app.core.handler import REPLY_ERROR, REPLY_UNSUPPORTED
from app.models import ErrorLog, MessageLog
from tests.conftest import BOT_TOKEN, OWNER_ID, post_update, tg_update


def count(session_factory, model, *where) -> int:
    with session_factory() as s:
        return s.scalar(select(func.count()).select_from(model).where(*where))


# --- secret webhook ---------------------------------------------------------

def test_secret_benar_dibalas(client, fake_tg):
    r = post_update(client, tg_update(1, "halo"))
    assert r.status_code == 200
    assert fake_tg.texts() == [HELP]  # tanpa LLM: "halo" dijawab bantuan
    assert fake_tg.sent[0]["chat_id"] == str(OWNER_ID)


def test_secret_salah_401(client, fake_tg):
    r = post_update(client, tg_update(1), secret="salah")
    assert r.status_code == 401
    assert fake_tg.sent == []


def test_secret_hilang_401(client, fake_tg):
    r = post_update(client, tg_update(1), secret=None)
    assert r.status_code == 401
    assert fake_tg.sent == []


def test_secret_belum_disetel_menolak_semua(make_client, fake_tg):
    client = make_client(telegram_webhook_secret="")
    assert post_update(client, tg_update(1), secret="").status_code == 401
    assert fake_tg.sent == []


# --- whitelist & mode setup -------------------------------------------------

def test_pengirim_lain_diabaikan(client, fake_tg, session_factory):
    r = post_update(client, tg_update(1, "halo", sender=999))
    assert r.status_code == 200
    assert fake_tg.sent == []
    with session_factory() as s:  # isi pesan orang lain tidak disimpan
        assert s.get(MessageLog, ("telegram", "1")).body is None


def test_mode_setup_hanya_membalas_id(make_client, fake_tg):
    client = make_client(owner_telegram_id="")
    post_update(client, tg_update(1, "halo", sender=555))
    post_update(client, tg_update(2, "apa kabar", sender=777))
    assert fake_tg.texts() == ["ID kamu: 555", "ID kamu: 777"]


def test_chat_grup_diabaikan(client, fake_tg):
    assert post_update(client, tg_update(1, "halo", chat_type="group")).status_code == 200
    assert fake_tg.sent == []


def test_pesan_non_teks_belum_didukung(client, fake_tg):
    post_update(client, tg_update(1, text=None))
    assert fake_tg.texts() == [REPLY_UNSUPPORTED]


# --- idempotensi ------------------------------------------------------------

def test_update_duplikat_diproses_sekali(client, fake_tg, session_factory):
    post_update(client, tg_update(42, "halo"))
    post_update(client, tg_update(42, "halo"))
    assert fake_tg.texts() == [HELP]
    assert count(session_factory, MessageLog, MessageLog.direction == "in") == 1
    assert count(session_factory, MessageLog, MessageLog.direction == "out") == 1


def test_update_tanpa_message_diabaikan(client, fake_tg):
    r = client.post(
        "/webhook/telegram",
        json={"update_id": 5, "edited_message": {}},
        headers={"X-Telegram-Bot-Api-Secret-Token": "webhook_SECRET-123"},
    )
    assert r.status_code == 200
    assert fake_tg.sent == []


# --- pemecahan & 429 --------------------------------------------------------

def test_balasan_panjang_dipecah(make_client, fake_tg, fake_llm):
    client = make_client(use_llm=True)
    fake_llm.push_calls(text="b" * 5000)  # teks LLM dipotong 1500 karakter
    post_update(client, tg_update(1, "a" * 5000))
    assert fake_tg.texts() == ["b" * 1500]
    from app.main import get_adapter
    from app.main import app as fastapi_app

    adapter = fastapi_app.dependency_overrides[get_adapter]()
    adapter.send_text("1", "c" * 5000)
    parts = fake_tg.texts()[1:]
    assert [len(p) for p in parts] == [4096, 904]


def test_429_dicoba_ulang_sekali(client, fake_tg):
    fake_tg.queued.append(
        (429, {"ok": False, "error_code": 429, "description": "Too Many Requests", "parameters": {"retry_after": 2}})
    )
    post_update(client, tg_update(1, "halo"))
    assert fake_tg.sleeps == [2.0]
    assert fake_tg.texts() == [HELP]


# --- error_log --------------------------------------------------------------

def test_error_dicatat_dan_tetap_200(client, fake_tg, session_factory):
    fake_tg.queued.append((400, {"ok": False, "description": "Bad Request: chat not found"}))
    r = post_update(client, tg_update(1, "halo"))
    assert r.status_code == 200
    with session_factory() as s:
        rows = s.scalars(select(ErrorLog)).all()
    assert len(rows) == 1
    assert rows[0].where_ == "webhook/telegram"
    assert "chat not found" in rows[0].message
    assert BOT_TOKEN not in rows[0].message
    assert BOT_TOKEN not in str(rows[0].detail_json)


def test_body_bukan_json_dicatat(client, session_factory):
    r = client.post(
        "/webhook/telegram",
        content=b"bukan json",
        headers={"X-Telegram-Bot-Api-Secret-Token": "webhook_SECRET-123"},
    )
    assert r.status_code == 200
    assert count(session_factory, ErrorLog) == 1


def test_health(client):
    assert client.get("/health").json() == {"status": "ok"}


# --- Sprint 1 lewat webhook -------------------------------------------------------

def test_catat_pengeluaran_lewat_webhook(client, fake_tg, session_factory):
    post_update(client, tg_update(1, "makan siang 25rb, kopi 18k, parkir 2000"))
    reply = fake_tg.texts()[0]
    assert "Rp25.000" in reply and "Rp18.000" in reply and "Rp2.000" in reply
    with session_factory() as s:
        intent = s.get(MessageLog, ("telegram", "1")).intent
    assert intent == "add_transactions"


def test_error_agent_tetap_dibalas_dan_dicatat(client, fake_tg, session_factory, monkeypatch):
    import app.core.handler as handler

    def boom(*a, **k):
        raise RuntimeError("db putus")

    monkeypatch.setattr(handler, "respond", boom)
    assert post_update(client, tg_update(1, "kopi 10rb")).status_code == 200
    assert fake_tg.texts() == [REPLY_ERROR]
    with session_factory() as s:
        assert s.scalars(select(ErrorLog.where_)).all() == ["agent"]
