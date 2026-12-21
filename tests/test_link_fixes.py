"""Salah baca dari log 21 Des 2026: angka di link, "ganti link", "... selesai", dan "batalkan" di judul."""

from sqlalchemy import select

from app.finance.parsing import find_amounts
from app.models import Task, Transaction
from tests.test_debt import at, start

OLD = "https://wsr.pearsonvue.com/testtaker?conversationId=1001230"
NEW = "https://wsr.pearsonvue.com/testtaker?conversationId=1006664"


def tasks(factory) -> list[Task]:
    with factory() as s:
        return list(s.scalars(select(Task).where(Task.status != "cancelled").order_by(Task.id)))


def test_angka_di_dalam_link_bukan_nominal():
    assert find_amounts(f"ganti link ujian dengan link berikut {NEW}") == []
    assert [a.value for a in find_amounts(f"parkir 2rb dan link {NEW}")] == [2000]


def test_ganti_link_menimpa_link_lama_dan_bukan_pengeluaran(session_factory, talk):
    start(talk)
    talk.now = at(21, 9)
    talk("ujian sertifikasi fabric tanggal 25 Desember 2026 jam 07.30 @TODO")
    talk(f"untuk tugas ujian sertifikasi tambahkan link berikut: {OLD}")
    talk("untuk tugas ujian sertifikasi tambahkan catatan: bawa KTP")
    reply = talk(f"ganti link ujian sertifikasi fabric dengan link berikut {NEW}")
    assert "🔗 Link diganti di: Ujian sertifikasi fabric" in reply and NEW in reply
    [task] = [t for t in tasks(session_factory) if "fabric" in t.title.lower()]
    assert NEW in task.notes and OLD not in task.notes and "bawa KTP" in task.notes
    with session_factory() as s:
        assert not list(s.scalars(select(Transaction).where(Transaction.type == "expense")))
    talk("undo")
    assert OLD in tasks(session_factory)[0].notes


def test_variasi_kalimat_ganti_link(session_factory, talk):
    start(talk)
    talk("ujian fabric besok jam 8 @TODO")
    talk(f"untuk tugas ujian fabric tambahkan link berikut: {OLD}")
    assert "Link diganti" in talk(f"untuk tugas ujian fabric ganti link dengan {NEW}")
    assert NEW in tasks(session_factory)[0].notes


def test_tugas_x_selesai_menyelesaikan_yang_ada(session_factory, talk_llm, fake_llm):
    talk_llm("tagih deposit kos di akhir kosan @TODO")
    fake_llm.push_calls(("add_task", {"items": [{"title": "Tagih deposit kos di akhir kosan selesai"}]}))
    reply = talk_llm("tugas tagih deposit kos di akhir kosan selesai")
    assert "✅ Selesai: Tagih deposit kos di akhir kosan" in reply
    assert [(t.title, t.status) for t in tasks(session_factory)] == [("Tagih deposit kos di akhir kosan", "done")]


def test_batalkan_di_judul_dengan_ubah_jam_bukan_hapus(session_factory, talk_llm, fake_llm):
    talk_llm("batalkan pembayaran langganan grab unlimited tanggal 24 Desember @TODO")
    fake_llm.push_calls(("update_task", {"target": "Batalkan pembayaran langganan Grab unlimited", "action": "delete"}))
    reply = talk_llm("tugas batalkan pembayaran langganan grab unlimited, tambahkan jamnya jadi jam 09.00")
    assert "Dipindah" in reply and "09.00" in reply and "Dihapus" not in reply
    assert [t.status for t in tasks(session_factory)] == ["open"]


def test_hapus_sungguhan_tetap_menghapus(session_factory, talk_llm, fake_llm):
    talk_llm("meeting klien jam 3 @TODO")
    fake_llm.push_calls(("update_task", {"target": "meeting klien", "action": "delete"}))
    assert "Dihapus" in talk_llm("hapus tugas meeting klien jam 3")
