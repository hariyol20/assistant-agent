"""Mencatat pengeluaran yang lupa di hari sebelumnya (permintaan 23 Des 2026): "kemarin ...", "22 des ...", "22/12"."""

from datetime import date

import pytest
from sqlalchemy import select

from app.finance.parsing import find_amounts, find_dates, parse_items
from app.models import Category, Task, Transaction
from tests.test_debt import at, start

TODAY = date(2026, 12, 23)


def rows(factory) -> list[tuple[str, str, int, int]]:
    with factory() as s:
        q = (select(Transaction.description, Category.name, Transaction.amount, Transaction.tx_date)
             .join(Category, Transaction.category_id == Category.id)
             .where(Transaction.type == "expense", Transaction.deleted_at.is_(None)).order_by(Transaction.id))
        return [(d, c, int(a), t.day) for d, c, a, t in s.execute(q)]


def task_titles(factory) -> list[str]:
    with factory() as s:
        return list(s.scalars(select(Task.title).order_by(Task.id)))


def today_23(talk):
    start(talk)
    talk.now = at(23, 5)


@pytest.mark.parametrize("text,day", [
    ("kemarin", date(2026, 12, 22)), ("semalam", date(2026, 12, 22)), ("kemarin lusa", date(2026, 12, 21)),
    ("2 hari lalu", date(2026, 12, 21)), ("tiga hari yang lalu", date(2026, 12, 20)),
    ("senin kemarin", date(2026, 12, 21)), ("hari minggu kemarin", date(2026, 12, 20)),
    ("tgl 22", date(2026, 12, 22)), ("tanggal 22 Desember 2026", date(2026, 12, 22)), ("22 des", date(2026, 12, 22)),
    ("22/12", date(2026, 12, 22)), ("22/12/2026", date(2026, 12, 22)), ("5 November", date(2026, 11, 5)),
])
def test_ungkapan_tanggal_lampau(text, day):
    assert [d.value for d in find_dates(f"makan {text} 19k", TODAY)] == [day]


@pytest.mark.parametrize("text", [
    "ayam 1/2 ekor 15k", "warung 24/7 kopi 8k", "nasi jumat berkah 10k", "minggu lalu makan 19k", "beli 2 mie 10k",
    "bayar kos 20 jan", "bayar wifi 25 des", "tiket 1 Oktober",
])
def test_yang_bukan_tanggal_lampau(text):
    assert find_dates(text, TODAY) == []


def test_tanggal_akhir_tahun_diketik_di_januari():
    assert [d.value for d in find_dates("makan 28 des 19k", date(2027, 1, 3))] == [date(2026, 12, 28)]


def test_tahun_di_tanggal_bukan_nominal():
    assert [a.value for a in find_amounts("makan 19k 22/12/2026")] == [19_000]


@pytest.mark.parametrize("text,name", [
    ("kemarin makan warteg 19k", "Makan warteg"),
    ("catat pengeluaran kemarin makan 19k", "Makan"),
    ("tolong catat pengeluaran kemarin untuk makan 19k", "Makan"),
    ("Warteg 19k pada tanggal 22 Desember 2026", "Warteg"),
    ("kemarin sore makan 19k", "Makan"),
])
def test_nama_catatan_tanpa_kata_perintah_dan_tanggal(text, name):
    [item] = parse_items(text, TODAY)
    assert (item.description, item.tx_date) == (name, date(2026, 12, 22))


def test_judul_bagian_perintah_dibuang(session_factory, talk):
    today_23(talk)
    talk("ada pengeluaran kemarin yang lupa dicatat, makan 19k")
    assert rows(session_factory) == [("Makan", "Makan & Minum", 19_000, 22)]


@pytest.mark.parametrize("text", [
    "kemarin makan 19k @MKNMM", "Warteg 19k pada tanggal 22 Desember 2026 @mknmm", "makan 19k 22 des",
    "22 Desember makan 19k", "makan 19k 22/12", "22 des jam 12 makan 19k",
])
def test_tercatat_di_tanggal_itu_bukan_todo(session_factory, talk, text):
    today_23(talk)
    reply = talk(text)
    [(_, category, amount, day)] = rows(session_factory)
    assert (category, amount, day) == ("Makan & Minum", 19_000, 22)
    assert task_titles(session_factory) == []
    assert "Tercatat (Sel, 22 Des)" in reply
    assert "📅 Total Sel, 22 Des: Rp19.000 | Sisa jatah makan hari itu: Rp31.000" in reply
    assert "Pengeluaran hari ini" not in reply


def test_total_hari_itu_menghitung_catatan_sebelumnya(session_factory, talk):
    start(talk)
    talk.now = at(22, 8)
    talk("sarapan 10k @MKNMM")
    talk.now = at(23, 5)
    reply = talk("kemarin makan siang 45k @MKNMM")
    assert "📅 Total Sel, 22 Des: Rp55.000 | Sisa jatah makan hari itu: lebih Rp5.000" in reply
    assert "Jatah makan hari ini: Rp50.000 · terpakai Rp0" in talk("sisa jatah harian berapa?")


def test_satu_tanggal_berlaku_untuk_semua_bagian_berkode(session_factory, talk):
    today_23(talk)
    talk("kemarin makan 10k @MKNMM, parkir 2k @LAIN")
    assert [r[3] for r in rows(session_factory)] == [22, 22]


def test_sebelum_siklus_diberi_tahu(session_factory, talk):
    today_23(talk)
    reply = talk("tgl 15 makan 20k")
    assert rows(session_factory)[0][3] == 15
    assert "sebelum Kam, 17 Des masuk siklus sebelumnya" in reply


def test_hari_ini_tetap_seperti_biasa(session_factory, talk):
    today_23(talk)
    assert "Pengeluaran hari ini: Rp19.000" in talk("makan 19k")


def test_llm_salah_pilih_todo_tetap_jadi_pengeluaran(session_factory, talk_llm, fake_llm):
    today_23(talk_llm)
    fake_llm.push_calls(("add_task", {"items": [{"title": "Catat pengeluaran makan", "date_text": "22 des"}]}))
    talk_llm("catat pengeluaran 22 des makan 19k")
    assert rows(session_factory) == [("Makan", "Makan & Minum", 19_000, 22)] and task_titles(session_factory) == []


def test_nama_dari_llm_dibersihkan(session_factory, talk_llm, fake_llm):
    today_23(talk_llm)
    fake_llm.push_calls(("add_transactions", {"items": [
        {"type": "expense", "description": "Warteg pada 22 Desember", "amount_text": "19k",
         "date_text": "22 Desember", "category": "Makan & Minum"}]}))
    talk_llm("warteg 19k 22 Desember")
    assert rows(session_factory) == [("Warteg", "Makan & Minum", 19_000, 22)]


@pytest.mark.parametrize("text", [
    "catat pengeluaran kemarin", "bisa catat pengeluaran kemarin?", "kemarin lupa catat makan",
    "mau mencatat pengeluaran hari kemarin", "tolong masukkan pengeluaran yang kemarin",
])
def test_tanpa_nominal_dijelaskan_caranya_bukan_jadi_todo(session_factory, talk_llm, fake_llm, text):
    today_23(talk_llm)
    fake_llm.push_calls(("add_task", {"items": [{"title": "Catat pengeluaran"}]}))
    reply = talk_llm(text)
    assert '"kemarin makan 19rb @MKNMM"' in reply
    assert task_titles(session_factory) == [] and rows(session_factory) == []


@pytest.mark.parametrize("text", ["jangan lupa catat pengeluaran besok jam 8", "catat pengeluaran besok @TODO"])
def test_pengingat_mencatat_tetap_jadi_todo(session_factory, talk_llm, fake_llm, text):
    today_23(talk_llm)
    fake_llm.push_calls(("add_task", {"items": [{"title": "Catat pengeluaran", "date_text": "besok"}]}))
    talk_llm(text)
    assert len(task_titles(session_factory)) == 1


@pytest.mark.parametrize("text", ["bayar kos 1,55jt 20 jan", "bayar wifi 300rb 25 des"])
def test_tanggal_depan_tetap_jadi_todo(session_factory, talk, text):
    today_23(talk)
    talk(text)
    assert rows(session_factory) == [] and len(task_titles(session_factory)) == 1
