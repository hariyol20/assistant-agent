from sqlalchemy import func, select

from app.core.handler import REPLY_UNSUPPORTED
from app.models import ErrorLog, MessageLog
from tests.conftest import BOT_TOKEN, OWNER_ID, post_update, tg_update


def count(session_factory, model, *where) -> int:
    with session_factory() as s:
        return s.scalar(select(func.count()).select_from(model).where(*where))


# --- secret webhook ---------------------------------------------------------

def test_secret_benar_dibalas_echo(client, fake_tg):
    r = post_update(client, tg_update(1, "halo"))
    assert r.status_code == 200
    assert fake_tg.texts() == ["echo: halo"]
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
    assert fake_tg.texts() == ["echo: halo"]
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

def test_pesan_panjang_dipecah(client, fake_tg):
    text = "a" * 5000
    post_update(client, tg_update(1, text))
    parts = fake_tg.texts()
    assert len(parts) == 2
    assert all(len(p) <= 4096 for p in parts)
    assert "".join(parts) == "echo: " + text


def test_429_dicoba_ulang_sekali(client, fake_tg):
    fake_tg.queued.append(
        (429, {"ok": False, "error_code": 429, "description": "Too Many Requests", "parameters": {"retry_after": 2}})
    )
    post_update(client, tg_update(1, "halo"))
    assert fake_tg.sleeps == [2.0]
    assert fake_tg.texts() == ["echo: halo"]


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
