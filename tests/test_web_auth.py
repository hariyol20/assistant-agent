"""Tautan sekali pakai, sesi perangkat, dan sandi dashboard."""

from datetime import timedelta

import pytest
from sqlalchemy import func, select

from app.models import WebLoginAttempt, WebSession
from app.web import auth

from .conftest import DEFAULT_NOW

NOW = DEFAULT_NOW
PASSWORD = "sandi-panjang-sekali"


# --- tanpa database -----------------------------------------------------------------

def test_hash_dan_verifikasi_sandi():
    stored = auth.hash_password(PASSWORD)
    assert stored.startswith("scrypt:") and "$" not in stored and PASSWORD not in stored
    assert auth.verify_password(PASSWORD, stored)
    assert not auth.verify_password(PASSWORD + "x", stored)
    assert not auth.verify_password("", stored)
    assert auth.hash_password(PASSWORD) != stored  # salt acak


@pytest.mark.parametrize("stored", ["", "rahasia", "scrypt:1:1:1:a:b", "scrypt:99999999:8:1:aa:bb", "md5:1:2:3:4:5"])
def test_hash_rusak_ditolak(stored):
    assert not auth.verify_password(PASSWORD, stored)


def test_sandi_pendek_ditolak():
    with pytest.raises(ValueError):
        auth.hash_password("pendek")


@pytest.mark.parametrize("token", [None, "", "abc", "a" * 65, "a" * 39 + "!", "../" * 20])
def test_format_token_salah_tidak_menyentuh_db(token):
    assert not auth.valid_token_format(token)
    assert auth.consume_link(None, token, NOW) is False  # session None: kalau menyentuh DB, meledak
    assert auth.check_session(None, token, NOW) is None


# --- database -----------------------------------------------------------------------

def test_tautan_sekali_pakai(session_factory):
    with session_factory() as s:
        token = auth.issue_link(s, NOW)
        s.commit()
        assert s.get(WebSession, auth.token_hash(token)).kind == "link"
        assert s.get(WebSession, token) is None  # token asli tidak disimpan
        assert auth.consume_link(s, token, NOW + timedelta(minutes=9))
        assert not auth.consume_link(s, token, NOW + timedelta(minutes=9))
        assert auth.check_session(s, token, NOW) is None  # tautan bukan sesi


def test_tautan_kedaluwarsa(session_factory):
    with session_factory() as s:
        token = auth.issue_link(s, NOW)
        assert not auth.consume_link(s, token, NOW + timedelta(minutes=10))


def test_sesi_sliding_30_hari(session_factory):
    with session_factory() as s:
        token = auth.create_session(s, NOW, "Mozilla/5.0 Android Chrome" + "x" * 500)
        row, refreshed = auth.check_session(s, token, NOW + timedelta(minutes=30))
        assert not refreshed and len(row.user_agent) == 120
        row, refreshed = auth.check_session(s, token, NOW + timedelta(days=29))
        assert refreshed and row.expires_at == NOW + timedelta(days=59)
        assert auth.check_session(s, token, NOW + timedelta(days=58)) is not None
        assert auth.check_session(s, token, NOW + timedelta(days=200)) is None


def test_maksimal_lima_perangkat(session_factory):
    with session_factory() as s:
        tokens = [auth.create_session(s, NOW + timedelta(minutes=i), f"ua{i}") for i in range(7)]
        s.commit()
        later = NOW + timedelta(minutes=10)
        assert len(auth.active_sessions(s, later)) == auth.MAX_SESSIONS
        assert auth.check_session(s, tokens[0], later) is None
        assert auth.check_session(s, tokens[-1], later) is not None


def test_cabut_satu_dan_semua(session_factory):
    with session_factory() as s:
        a, b = auth.create_session(s, NOW, "a"), auth.create_session(s, NOW, "b")
        link = auth.issue_link(s, NOW)
        assert auth.revoke_session(s, auth.token_hash(a), NOW)
        assert not auth.revoke_session(s, auth.token_hash(a), NOW)
        s.commit()
        assert auth.check_session(s, a, NOW) is None
        assert auth.revoke_all(s, NOW) == 1
        s.commit()
    with session_factory() as s:
        assert auth.check_session(s, b, NOW) is None
        assert not auth.consume_link(s, link, NOW)  # tautan yang belum dipakai ikut mati


def test_pembersihan_baris_lama(session_factory):
    with session_factory() as s:
        auth.issue_link(s, NOW)
        s.add(WebLoginAttempt(created_at=NOW))
        s.commit()
        auth.issue_link(s, NOW + timedelta(days=2))
        s.commit()
        assert s.scalar(select(func.count()).select_from(WebSession)) == 1
        assert s.scalar(select(func.count()).select_from(WebLoginAttempt)) == 0


def test_kunci_setelah_lima_gagal_lalu_lepas(session_factory):
    stored = auth.hash_password(PASSWORD)

    def attempt(password: str, when) -> str:
        with session_factory() as s:
            result = auth.password_login(s, password, stored, "1.2.3.4", when)
            s.commit()
        return result

    assert [attempt("salah-salah-salah", NOW) for _ in range(5)] == ["wrong"] * 5
    assert attempt(PASSWORD, NOW + timedelta(minutes=1)) == "locked"
    assert attempt("salah-salah-salah", NOW + timedelta(minutes=2)) == "locked"  # tidak memperpanjang kunci
    assert attempt(PASSWORD, NOW + timedelta(minutes=16)) == "ok"
    with session_factory() as s:
        assert s.scalar(select(func.count()).select_from(WebLoginAttempt)) == 0
