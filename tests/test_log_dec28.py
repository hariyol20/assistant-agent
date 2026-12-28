"""Dari log 24-27 Des 2026: balasan gagal terkirim, hapus tugas bertanggal lampau, dan "@ mknmm" berspasi."""

import httpx
import pytest
from sqlalchemy import select

from app.codes import has_code, strip_codes
from app.messaging.telegram import TelegramAdapter, TelegramError
from app.models import Task
from tests.test_backdate import rows
from tests.test_debt import at, start


def adapter(handler, sleeps):
    return TelegramAdapter("1:t", "s", client=httpx.Client(transport=httpx.MockTransport(handler)), sleep=sleeps.append)


def flaky(calls, failures, error):
    def handler(request):
        calls.append(1)
        if len(calls) <= failures:
            raise error("putus")
        return httpx.Response(200, json={"ok": True, "result": {"message_id": 7}})

    return handler


@pytest.mark.parametrize("error", [httpx.ConnectError, httpx.ConnectTimeout])
def test_gagal_tersambung_dikirim_ulang(error):
    calls, sleeps = [], []
    assert adapter(flaky(calls, 2, error), sleeps).send_text("1", "halo") == ["7"]
    assert len(calls) == 3 and sleeps == [1.0, 1.0]


def test_menyerah_setelah_tiga_kali():
    calls, sleeps = [], []
    with pytest.raises(TelegramError, match="ConnectError"):
        adapter(flaky(calls, 9, httpx.ConnectError), sleeps).send_text("1", "halo")
    assert len(calls) == 3


def test_gagal_setelah_terkirim_tidak_diulang_supaya_tidak_dobel():
    calls, sleeps = [], []
    with pytest.raises(TelegramError):
        adapter(flaky(calls, 9, httpx.ReadTimeout), sleeps).send_text("1", "halo")
    assert len(calls) == 1


def titles(factory, status="open") -> list[str]:
    with factory() as s:
        return list(s.scalars(select(Task.title).where(Task.status == status).order_by(Task.id)))


@pytest.mark.parametrize("command", [
    "Tugas tanggal 24 Desember dihapus", "hapus tugas tanggal 24", "tugas 24 des dihapus",
])
def test_hapus_tugas_menurut_tanggal_yang_sudah_lewat(session_factory, talk, command):
    talk.now = at(23, 8)
    talk("batalkan langganan grab besok @TODO")
    talk("reset kuota claude tanggal 25 Desember jam 14.00 @TODO")
    talk.now = at(25, 10)
    reply = talk(command)
    assert "Dihapus" in reply
    assert titles(session_factory) == ["Reset kuota claude"]


def test_kode_berspasi_dikenali():
    assert has_code("Makan warteg 22k @ mknmm", "MKNMM")
    assert strip_codes("Makan warteg 22k @ mknmm") == "Makan warteg 22k"


def test_kode_berspasi_masuk_pos_tanpa_terbawa_ke_nama(session_factory, talk):
    start(talk)
    talk.now = at(24, 19)
    talk("Beli listrik 100k @lain\nMakan warteg 22k @ mknmm")
    assert [(d, c, a) for d, c, a, _ in rows(session_factory)] == [
        ("Listrik", "Lain-lain", 100_000), ("Makan warteg", "Makan & Minum", 22_000)]
