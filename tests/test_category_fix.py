"""Koreksi pos pengeluaran dan sarapan = Makan (kejadian nyata 17 Des 2026)."""

import pytest
from sqlalchemy import select

from app.finance.parsing import is_main_meal, match_category_fix
from app.models import Category, Transaction


def rows(factory) -> list[tuple[str, str, int]]:
    with factory() as s:
        q = (select(Transaction.description, Category.name, Transaction.amount)
             .join(Category, Transaction.category_id == Category.id)
             .where(Transaction.deleted_at.is_(None)).order_by(Transaction.id))
        return [(d, c, int(a)) for d, c, a in s.execute(q)]


@pytest.mark.parametrize(("text", "expected"), [
    ("untuk yang beli bubur ayam 10k itu dimasukkan kedalam uang makan&minum", ("bubur ayam", "makan&minum")),
    ("yang bubur ayam masuk ke makan", ("bubur ayam", "makan")),
    ("yang kopi tadi pindahin ke lain-lain ya", ("kopi", "lain-lain")),
    ("pindahkan yang bubur ayam ke makan", ("bubur ayam", "makan")),
    ("yang itu masukkan ke uang makan", ("", "makan")),
    ("1. dimasukkan kedalam makan ya", ("1", "makan")),
])
def test_kalimat_koreksi_dikenali(text, expected):
    assert match_category_fix(text) == expected


@pytest.mark.parametrize("text", [
    "beli nasi 10k masukin ke makan",  # tanpa penunjuk: catatan baru
    "beli bubur ayam untuk sarapan 10k",
    "pindahkan meeting ke besok",
    "yang meeting pindah ke jam 3",
    "masukkan tugas masak ke besok",
])
def test_bukan_koreksi_pos(text):
    assert match_category_fix(text) is None


def test_sarapan_dan_makan_tetap_makan_kecuali_jajan():
    assert is_main_meal("Bubur ayam untuk sarapan")
    assert is_main_meal("Lontong", "beli lontong buat sarapan 8rb")
    assert not is_main_meal("Kopi", "kopi buat sarapan 8rb")
    assert not is_main_meal("Sabun", "beli sabun habis makan 8rb")
    assert not is_main_meal("Es teh", "es teh makan siang 5rb")


def test_llm_memilih_lain_lain_untuk_sarapan_dikalahkan_aturan(session_factory, talk_llm, fake_llm):
    fake_llm.push_calls(("add_transactions", {"items": [
        {"type": "expense", "description": "Bubur ayam untuk sarapan", "amount_text": "10k", "category": "Lain-lain"}]}))
    talk_llm("Beli bubur ayam untuk sarapan 10k")
    assert rows(session_factory) == [("Bubur ayam untuk sarapan", "Makan & Minum", 10_000)]


def test_koreksi_pos_mengubah_catatan_bukan_menambah(session_factory, talk):
    talk("parkir 10rb")
    reply = talk("untuk yang beli parkir 10k itu dimasukkan kedalam uang makan&minum")
    assert "✏️ Diubah" in reply and "Lain-lain → Makan & Minum" in reply
    assert rows(session_factory) == [("Parkir", "Makan & Minum", 10_000)]  # tidak dobel
    talk("undo")
    assert rows(session_factory)[0][1] == "Lain-lain"


def test_koreksi_dengan_nomor_memberi_petunjuk(session_factory, talk):
    talk("parkir 10rb")
    reply = talk("1. dimasukkan kedalam makan ya")
    assert "Sebut nama catatannya" in reply
    assert rows(session_factory) == [("Parkir", "Lain-lain", 10_000)]
