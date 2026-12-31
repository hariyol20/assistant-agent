"""Dari log 28-29 Des 2026: daftar makanan dalam kurung dipecah, dan "daftar" hilang dari judul tugas."""

from datetime import date

import pytest
from sqlalchemy import select

from app.codes import has_code, strip_codes
from app.finance.parsing import parse_items
from app.models import Task
from tests.test_backdate import rows
from tests.test_debt import at, start

WARTEG = "Warteg Tj (telur bulet, tahu, bakwan, sayur ) 17k"
NAMA = "Warteg Tj (telur bulet, tahu, bakwan, sayur)"


def names(factory) -> list[tuple[str, str, int]]:
    return [(d, c, a) for d, c, a, _ in rows(factory)]


def titles(factory) -> list[str]:
    with factory() as s:
        return list(s.scalars(select(Task.title).order_by(Task.id)))


def test_isi_kurung_tidak_dipecah():
    [item] = parse_items(WARTEG, date(2026, 12, 29))
    assert (item.description, item.amount) == (NAMA, 17_000)


def test_kurung_berisi_nominal_tetap_dipecah():
    assert [i.amount for i in parse_items("makan (nasi 10k, teh 3k)", date(2026, 12, 29))] == [10_000, 3_000]


def test_warteg_berkurung_jadi_satu_catatan(session_factory, talk):
    start(talk)
    talk.now = at(29, 14)
    reply = talk(f"{WARTEG} @mknmm")
    assert "berapa nominalnya" not in reply
    assert names(session_factory) == [(NAMA, "Makan & Minum", 17_000)]


def test_llm_memecah_isi_kurung_digabung_lagi(session_factory, talk_llm, fake_llm):
    start(talk_llm)
    fake_llm.push_calls(("add_transactions", {"items": [
        {"type": "expense", "description": "Warteg", "category": "Makan & Minum"},
        {"type": "expense", "description": "Tahu", "amount_text": "17k", "category": "Makan & Minum"}]}))
    talk_llm(WARTEG)
    assert names(session_factory) == [("Warteg + Tahu", "Makan & Minum", 17_000)]


@pytest.mark.parametrize("answer", ["Semuanya digabung jadi 17k", "total 17rb", "gabung aja jadi satu"])
def test_jawaban_digabung_menyatukan_semua(session_factory, talk, answer):
    start(talk)
    talk.now = at(29, 14)
    question = talk("telur, tahu, bakwan, sayur 17k @mknmm")
    assert "Telur berapa nominalnya?" in question and '"total 17rb"' in question
    talk(answer)
    assert names(session_factory) == [("Telur, Tahu, Bakwan, Sayur", "Makan & Minum", 17_000)]


def test_jawaban_nominal_biasa_tetap_per_item(session_factory, talk):
    start(talk)
    assert "Nasi berapa" in talk("nasi, teh, kopi 5rb @mknmm")
    assert "Teh berapa" in talk("10rb")
    talk("3rb")
    assert [a for _, _, a in names(session_factory)] == [10_000, 3_000, 5_000]


@pytest.mark.parametrize("llm_title", ["KPP Mining", "Daftar KPP Mining", "kpp mining"])
def test_kata_daftar_tetap_di_judul(session_factory, talk_llm, fake_llm, llm_title):
    talk_llm.now = at(28, 19)
    fake_llm.push_calls(("add_task", {"items": [
        {"title": llm_title, "date_text": "31 desember", "time_text": "jam 20.00"}]}))
    talk_llm("daftar KPP Mining 31 desember jam 20.00")
    assert titles(session_factory) == ["Daftar KPP Mining"]


@pytest.mark.parametrize("text", ["warteg 15K@mknmm", "warteg 15rb@mknmm", "warteg 15ribu@MKNMM", "warteg 15000@mknmm"])
def test_kode_menempel_ke_nominal(session_factory, talk, text):
    assert has_code(text, "MKNMM") and "@" not in strip_codes(text)
    start(talk)
    talk(text)
    assert names(session_factory) == [("Warteg", "Makan & Minum", 15_000)]


def test_pindah_menempel_ke_nominal(session_factory, talk):
    start(talk)
    reply = talk("300rb@pindah @lain")
    assert "Pindah dari tabungan" in reply


@pytest.mark.parametrize("text", ["kirim ke budi@lain.com", "email anak2k@todo.id", "halo@pin"])
def test_alamat_email_bukan_kode(text):
    assert strip_codes(text) == text
