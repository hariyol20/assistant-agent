"""Kode unik @TODO / @KOSAN / @MKNMM / @TBG / @LAIN (permintaan pengguna 17 Des 2026)."""

import pytest
from sqlalchemy import select

from app.codes import asks_codes, split_coded, strip_codes, unknown_code
from app.finance.parsing import find_amounts
from app.finance.receipt import draft_from_report
from app.models import Category, Task, Transaction


def money(factory) -> list[tuple[str, str, int]]:
    with factory() as s:
        q = (select(Transaction.description, Category.name, Transaction.amount)
             .join(Category, Transaction.category_id == Category.id)
             .where(Transaction.deleted_at.is_(None)).order_by(Transaction.id))
        return [(d, c, int(a)) for d, c, a in s.execute(q)]


def todos(factory) -> list[tuple[str, str, str]]:
    with factory() as s:
        return [(t.title, str(t.due_date), str(t.due_at is not None))
                for t in s.scalars(select(Task).where(Task.status == "open").order_by(Task.id))]


def split(text):
    return split_coded(text, lambda t: bool(find_amounts(t)))


def test_pemecah_kode():
    assert split("lari besok pagi jam 05.00 @TODO") == [("lari besok pagi jam 05.00", "TODO")]
    assert split("nasi 10rb @mknmm, parkir 2rb @LAIN") == [("nasi 10rb", "MKNMM"), ("parkir 2rb", "LAIN")]
    assert split("@TODO beli galon besok") == [("beli galon besok", "TODO")]
    assert split("lari @TODO besok jam 5") == [("lari besok jam 5", "TODO")]
    assert split("nasi 10rb @MKNMM, parkir 2rb") == [("nasi 10rb", "MKNMM"), ("parkir 2rb", None)]
    assert split("lari besok @TODO ya") == [("lari besok", "TODO")]
    assert split("makan siang 25rb") == [] and split("kirim ke budi@todo.com") == []
    assert strip_codes("gaji masuk 5.729.000 @TBG") == "gaji masuk 5.729.000"


@pytest.mark.parametrize("text", ["kode unik", "Kode Unik?", "kode uniknya apa aja", "daftar kode"])
def test_tanya_kode(text):
    assert asks_codes(text)


def test_kode_salah_ketik_dikenali_tapi_sebutan_orang_dibiarkan():
    assert unknown_code("nasi 10rb @MAKAN") == "MAKAN" and unknown_code("lari besok @TOD") == "TOD"
    assert unknown_code("kabari @budi") is None and unknown_code("nasi 10rb @MKNMM") is None


def test_balasan_kode_unik(talk):
    reply = talk("kode unik")
    for code in ("@TODO", "@KOSAN", "@MKNMM", "@TBG", "@LAIN"):
        assert code in reply


def test_todo_jadi_tugas_bukan_pengeluaran(session_factory, talk):
    reply = talk("lari besok pagi jam 05.00 @TODO")
    assert "Lari" in reply and "05.00" in reply
    [(title, due, has_time)] = todos(session_factory)
    assert title == "Lari" and has_time == "True"
    assert money(session_factory) == []


def test_todo_bernominal_tetap_tugas(session_factory, talk):
    talk("bayar kos 1,55jt tgl 20 @TODO")
    assert len(todos(session_factory)) == 1 and money(session_factory) == []


@pytest.mark.parametrize(("text", "category"), [
    ("sabun 15rb @MKNMM", "Makan & Minum"),  # kode menang atas kata kunci
    ("nasi padang 18rb @LAIN", "Lain-lain"),
    ("setoran 50rb @TBG", "Tabungan"),
    ("bayar kamar 100rb @KOSAN", "Kos & Tempat Tinggal"),
])
def test_kode_menentukan_pos(session_factory, talk, text, category):
    talk(text)
    [(_, got, _amount)] = money(session_factory)
    assert got == category


def test_beberapa_kode_dan_tugas_dalam_satu_pesan(session_factory, talk):
    reply = talk("nasi 10rb @MKNMM, parkir 2rb @LAIN, beli galon besok @TODO")
    assert [c for _, c, _ in money(session_factory)] == ["Makan & Minum", "Lain-lain"]
    assert [t for t, _, _ in todos(session_factory)] == ["Beli galon"]
    assert "Beli galon" in reply and "Parkir" in reply
    talk("undo")
    assert money(session_factory) == [] and todos(session_factory) == []


def test_kode_tanpa_nominal_ditanya(session_factory, talk):
    reply = talk("makan siang @MKNMM")
    assert "Makan siang berapa nominalnya?" in reply
    assert money(session_factory) == [] and todos(session_factory) == []


def test_jawaban_nominal_susulan_masuk_ke_perintah_berkode(session_factory, talk):
    talk("sarapan somay @mknmm")
    reply = talk("10K")
    assert "Sarapan somay: Rp10.000 (Makan & Minum)" in reply
    assert [(c, a) for _, c, a in money(session_factory)] == [("Makan & Minum", 10_000)]


def test_yang_bernominal_tercatat_dulu_lalu_sisanya_ditanya(session_factory, talk):
    reply = talk("parkir 2rb @LAIN, somay @MKNMM")
    assert "Somay berapa nominalnya?" in reply and len(money(session_factory)) == 1
    talk("10rb")
    assert [(c, a) for _, c, a in money(session_factory)] == [("Lain-lain", 2_000), ("Makan & Minum", 10_000)]


def test_dua_tanpa_nominal_ditanya_satu_per_satu(session_factory, talk):
    assert "Somay berapa" in talk("somay @MKNMM, parkir @LAIN")
    assert "Parkir berapa" in talk("10rb")
    talk("2rb")
    assert [(c, a) for _, c, a in money(session_factory)] == [("Makan & Minum", 10_000), ("Lain-lain", 2_000)]


def test_tanggal_mundur_tetap_saat_nominal_menyusul(session_factory, talk):
    talk("kemarin somay @MKNMM")
    reply = talk("10rb")
    assert "Somay: Rp10.000" in reply and "📅 Total" in reply


def test_perintah_berkode_baru_tidak_dianggap_jawaban_nominal(session_factory, talk):
    talk("somay @MKNMM")
    reply = talk("parkir 2rb @LAIN")
    assert "kuanggap batal" in reply and "Parkir: Rp2.000" in reply
    assert [(c, a) for _, c, a in money(session_factory)] == [("Lain-lain", 2_000)]


def test_jawaban_nominal_dengan_kode_mengikuti_kodenya(session_factory, talk):
    talk("somay @MKNMM")
    talk("10rb @LAIN")
    assert [(c, a) for _, c, a in money(session_factory)] == [("Lain-lain", 10_000)]


def test_kode_untuk_koreksi_tidak_menambah(session_factory, talk):
    talk("parkir 10rb")
    reply = talk("yang parkir @MKNMM")
    assert "✏️ Diubah" in reply
    assert money(session_factory) == [("Parkir", "Makan & Minum", 10_000)]
    talk("yang parkir dimasukkan ke @LAIN")
    assert money(session_factory) == [("Parkir", "Lain-lain", 10_000)]


def test_kode_salah_tidak_mencatat(session_factory, talk):
    reply = talk("nasi 10rb @MAKAN")
    assert "nggak ada" in reply and "@MKNMM" in reply
    assert money(session_factory) == []


def test_llm_tidak_dipanggil_untuk_perintah_berkode(session_factory, talk_llm, fake_llm):
    talk_llm("nasi 10rb @MKNMM")
    assert fake_llm.prompts == []
    assert money(session_factory)[0][1] == "Makan & Minum"


def test_keterangan_foto_struk_berkode():
    from datetime import date

    d = draft_from_report({"total": "25000", "category": "Lain-lain"}, "ayam geprek @MKNMM", date(2026, 12, 17))
    assert d is not None and d.category == "Makan & Minum" and d.description == "ayam geprek"


@pytest.mark.parametrize(("text", "expected"), [
    ("lari besok pagi jam 05.00", "05:00"),
    ("lari besok jam 05.00 pagi", "05:00"),
    ("rapat besok sore jam 4", "16:00"),
    ("nonton besok malam jam 8", "20:00"),
    ("lari pagi jam 5", "05:00"),
    ("lari besok pagi", "08:00"),
])
def test_bagian_hari_sebelum_jam(text, expected):
    from datetime import date

    from app.when import parse_when

    assert parse_when(text, date(2026, 12, 17)).time.strftime("%H:%M") == expected
