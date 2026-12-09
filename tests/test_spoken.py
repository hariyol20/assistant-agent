import pytest

from app.finance.parsing import parse_items
from app.spoken import normalize_transcript, words_to_numbers


@pytest.mark.parametrize(
    ("spoken", "written"),
    [
        ("makan siang dua puluh lima ribu", "makan siang 25.000"),
        ("kopi lima belas ribu", "kopi 15.000"),
        ("parkir dua ribu", "parkir 2.000"),
        ("sepatu seratus lima puluh ribu", "sepatu 150.000"),
        ("bayar kos satu juta lima ratus lima puluh ribu", "bayar kos 1.550.000"),
        ("nabung dua juta", "nabung 2.000.000"),
        ("nabung dua setengah juta", "nabung 2.500.000"),
        ("nabung sejuta setengah", "nabung 1.500.000"),
        ("gaji masuk lima juta tujuh ratus dua puluh sembilan ribu", "gaji masuk 5.729.000"),
        ("es teh seribu lima ratus", "es teh 1.500"),
        ("bensin goceng", "bensin 5.000"),
        ("rapat besok jam sembilan", "rapat besok jam 9"),
        ("bayar kos tanggal dua puluh", "bayar kos tanggal 20"),
        ("beli galon sebelas ribu", "beli galon 11.000"),
    ],
)
def test_kata_bilangan_jadi_angka(spoken, written):
    assert words_to_numbers(spoken) == written


@pytest.mark.parametrize(
    "text",
    [
        "beli roti dua bungkus",
        "kerjakan satu lagi",
        "olahraga dua puluh menit",
        "makan 25 ribu",
        "kopi 18.000",
        "dua tiga ribu",  # bukan satu bilangan: biarkan, bot akan bertanya
        "rapat jam setengah delapan",
        "sepuluh",
    ],
)
def test_yang_bukan_uang_dibiarkan(text):
    assert words_to_numbers(text) == text


def test_koma_memisahkan_dua_nominal():
    assert words_to_numbers("lima ribu, dua ribu") == "5.000, 2.000"


def test_rapikan_transkripsi_lalu_diparse_dua_item():
    from datetime import date

    text = normalize_transcript(" Makan siang dua puluh lima ribu. Parkir dua ribu. ")
    assert text == "Makan siang 25.000, Parkir 2.000"
    items = parse_items(text, date(2026, 12, 18))
    assert [(i.description, i.amount) for i in items] == [("Makan siang", 25_000), ("Parkir", 2_000)]


def test_transkripsi_kosong():
    assert normalize_transcript("  .  ") == ""
