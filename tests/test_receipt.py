"""Scan struk: pembacaan update foto, panggilan model, validasi kode, dan alur konfirmasi."""

import json
from datetime import UTC, date, datetime

import httpx
import pytest
from sqlalchemy import select

from app.config import Settings
from app.core.agent import respond
from app.core.handler import handle_incoming
from app.finance import receipt
from app.llm.base import LLMError
from app.llm.vision import GroqVision
from app.messaging.base import IncomingMessage
from app.messaging.telegram import TelegramAdapter
from app.models import ErrorLog, Transaction
from tests.test_sprint4 import FakeAdapter

NOW = datetime(2026, 12, 18, 3, 0, tzinfo=UTC)
TODAY = date(2026, 12, 18)
SETTINGS = Settings(_env_file=None, owner_telegram_id="111", database_url="", test_database_url="")
REPORT = {"is_receipt": True, "merchant": "TOKO CONTOH MART", "total": "30.000", "date": "2026-12-17",
          "summary": "roti, sabun, kopi", "category": "Lain-lain"}


class PhotoAdapter(FakeAdapter):
    def __init__(self) -> None:
        super().__init__()
        self.downloads: list[str] = []

    def download_file(self, file_id, max_bytes):
        self.downloads.append(file_id)
        return b"\xff\xd8gambar"


class FakeVision:
    def __init__(self, result) -> None:
        self.result = result
        self.calls = 0

    def read_receipt(self, image, mime="image/jpeg"):
        self.calls += 1
        if isinstance(self.result, Exception):
            raise self.result
        return dict(self.result)


def photo(msg_id="1", sender="111", caption=None, size=40_000) -> IncomingMessage:
    return IncomingMessage(channel="telegram", msg_id=msg_id, sender_id=sender, text=None, chat_id=sender,
                           file_id="FOTO1", file_mime="image/jpeg", file_size=size, is_photo=True,
                           caption=caption)


def send(factory, adapter, vision, msg=None) -> str:
    return handle_incoming(factory, adapter, SETTINGS, msg or photo(), None, NOW, vision=vision)


def say(factory, msg_id: str, text: str) -> str:
    return respond(factory, SETTINGS, msg_id, text, None, NOW)[1]


def transactions(factory) -> list[Transaction]:
    with factory() as s:
        return list(s.scalars(select(Transaction).where(Transaction.deleted_at.is_(None))))


# --- bagian tanpa database -------------------------------------------------------------


def test_parse_update_foto_ambil_ukuran_terbesar():
    adapter = TelegramAdapter("1:t", "s")
    [m] = adapter.parse_incoming({"update_id": 1, "message": {
        "from": {"id": 111}, "chat": {"id": 111, "type": "private"}, "caption": "token listrik",
        "photo": [{"file_id": "kecil", "width": 90, "height": 120, "file_size": 1000},
                  {"file_id": "besar", "width": 960, "height": 1280, "file_size": 90_000}]}})
    assert m.is_photo and m.file_id == "besar" and m.caption == "token listrik" and m.file_mime == "image/jpeg"
    assert not m.is_voice and m.text is None


def test_gambar_sebagai_file_dianggap_foto_tapi_pdf_tidak():
    adapter = TelegramAdapter("1:t", "s")
    base = {"from": {"id": 1}, "chat": {"id": 1, "type": "private"}}
    [png] = adapter.parse_incoming({"update_id": 1, "message": base | {
        "document": {"file_id": "a", "mime_type": "image/png"}}})
    [pdf] = adapter.parse_incoming({"update_id": 2, "message": base | {
        "document": {"file_id": "b", "mime_type": "application/pdf"}}})
    assert png.is_photo and not pdf.is_photo and pdf.file_mime == "application/pdf"


def test_vision_mengirim_gambar_dan_wajib_tool():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen.update(json.loads(request.content))
        return httpx.Response(200, json={"choices": [{"message": {"tool_calls": [
            {"function": {"name": "report_receipt", "arguments": json.dumps(REPORT)}}]}}]})

    reader = GroqVision("kunci", client=httpx.Client(transport=httpx.MockTransport(handler)))
    assert reader.read_receipt(b"ABC") == REPORT
    assert seen["model"] == "qwen/qwen3.8-27b" and seen["tool_choice"] == "required"
    assert seen["messages"][1]["content"][1]["image_url"]["url"] == "data:image/jpeg;base64,QUJD"


@pytest.mark.parametrize("data", [{}, {"choices": [{"message": {"content": "halo"}}]}])
def test_vision_respons_aneh_jadi_llm_error(data):
    reader = GroqVision("kunci", client=httpx.Client(
        transport=httpx.MockTransport(lambda r: httpx.Response(200, json=data))))
    with pytest.raises(LLMError):
        reader.read_receipt(b"x")


@pytest.mark.parametrize(
    ("raw", "value"),
    [("30.000", 30_000), ("Rp 30,000", 30_000), ("30.000,00", 30_000), ("Rp30.000,-", 30_000),
     ("TOTAL: 125.500", 125_500), (45000, 45_000), ("", None), ("dua puluh", None), ("12", None),
     (True, None), ("30.000 50.000", None),
     # Bukti QRIS BCA (9 Des 2026): gaya Inggris dengan sen.
     ("18,000.00", 18_000), ("IDR 18,000.00", 18_000), ("IDR18,000.00", 18_000), ("18,000.00 IDR", 18_000),
     ("Total: IDR 1,550,000.00", 1_550_000), ("18000.00", 18_000), ("Rp18.000,00", 18_000), (18000.0, 18_000),
     (18000.5, 18_001)],
)
def test_parse_total(raw, value):
    assert receipt.parse_total(raw) == value


def test_draf_dari_laporan():
    d = receipt.draft_from_report(REPORT, "", TODAY)
    assert (d.amount, d.category, d.tx_date) == (30_000, "Lain-lain", date(2026, 12, 17))
    assert d.description == "Toko Contoh Mart (roti, sabun, kopi)"


@pytest.mark.parametrize("raw", ["2026-12-19", "2025-12-17", "17/12/2026", ""])
def test_tanggal_tidak_wajar_jadi_hari_ini(raw):
    assert receipt.draft_from_report(REPORT | {"date": raw}, "", TODAY).tx_date == TODAY


def test_caption_menang_dan_kategori_asing_diabaikan():
    d = receipt.draft_from_report(REPORT | {"category": "Mewah"}, "makan siang bareng", TODAY)
    assert d.description == "makan siang bareng" and d.category == "Makan & Minum"
    assert receipt.draft_from_report(REPORT | {"category": "Mewah"}, "", TODAY).category == "Lain-lain"


def test_tautan_di_nama_toko_dibuang():
    d = receipt.draft_from_report(REPORT | {"merchant": "Toko http://jahat.example", "summary": ""}, "", TODAY)
    assert d.description == "Toko"


QRIS = {"is_receipt": True, "merchant": "GRAB FOOD", "total": "Rp20.000", "date": "2026-06-01",
        "summary": "Pembayaran QIS Grab Food", "category": "Makan & Minum"}


def test_bukti_qris_tanpa_rincian_barang():
    d = receipt.draft_from_report(QRIS, "", TODAY)
    assert (d.description, d.amount, d.category, d.tx_date) == ("Grab Food", 20_000, "Makan & Minum", TODAY)


@pytest.mark.parametrize("raw", ["2026-12-17", "2026-12-18", "", "17/12/2026"])
def test_tanpa_peringatan_tanggal(raw):
    assert receipt.date_warning(raw, TODAY) == ""


def test_tanggal_lama_diberi_tahu(session_factory):
    box = PhotoAdapter()
    send(session_factory, box, FakeVision(QRIS))
    assert "Di struk tertulis 1 Jun 2026, jadi kutaruh di hari ini." in box.sent[0]


# --- alur lewat handler ---------------------------------------------------------------


def test_foto_tidak_langsung_disimpan_lalu_ya(session_factory):
    box = PhotoAdapter()
    assert send(session_factory, box, FakeVision(REPORT)) == "receipt"
    assert "Toko Contoh Mart" in box.sent[0] and "Rp30.000" in box.sent[0] and 'Balas "ya"' in box.sent[0]
    assert transactions(session_factory) == []
    assert "Tercatat" in say(session_factory, "2", "ya")
    [tx] = transactions(session_factory)
    assert int(tx.amount) == 30_000 and tx.tx_date == date(2026, 12, 17)
    say(session_factory, "3", "undo")
    assert transactions(session_factory) == []


def test_batal_tidak_menyimpan(session_factory):
    send(session_factory, PhotoAdapter(), FakeVision(REPORT))
    assert "nggak jadi" in say(session_factory, "2", "batal")
    say(session_factory, "3", "ya")
    assert transactions(session_factory) == []


def test_koreksi_total_dan_kategori(session_factory):
    send(session_factory, PhotoAdapter(), FakeVision(REPORT))
    assert "Rp45.000" in say(session_factory, "2", "totalnya 45rb")
    assert "(Makan & Minum)" in say(session_factory, "3", "makan")
    assert transactions(session_factory) == []
    say(session_factory, "4", "ya")
    [tx] = transactions(session_factory)
    assert int(tx.amount) == 45_000


def test_pesan_lain_membatalkan_struk(session_factory):
    send(session_factory, PhotoAdapter(), FakeVision(REPORT))
    reply = say(session_factory, "2", "kopi 18rb")
    assert "kuanggap batal" in reply
    assert [int(t.amount) for t in transactions(session_factory)] == [18_000]


def test_struk_kedua_menggantikan_yang_pertama(session_factory):
    box = PhotoAdapter()
    send(session_factory, box, FakeVision(REPORT))
    send(session_factory, box, FakeVision(REPORT | {"total": "12.000"}), photo(msg_id="2"))
    assert box.sent[1].startswith("(Struk sebelumnya belum disimpan")
    say(session_factory, "3", "ya")
    assert [int(t.amount) for t in transactions(session_factory)] == [12_000]


def test_foto_orang_lain_tidak_diunduh(session_factory):
    box, vision = PhotoAdapter(), FakeVision(REPORT)
    assert send(session_factory, box, vision, photo(sender="999")) == "ignored_sender"
    assert box.downloads == [] and vision.calls == 0


@pytest.mark.parametrize(
    ("vision", "msg", "expected"),
    [
        (None, photo(), receipt.REPLY_OFF),
        (FakeVision(REPORT), photo(size=9_000_000), receipt.REPLY_TOO_BIG),
        (FakeVision({"is_receipt": False}), photo(), receipt.REPLY_NOT_RECEIPT),
        (FakeVision(REPORT | {"total": "?"}), photo(), receipt.REPLY_NO_TOTAL),
        (FakeVision(LLMError("struk: HTTP 429")), photo(), receipt.REPLY_BUSY),
        (FakeVision(LLMError("struk: HTTP 500")), photo(), receipt.REPLY_FAILED),
    ],
)
def test_foto_tidak_terpakai(session_factory, vision, msg, expected):
    box = PhotoAdapter()
    assert send(session_factory, box, vision, msg) == "receipt_failed"
    assert box.sent == [expected] and transactions(session_factory) == []


@pytest.mark.parametrize("code", ["USD", "sgd", "Rp", "IDR", "", None])
def test_mata_uang(session_factory, code):
    box = PhotoAdapter()
    intent = send(session_factory, box, FakeVision(REPORT | {"currency": code, "total": "1,500.00"}))
    if code in ("USD", "sgd"):
        assert intent == "receipt_failed" and code.upper() in box.sent[0] and "rupiah" in box.sent[0]
    else:
        assert intent == "receipt" and "Rp1.500" in box.sent[0]


def test_koreksi_total_dengan_gaya_angka_apa_pun(session_factory):
    send(session_factory, PhotoAdapter(), FakeVision(REPORT))
    assert "Rp18.000" in say(session_factory, "2", "IDR 18,000.00")
    assert "Rp1.234.568" in say(session_factory, "3", "total 1.234.567,50")
    assert "Rp18.000" in say(session_factory, "4", "Rp 18.000,-")


def test_gagal_model_dicatat(session_factory):
    send(session_factory, PhotoAdapter(), FakeVision(LLMError("struk: HTTP 500")))
    with session_factory() as s:
        assert [e.where_ for e in s.scalars(select(ErrorLog))] == ["llm:struk"]
