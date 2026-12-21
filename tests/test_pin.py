"""Sematkan tugas penting: muncul di ringkasan pagi dan tinjauan malam sampai selesai (21 Des 2026)."""

from datetime import timedelta

from sqlalchemy import select

from app.core.jobs import Outbox, run_due_jobs
from app.models import Task
from app.web.modules import home, tasks
from tests.test_debt import at
from tests.test_sprint4 import FakeAdapter

DEPOSIT = "Tagih deposit kos di akhir kosan"


def run_at(factory, when) -> list[str]:
    box = FakeAdapter()
    with factory() as s:
        assert run_due_jobs(s, when, Outbox(box, "111")) == []
    return box.sent


def pinned(factory) -> list[str]:
    with factory() as s:
        return [t.title for t in s.scalars(select(Task).where(Task.pinned_at.is_not(None), Task.status == "open"))]


def test_sematkan_tugas_yang_ada_lalu_lepas(session_factory, talk):
    talk.now = at(21, 8)
    talk(DEPOSIT + " @TODO")
    reply = talk("sematkan tagih deposit kos")
    assert "📌 Disematkan" in reply and "ringkasan pagi dan tinjauan malam" in reply
    assert pinned(session_factory) == [DEPOSIT]
    assert "memang sudah disematkan" in talk("pin tagih deposit")
    assert f"{DEPOSIT} 📌" in talk("tugas yang belum selesai")
    assert DEPOSIT in talk("pin")
    assert "Sematan dilepas" in talk("lepas pin tagih deposit")
    assert pinned(session_factory) == [] and "Belum ada tugas yang disematkan" in talk("pin")
    talk("pin tagih deposit")
    talk("undo")
    assert pinned(session_factory) == []


def test_kode_pin_membuat_tugas_baru_tanpa_tanggal_dan_bisa_undo(session_factory, talk):
    talk.now = at(21, 8)
    reply = talk("Tagih deposit kos di akhir kosan @PIN")
    assert "Disematkan: Tagih deposit kos di akhir kosan" in reply
    with session_factory() as s:
        t = s.scalar(select(Task))
        assert t.due_date is None and t.pinned_at is not None
    talk("undo")
    assert pinned(session_factory) == []


def test_kode_pin_untuk_tugas_yang_sudah_ada_tidak_membuat_kembar(session_factory, talk):
    talk.now = at(21, 8)
    talk(DEPOSIT + " @TODO")
    assert "Disematkan" in talk("yang tagih deposit @PIN")
    with session_factory() as s:
        assert len(list(s.scalars(select(Task)))) == 1
    assert pinned(session_factory) == [DEPOSIT]


def test_muncul_di_ringkasan_pagi_dan_tinjauan_malam_sampai_selesai(session_factory, talk):
    talk.now = at(21, 8)
    talk(DEPOSIT + " @PIN")
    pagi = [m for m in run_at(session_factory, at(22, 5)) if m.startswith("☀️")][0]
    assert "📌 Disematkan (1):" in pagi and DEPOSIT in pagi and "tanpa tanggal" in pagi
    assert pagi.index("📌 Disematkan") < pagi.index("Hari ini belum ada tugas")
    malam = [m for m in run_at(session_factory, at(22, 21, ) + timedelta(minutes=58)) if "Tinjauan malam" in m]
    assert malam and "📌 Disematkan (1):" in malam[0] and DEPOSIT in malam[0]
    talk.now = at(22, 9)
    talk("tagih deposit kos selesai")
    pagi2 = [m for m in run_at(session_factory, at(23, 5)) if m.startswith("☀️")][0]
    assert "Disematkan" not in pagi2


def test_beberapa_yang_cocok_ditanya_lalu_disematkan(session_factory, talk):
    talk.now = at(21, 8)
    talk("tagih deposit kos @TODO")
    talk("tagih deposit laptop @TODO")
    assert "Yang mana mau disematkan" in talk("sematkan tagih deposit")
    talk("2")
    assert len(pinned(session_factory)) == 1


def test_dashboard_menampilkan_sematan(session_factory, talk):
    talk.now = at(21, 8)
    talk(DEPOSIT + " @PIN")
    now = talk.now + timedelta(minutes=1)
    with session_factory() as s:
        beranda = home.render(home.load(s, now))
        halaman = tasks.render(tasks.load(s, now))
    assert "Disematkan" in beranda and DEPOSIT in beranda
    assert "Disematkan" in halaman and DEPOSIT in halaman
