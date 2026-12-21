"""Dari log 21 Des 2026: "ayam goreng + nasi 26k" dan "sisa uang bulanan berapa?"."""

from datetime import date, timedelta

import pytest
from sqlalchemy import select

from app.finance.parsing import parse_items
from app.models import Category, Transaction
from app.web.modules import finance
from tests.test_debt import start


def spent(factory) -> list[tuple[str, str, int]]:
    with factory() as s:
        q = (select(Transaction.description, Category.name, Transaction.amount)
             .join(Category, Transaction.category_id == Category.id)
             .where(Transaction.type == "expense", Transaction.deleted_at.is_(None)).order_by(Transaction.id))
        return [(d, c, int(a)) for d, c, a in s.execute(q)]


@pytest.mark.parametrize("text", ["ayam goreng + nasi 26k", "ayam goreng dan nasi 26k", "ayam goreng sama nasi 26k"])
def test_satu_nominal_untuk_dua_nama_jadi_satu_catatan(text):
    [item] = parse_items(text, date(2026, 12, 21))
    assert item.amount == 26_000 and "ayam goreng" in item.description.lower() and "nasi" in item.description.lower()


def test_dua_nominal_tetap_dua_item_dan_koma_tidak_digabung():
    assert [i.amount for i in parse_items("ayam goreng 20k + nasi 6k", date(2026, 12, 21))] == [20_000, 6_000]
    assert [i.amount for i in parse_items("makan siang 25rb, kopi 18k", date(2026, 12, 21))] == [25_000, 18_000]


def test_dicatat_sebagai_satu_makan(session_factory, talk):
    start(talk)
    reply = talk("ayam goreng + nasi 26k @mknmm")
    assert "berapa nominalnya" not in reply
    assert spent(session_factory) == [("Ayam goreng + nasi", "Makan & Minum", 26_000)]


def test_hasil_llm_dua_nama_satu_nominal_digabung(session_factory, talk_llm, fake_llm):
    start(talk_llm)
    fake_llm.push_calls(("add_transactions", {"items": [
        {"type": "expense", "description": "Ayam goreng", "category": "Makan & Minum"},
        {"type": "expense", "description": "Nasi", "amount_text": "26k", "category": "Makan & Minum"}]}))
    talk_llm("ayam goreng + nasi 26k")
    assert spent(session_factory) == [("Ayam goreng + Nasi", "Makan & Minum", 26_000)]


@pytest.mark.parametrize("question", ["sisa uang bulanan berapa?", "sisa uang bulan ini", "uang saya berapa",
                                      "uangku berapa sekarang", "sisa duit berapa", "cek sisa uang"])
def test_sisa_uang_dijawab_uang_saat_ini_dan_sisa_pos(session_factory, talk, question):
    start(talk)
    talk("bubur ayam 10rb @MKNMM")
    talk("parkir 2rb @LAIN")
    talk("nabung 500rb @TBG")
    reply = talk(question)
    assert "💵 Uang saat ini: Rp5.718.000 (pemasukan Rp5.730.000 − terpakai Rp12.000)" in reply
    assert "Makan & Minum: sisa Rp1.490.000" in reply and "Lain-lain: sisa Rp677.000" in reply
    assert "Tabungan: disetor Rp500.000" in reply and "Saldo tabungan: Rp500.000" in reply
    assert "Kos & Tempat Tinggal: sisa Rp1.550.000" in reply


def test_angkanya_sama_dengan_dashboard(session_factory, talk):
    start(talk)
    talk("denda motor 300k @PINJAM")
    talk("bubur ayam 10rb @MKNMM")
    reply = talk("sisa uang bulanan berapa?")
    with session_factory() as s:
        html = finance.render(finance.load(s, talk.now + timedelta(minutes=1)))
    assert "Uang saat ini: Rp5.420.000" in reply and "Rp5.420.000" in html


def test_pertanyaan_lain_tidak_ikut_tertangkap(session_factory, talk):
    start(talk)
    assert "💵" not in talk("uang makan 15rb")
    assert "Uang saat ini" in talk("sisa jatah harian berapa?")
