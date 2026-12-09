"""Lampiran tugas: link + foto/berkas di jawaban bot, ringkasan pagi, pengingat, dan dashboard.

Jam tes: Kamis 17 Des 2026 10.00 WIB (NOW).
"""

import json
from datetime import UTC, date, datetime, time

import httpx
import pytest
from sqlalchemy import select

import app.web.routes as routes
from app.config import Settings
from app.core.handler import handle_incoming
from app.core.jobs import reminder_text
from app.finance.fmt import WIB
from app.messaging.base import IncomingMessage
from app.messaging.telegram import TelegramAdapter, TelegramError
from app.models import ErrorLog, Task, TaskAttachment
from app.tasks.attachments import (
    MAX_SEND,
    attachment_from_message,
    note_lines,
    size_text,
    take_files,
    urls_in,
)
from app.tasks.parsing import match_attach_caption, match_attachment_query
from tests.test_sprint4 import FakeAdapter
from tests.test_web import https, seed, sign_in

NOW = datetime(2026, 12, 17, 3, 0, tzinfo=UTC)
SETTINGS = Settings(_env_file=None, owner_telegram_id="111", database_url="", test_database_url="")
LINK = "https://www.starttest.com/ITDStart.aspx?SVC=a-b&res=1280x720&Json=1"


class StoredAdapter(FakeAdapter):
    def __init__(self) -> None:
        super().__init__()
        self.stored: list[tuple[str, str, str]] = []  # (jenis, file_id, caption)
        self.fail_stored = False

    def send_stored_file(self, recipient_id, kind, file_id, caption=""):
        if self.fail_stored:
            raise RuntimeError("telegram mati")
        self.stored.append((kind, file_id, caption))
        return f"s{len(self.stored)}"


def doc_msg(msg_id="1", caption=None, name="laporan.docx", kind="document", file_id="F1", **kw) -> IncomingMessage:
    mime = kw.pop("mime", "image/jpeg" if kind == "photo" else "application/msword")
    return IncomingMessage(channel="telegram", msg_id=msg_id, sender_id="111", text=None, chat_id="111",
                           file_id=file_id, file_name=None if kind == "photo" else name, file_mime=mime,
                           file_size=2048, is_photo=kind == "photo" or mime.startswith("image/"),
                           file_kind=kind, caption=caption, **kw)


def text_msg(text: str, msg_id: str) -> IncomingMessage:
    return IncomingMessage(channel="telegram", msg_id=msg_id, sender_id="111", text=text, chat_id="111")


def send(factory, adapter, msg, **kw) -> str:
    return handle_incoming(factory, adapter, SETTINGS, msg, None, NOW, **kw)


def add_task(factory, title="Registrasi sertifikat SQL AI", day=date(2026, 12, 17), clock=time(21, 0), **kw) -> int:
    with factory() as s:
        t = Task(title=title, due_date=day, status="open", **kw)
        if day and clock:
            t.due_at = datetime.combine(day, clock, tzinfo=WIB).astimezone(UTC)
        s.add(t)
        s.commit()
        return t.id


def add_att(factory, task_id, name="sertifikat.pdf", kind="document", file_id=None, mime="application/pdf",
            size=1_500_000) -> int:
    with factory() as s:
        a = TaskAttachment(task_id=task_id, kind=kind, file_id=file_id or f"FID-{name}", file_name=name,
                           mime=mime, size=size)
        s.add(a)
        s.commit()
        return a.id


def rows(factory) -> list[TaskAttachment]:
    with factory() as s:
        return list(s.scalars(select(TaskAttachment).order_by(TaskAttachment.id)))


# --- fungsi murni --------------------------------------------------------------------


def test_urls_in_hanya_http_https_tanpa_tanda_baca():
    assert urls_in(f"buka {LINK}, ya") == [LINK]
    assert urls_in("javascript:alert(1) file:///etc/passwd ftp://x") == []
    assert urls_in("lihat (https://a.com/x).") == ["https://a.com/x"]


def test_note_lines_membedakan_link_dan_catatan():
    assert note_lines(f"bawa laptop\n{LINK}\n\n  ") == [("note", "bawa laptop"), ("link", LINK)]
    assert len(note_lines("\n".join(f"baris {i}" for i in range(10)))) == 4
    assert note_lines(None) == [] and note_lines("") == []
    assert len(note_lines("x" * 900)[0][1]) == 300


@pytest.mark.parametrize(("n", "text"), [(None, ""), (500, "1 KB"), (150_000, "146 KB"), (1_500_000, "1,4 MB")])
def test_size_text(n, text):
    assert size_text(n) == text


@pytest.mark.parametrize(
    ("caption", "target"),
    [
        ("untuk tugas registrasi sertifikat", "registrasi sertifikat"),
        ("Lampirkan ke tugas ujian data analyst", "ujian data analyst"),
        ("simpan file ini di tugas ujian", "ujian"),
        ("tambahkan foto ke tugas meeting klien", "meeting klien"),
        ("lampiran tugas ujian", "ujian"),
        ("tugas: ujian", "ujian"),
        ("ke tugas ujian", "ujian"),
    ],
)
def test_match_attach_caption(caption, target):
    assert match_attach_caption(caption) == target


@pytest.mark.parametrize("caption", [None, "", "makan siang", "struk indomaret", "tugas", "untuk tugas", "cv saya"])
def test_bukan_keterangan_lampiran(caption):
    assert match_attach_caption(caption) is None


@pytest.mark.parametrize(
    ("text", "target"),
    [("lampiran ujian", "ujian"), ("kirim lampiran tugas ujian data analyst", "ujian data analyst"),
     ("lihat lampiran registrasi?", "registrasi")],
)
def test_match_attachment_query(text, target):
    assert match_attachment_query(text) == target


def test_attachment_from_message():
    msg = doc_msg(kind="photo")
    att = attachment_from_message(msg, date(2026, 12, 17))
    assert att["kind"] == "photo" and att["name"] == "foto-20261217.jpg" and att["file_id"] == "F1"
    assert attachment_from_message(doc_msg(name="a.xlsx"), date(2026, 12, 17))["name"] == "a.xlsx"
    assert attachment_from_message(text_msg("halo", "1"), date(2026, 12, 17)) is None
    voice = IncomingMessage("telegram", "1", "111", None, file_id="V", is_voice=True, file_kind=None)
    assert attachment_from_message(voice, date(2026, 12, 17)) is None


def test_parse_update_file_kind():
    adapter = TelegramAdapter("1:t", "s")
    base = {"from": {"id": 1}, "chat": {"id": 1, "type": "private"}}
    [photo] = adapter.parse_incoming({"update_id": 1, "message": base | {
        "photo": [{"file_id": "p", "width": 9, "height": 9, "file_size": 5}]}})
    [doc] = adapter.parse_incoming({"update_id": 2, "message": base | {
        "document": {"file_id": "d", "file_name": "a.xlsx", "mime_type": "application/vnd.ms-excel"}}})
    [voice] = adapter.parse_incoming({"update_id": 3, "message": base | {"voice": {"file_id": "v", "duration": 3}}})
    [text] = adapter.parse_incoming({"update_id": 4, "message": base | {"text": "halo"}})
    assert (photo.file_kind, doc.file_kind, voice.file_kind, text.file_kind) == ("photo", "document", None, None)


@pytest.mark.parametrize(("kind", "method", "field"), [("photo", "sendPhoto", "photo"),
                                                       ("document", "sendDocument", "document")])
def test_send_stored_file(kind, method, field):
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["path"], seen["body"] = request.url.path, json.loads(request.content)
        return httpx.Response(200, json={"ok": True, "result": {"message_id": 9}})

    adapter = TelegramAdapter("1:t", "s", client=httpx.Client(transport=httpx.MockTransport(handler)))
    assert adapter.send_stored_file("5", kind, "FID", "📎 Ujian") == "9"
    assert seen["path"].endswith("/" + method)
    assert seen["body"] == {"chat_id": "5", field: "FID", "caption": "📎 Ujian"}


# --- melampirkan lewat bot ---------------------------------------------------------------


def test_foto_dengan_keterangan_tugas_dilampirkan_dan_bisa_undo(session_factory, talk):
    add_task(session_factory)
    box = StoredAdapter()
    assert send(session_factory, box, doc_msg(kind="photo", caption="untuk tugas registrasi sertifikat")) == "task_attach"
    assert "Lampiran ditambahkan ke: Registrasi sertifikat SQL AI" in box.sent[0] and "foto-" in box.sent[0]
    [att] = rows(session_factory)
    assert (att.kind, att.file_id) == ("photo", "F1")
    assert "Lampiran dilepas" in talk("undo")
    assert rows(session_factory) == []


def test_berkas_yang_sama_tidak_dilampirkan_dua_kali(session_factory):
    add_task(session_factory)
    box = StoredAdapter()
    msg = doc_msg(caption="ke tugas registrasi")
    send(session_factory, box, msg)
    send(session_factory, box, doc_msg(msg_id="2", caption="ke tugas registrasi"))
    assert "sudah terlampir" in box.sent[1] and len(rows(session_factory)) == 1


def test_berkas_word_tanpa_keterangan_ditanya_lalu_dilampirkan(session_factory):
    add_task(session_factory)
    box = StoredAdapter()
    assert send(session_factory, box, doc_msg()) == "task_attach_offer"
    assert "laporan.docx mau dilampirkan ke tugas yang mana" in box.sent[0]
    assert rows(session_factory) == []
    assert send(session_factory, box, text_msg("tugas registrasi sertifikat", "2")) == "task_attach"
    [att] = rows(session_factory)
    assert att.file_name == "laporan.docx"


def test_jawab_batal_tidak_melampirkan(session_factory):
    add_task(session_factory)
    box = StoredAdapter()
    send(session_factory, box, doc_msg())
    send(session_factory, box, text_msg("batal", "2"))
    assert rows(session_factory) == [] and "nggak jadi dilampirkan" in box.sent[-1]


def test_pesan_lain_tidak_dibajak_pertanyaan_lampiran(session_factory):
    add_task(session_factory)
    box = StoredAdapter()
    send(session_factory, box, doc_msg())
    send(session_factory, box, text_msg("kopi 18rb", "2"))
    assert rows(session_factory) == []
    assert "kuanggap batal" in box.sent[-1] or "Tercatat" in box.sent[-1]


def test_tugas_kembar_ditanya_dulu_lalu_lampiran_menempel(session_factory):
    add_task(session_factory, "Laporan bulanan", date(2026, 12, 18))
    add_task(session_factory, "Laporan mingguan", date(2026, 12, 19))
    box = StoredAdapter()
    send(session_factory, box, doc_msg(caption="untuk tugas laporan"))
    assert "Ada 2 tugas yang cocok. Yang mana mau diberi lampiran?" in box.sent[0]
    send(session_factory, box, text_msg("2", "2"))
    [att] = rows(session_factory)
    with session_factory() as s:
        assert s.get(Task, att.task_id).title == "Laporan mingguan"


def test_foto_bukan_struk_ditawarkan_sebagai_lampiran(session_factory):
    from tests.test_receipt import FakeVision

    add_task(session_factory)
    box = StoredAdapter()
    box.download_file = lambda file_id, max_bytes: b"\xff\xd8x"  # type: ignore[method-assign]
    assert send(session_factory, box, doc_msg(kind="photo"), vision=FakeVision({"is_receipt": False})) == "task_attach_offer"
    assert "bukan struk" in box.sent[0] and "dilampirkan ke tugas yang mana" in box.sent[0]


def test_foto_struk_tetap_struk(session_factory):
    from tests.test_receipt import REPORT, FakeVision

    box = StoredAdapter()
    box.download_file = lambda file_id, max_bytes: b"\xff\xd8x"  # type: ignore[method-assign]
    assert send(session_factory, box, doc_msg(kind="photo"), vision=FakeVision(REPORT)) == "receipt"
    assert rows(session_factory) == []


# --- tampil di jawaban bot -----------------------------------------------------------------


def test_tugas_hari_ini_memuat_link_catatan_dan_mengirim_ulang_berkas(session_factory):
    tid = add_task(session_factory, notes=f"{LINK}\nbawa KTP")
    add_att(session_factory, tid, "sertifikat.pdf", "document", "FID-PDF")
    add_att(session_factory, tid, "foto-20261217.jpg", "photo", "FID-IMG", "image/jpeg", 90_000)
    box = StoredAdapter()
    send(session_factory, box, text_msg("tugas hari ini", "9"))
    reply = box.sent[0]
    assert f"🔗 {LINK}" in reply and "📝 bawa KTP" in reply
    assert "📎 sertifikat.pdf (1,4 MB)" in reply and "📎 foto-20261217.jpg (88 KB)" in reply
    assert box.stored == [("document", "FID-PDF", "📎 Registrasi sertifikat SQL AI"),
                          ("photo", "FID-IMG", "📎 Registrasi sertifikat SQL AI")]


def test_tugas_besok_dan_minggu_ini_juga(session_factory):
    tid = add_task(session_factory, "Ujian", date(2026, 12, 18), notes=LINK)
    add_att(session_factory, tid, "kartu.pdf")
    for text in ("tugas besok", "minggu ini ada apa"):
        box = StoredAdapter()
        send(session_factory, box, text_msg(text, text))
        assert f"🔗 {LINK}" in box.sent[0] and "📎 kartu.pdf" in box.sent[0], text
        assert [f[1] for f in box.stored] == ["FID-kartu.pdf"], text


def test_tugas_belum_selesai_memuat_lampiran(session_factory):
    tid = add_task(session_factory, "Tanpa tanggal", None, None, notes="catatan penting")
    add_att(session_factory, tid, "a.xlsx")
    box = StoredAdapter()
    send(session_factory, box, text_msg("tugas yang belum selesai", "9"))
    assert "📝 catatan penting" in box.sent[0] and "📎 a.xlsx" in box.sent[0] and len(box.stored) == 1


def test_berkas_dibatasi_lima_sisanya_diberi_tahu(session_factory):
    tid = add_task(session_factory)
    for i in range(MAX_SEND + 2):
        add_att(session_factory, tid, f"berkas{i}.pdf")
    box = StoredAdapter()
    send(session_factory, box, text_msg("tugas hari ini", "9"))
    assert len(box.stored) == MAX_SEND
    assert "…dan 2 lampiran lagi" in box.sent[0] and 'ketik "lampiran' in box.sent[0]


def test_perintah_lampiran_mengirim_semuanya(session_factory):
    tid = add_task(session_factory, notes=LINK)
    for i in range(MAX_SEND + 2):
        add_att(session_factory, tid, f"berkas{i}.pdf")
    box = StoredAdapter()
    assert send(session_factory, box, text_msg("lampiran registrasi", "9")) == "task_attachments"
    assert f"🔗 {LINK}" in box.sent[0] and len(box.stored) == MAX_SEND + 2


def test_perintah_lampiran_tugas_tanpa_lampiran_dan_tak_ada(session_factory):
    add_task(session_factory)
    box = StoredAdapter()
    send(session_factory, box, text_msg("lampiran registrasi", "9"))
    assert "belum ada link atau lampiran" in box.sent[0] and box.stored == []
    send(session_factory, box, text_msg("lampiran tidak ada", "10"))
    assert "nggak nemu tugas" in box.sent[1]


def test_gagal_kirim_ulang_dicatat_dan_diberi_tahu(session_factory):
    tid = add_task(session_factory)
    add_att(session_factory, tid, "a.pdf")
    box = StoredAdapter()
    box.fail_stored = True
    send(session_factory, box, text_msg("tugas hari ini", "9"))
    assert "(Lampiran a.pdf gagal dikirim ulang.)" in box.sent[-1]
    with session_factory() as s:
        assert [e.where_ for e in s.scalars(select(ErrorLog))] == ["agent:lampiran"]


def test_tanpa_lampiran_jawaban_tidak_berubah(session_factory):
    add_task(session_factory)
    box = StoredAdapter()
    send(session_factory, box, text_msg("tugas hari ini", "9"))
    assert "🔗" not in box.sent[0] and "📎" not in box.sent[0] and box.stored == []


def test_antrean_berkas_tidak_bocor_antar_pesan(session_factory):
    tid = add_task(session_factory)
    add_att(session_factory, tid, "a.pdf")
    box = StoredAdapter()
    send(session_factory, box, text_msg("tugas hari ini", "9"))
    assert len(box.stored) == 1 and take_files() == []
    send(session_factory, box, text_msg("halo apa kabar", "10"))
    assert len(box.stored) == 1


# --- pengingat dan ringkasan pagi -----------------------------------------------------------


def test_pengingat_memuat_link_dan_nama_berkas(session_factory):
    tid = add_task(session_factory, "Ujian data analyst", date(2026, 12, 17), time(20, 0), notes=LINK)
    att = add_att(session_factory, tid, "kartu.pdf")
    with session_factory() as s:
        t = s.get(Task, tid)
        text = reminder_text(t, datetime(2026, 12, 17, 12, 0, tzinfo=UTC), list(s.scalars(select(TaskAttachment))))
    assert text.startswith("⏰ ") and f"🔗 {LINK}" in text and "📎 kartu.pdf" in text and att


def test_ringkasan_pagi_memuat_link_tugas(session_factory):
    from tests.test_sprint4 import tick, w

    tid = add_task(session_factory, "Ujian", date(2026, 12, 18), time(20, 0), notes=LINK)
    add_att(session_factory, tid, "kartu.pdf")
    box = FakeAdapter()
    [msg] = tick(session_factory, w(18, 5, 13), box)
    assert f"🔗 {LINK}" in msg and "📎 kartu.pdf" in msg


# --- dashboard ---------------------------------------------------------------------------------


class FakeFiles:
    """Pengganti TelegramAdapter di rute lampiran."""

    def __init__(self, data: bytes | None = b"ISI-BERKAS", error: Exception | None = None) -> None:
        self.data, self.error = data, error
        self.asked: list[str] = []

    def download_file(self, file_id: str, max_bytes: int):
        self.asked.append(file_id)
        if self.error:
            raise self.error
        return self.data


@pytest.fixture
def web(make_client, session_factory):
    client = https(make_client(public_base_url="https://bot.example.test"))
    seed(session_factory)
    sign_in(client, session_factory)
    return client


def seed_task(session_factory, notes=None) -> int:
    from app.finance.fmt import today_wib

    return add_task(session_factory, "Ujian sertifikasi", today_wib(datetime.now(UTC)), time(20, 0), notes=notes)


def test_dashboard_menampilkan_link_catatan_dan_lampiran(web, session_factory):
    tid = seed_task(session_factory, notes=f"{LINK}\nbawa KTP <b>penting</b>")
    pdf = add_att(session_factory, tid, "kartu ujian.pdf", size=250_000)
    img = add_att(session_factory, tid, "foto.jpg", "photo", "FID-IMG", "image/jpeg", 40_000)
    html = web.get("/dashboard/tugas").text
    assert f'href="{LINK.replace("&", "&amp;")}"' in html and 'rel="noopener noreferrer"' in html
    assert "bawa KTP &lt;b&gt;penting&lt;/b&gt;" in html and "<b>penting</b>" not in html
    assert f'href="/dashboard/lampiran/{pdf}"' in html and "kartu ujian.pdf" in html and "244 KB" in html
    assert f'<img class="att-img" src="/dashboard/lampiran/{img}"' in html
    assert "img-src 'self' data:" in web.get("/dashboard/tugas").headers["content-security-policy"]


def test_dashboard_hanya_link_http_dan_pencarian_ikut_menampilkan(web, session_factory):
    tid = seed_task(session_factory, notes="javascript:alert(1) dan https://aman.example/x")
    add_att(session_factory, tid, "a.xlsx")
    for page in ("/dashboard/tugas", "/dashboard/tugas/cari?q=ujian"):
        html = web.get(page).text
        assert 'href="https://aman.example/x"' in html and 'href="javascript' not in html, page
        assert "a.xlsx" in html, page


def test_foto_inline_dibatasi_sisanya_tautan(web, session_factory):
    tid = seed_task(session_factory)
    for i in range(8):
        add_att(session_factory, tid, f"f{i}.jpg", "photo", f"F{i}", "image/jpeg")
    html = web.get("/dashboard/tugas").text
    assert html.count('class="att-img"') == 6 and html.count('class="att"') == 2


def test_rute_lampiran_foto_tampil_di_tempat(web, session_factory, monkeypatch):
    tid = seed_task(session_factory)
    img = add_att(session_factory, tid, "foto.jpg", "photo", "FID-IMG", "image/jpeg")
    files = FakeFiles(b"\xff\xd8\xff-jpeg")
    monkeypatch.setattr(routes, "make_adapter", lambda settings: files)
    r = web.get(f"/dashboard/lampiran/{img}")
    assert r.status_code == 200 and r.content == b"\xff\xd8\xff-jpeg" and files.asked == ["FID-IMG"]
    assert r.headers["content-type"] == "image/jpeg" and "content-disposition" not in r.headers
    assert r.headers["x-content-type-options"] == "nosniff" and "sandbox" in r.headers["content-security-policy"]


@pytest.mark.parametrize("mime", ["application/pdf", "text/html", "image/svg+xml"])
def test_rute_lampiran_berkas_lain_dipaksa_unduh(web, session_factory, monkeypatch, mime):
    tid = seed_task(session_factory)
    att = add_att(session_factory, tid, 'lap"oran <1>.html', "document", "FID", mime)
    monkeypatch.setattr(routes, "make_adapter", lambda settings: FakeFiles(b"<script>alert(1)</script>"))
    r = web.get(f"/dashboard/lampiran/{att}")
    assert r.status_code == 200 and r.headers["content-type"] == "application/octet-stream"
    disposition = r.headers["content-disposition"]
    assert disposition.startswith('attachment; filename="lap_oran__1_.html"') and "filename*=UTF-8''" in disposition
    assert '"' not in disposition.split("filename*=")[1]


def test_rute_lampiran_terlalu_besar_dan_gagal_dan_tak_ada(web, session_factory, monkeypatch):
    tid = seed_task(session_factory)
    att = add_att(session_factory, tid, "besar.pdf")
    monkeypatch.setattr(routes, "make_adapter", lambda settings: FakeFiles(None))
    r = web.get(f"/dashboard/lampiran/{att}")
    assert r.status_code == 413 and "terlalu besar" in r.text and 'lampiran &lt;judul tugas&gt;' in r.text
    monkeypatch.setattr(routes, "make_adapter",
                        lambda settings: FakeFiles(error=TelegramError("getFile: HTTP 400 file is too big")))
    r = web.get(f"/dashboard/lampiran/{att}")
    assert r.status_code == 502 and "besar.pdf" in r.text
    with session_factory() as s:
        assert [e.where_ for e in s.scalars(select(ErrorLog))] == ["web:lampiran"]
    for bad in ("999999", "abc", "-1", "1" * 20):
        assert web.get(f"/dashboard/lampiran/{bad}").status_code == 404


def test_rute_lampiran_butuh_sesi(make_client, session_factory):
    client = https(make_client())
    assert client.get("/dashboard/lampiran/1").status_code == 401
