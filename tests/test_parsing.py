"""Unit test parser KODE (HANDOFF bagian 11: wajib)."""

from datetime import date

import pytest

from app.finance.parsing import (
    find_amounts,
    guess_category,
    is_undo,
    looks_like_base_income,
    looks_like_income,
    parse_amount,
    parse_date,
    parse_items,
    parse_money,
    yes_no,
)

TODAY = date(2026, 12, 3)  # Kamis


# --- nominal: kasus wajib HANDOFF ---------------------------------------------------

@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("25rb", 25_000),
        ("20k", 20_000),
        ("2,5jt", 2_500_000),
        ("1,8jt", 1_800_000),
        ("5.729.000", 5_729_000),
        ("18.500", 18_500),
        ("2000", 2_000),
        ("Rp 15.000", 15_000),
    ],
)
def test_nominal_wajib(text, expected):
    assert parse_amount(text) == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Rp15rb", 15_000),
        ("rp. 7.500", 7_500),
        ("15 rb", 15_000),
        ("15 ribu", 15_000),
        ("2 juta", 2_000_000),
        ("1.5jt", 1_500_000),
        ("1.500rb", 1_500_000),
        ("2,5rb", 2_500),
        ("15,000", 15_000),
        ("15.000,00", 15_000),
        ("18,000.00", 18_000),  # gaya Inggris dengan sen (bukti bayar BCA)
        ("Rp1,550,000.00", 1_550_000),
        ("25RB", 25_000),
        ("100", 100),
    ],
)
def test_nominal_variasi(text, expected):
    assert parse_amount(text) == expected


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        # gaya Indonesia
        ("18.000", 18_000), ("18.000,00", 18_000), ("1.234.567", 1_234_567), ("1.234.567,50", 1_234_568),
        ("Rp 18.000,-", 18_000), ("Rp. 18.000", 18_000), ("Rp18.000,00", 18_000), ("IDR 18.000", 18_000),
        ("Rp 18.000.-", 18_000), ("18.000/-", 18_000),
        # gaya Inggris
        ("18,000", 18_000), ("18,000.00", 18_000), ("IDR 18,000.00", 18_000), ("1,234,567.00", 1_234_567),
        ("1,234,567.49", 1_234_567), ("Rp1,550,000.00", 1_550_000), ("18,000.00 IDR", 18_000),
        # tanpa pemisah, spasi, apostrof
        ("18000", 18_000), ("18000.00", 18_000), ("1550000", 1_550_000), ("18 000", 18_000),
        ("1 550 000", 1_550_000), ("18'000", 18_000), ("TOTAL: 125.500", 125_500), ("Total Rp 45,500", 45_500),
        # akhiran singkatan
        ("18rb", 18_000), ("1,5jt", 1_500_000), ("2 juta", 2_000_000),
    ],
)
def test_parse_money_menyesuaikan_gaya_struk(raw, expected):
    assert parse_money(raw) == expected


@pytest.mark.parametrize(
    "raw",
    [None, "", "   ", "abc", "dua puluh", "kopi 18000", "18.000 50.000", "30.000 dan 40.000", "1.234,567",
     "1800.000", "18.00", "1.5", "12", "0", "99", "1,2,3", "1.234,567,89", "18,000,00", "99999999999",
     "Rp", "18.000 kopi", "18,00.000"],
)
def test_parse_money_menolak_yang_meragukan(raw):
    assert parse_money(raw) is None


@pytest.mark.parametrize("text", ["", "abc", "5", "2 porsi", "25rb 3rb", "1,2345rb", "0", "rb"])
def test_nominal_tidak_sah(text):
    assert parse_amount(text) is None


def test_find_amounts_mengabaikan_angka_kecil_dan_desimal_tetap_utuh():
    tokens = find_amounts("makan 2 porsi 30rb, bensin 2,5rb")
    assert [t.value for t in tokens] == [30_000, 2_500]
    assert [t.text for t in tokens] == ["30rb", "2,5rb"]


# --- tanggal: kasus wajib HANDOFF ---------------------------------------------------

@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("hari ini", date(2026, 12, 3)),
        ("kemarin", date(2026, 12, 2)),
        ("tadi", date(2026, 12, 3)),
        ("besok", date(2026, 12, 4)),
        ("lusa", date(2026, 12, 5)),
    ],
)
def test_tanggal_wajib(text, expected):
    assert parse_date(text, TODAY) == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("kemarin lusa", date(2026, 12, 1)),
        ("kemaren", date(2026, 12, 2)),
        ("kmrn makan", date(2026, 12, 2)),
        ("tgl 1", date(2026, 12, 1)),
        ("tanggal 5", date(2026, 11, 5)),  # belum lewat bulan ini -> bulan lalu
        ("2026-11-30", date(2026, 11, 30)),
        ("makan siang", None),
        ("tgl 31", None),  # 31 Nov tidak ada
    ],
)
def test_tanggal_variasi(text, expected):
    assert parse_date(text, TODAY) == expected


def test_tanggal_lewat_awal_tahun():
    assert parse_date("kemarin", date(2027, 1, 1)) == date(2026, 12, 31)
    assert parse_date("tgl 20", date(2027, 1, 5)) == date(2026, 12, 20)


# --- pemecah item -------------------------------------------------------------------

def test_pesan_contoh_banyak_transaksi():
    items = parse_items("makan siang 25rb, kopi 18k, parkir 2000", TODAY)
    assert [(i.description, i.amount) for i in items] == [
        ("Makan siang", 25_000), ("Kopi", 18_000), ("Parkir", 2_000)
    ]
    assert all(i.tx_date == TODAY for i in items)


def test_item_dengan_tanggal_dan_dan():
    items = parse_items("kemarin bakso 15rb dan es teh 5rb", TODAY)
    assert [(i.description, i.amount, i.tx_date) for i in items] == [
        ("Bakso", 15_000, date(2026, 12, 2)), ("Es teh", 5_000, date(2026, 12, 2))
    ]


def test_item_tanggal_berbeda_per_bagian():
    items = parse_items("kemarin bakso 15rb; hari ini kopi 10rb", TODAY)
    assert [i.tx_date for i in items] == [date(2026, 12, 2), TODAY]


def test_item_tanpa_nominal_dan_desimal_tidak_terpecah():
    items = parse_items("makan siang, nabung 1,8jt", TODAY)
    assert [(i.description, i.amount) for i in items] == [("Makan siang", None), ("Nabung", 1_800_000)]


def test_item_baris_baru_dan_filler():
    items = parse_items("tadi beli sabun 12.000\ngrab ke kantor 18.500", TODAY)
    assert [(i.description, i.amount) for i in items] == [("Sabun", 12_000), ("Grab ke kantor", 18_500)]


# --- kategori, pemasukan, jawaban ---------------------------------------------------

@pytest.mark.parametrize(
    ("desc", "cat"),
    [
        ("Makan siang", "Makan & Minum"),
        ("Kopi", "Lain-lain"),
        ("Parkir", "Lain-lain"),
        ("Grab ke kantor", "Lain-lain"),
        ("Token listrik", "Lain-lain"),
        ("Nabung", "Tabungan"),
        ("Bayar kos", "Kos & Tempat Tinggal"),
        ("Tiket nonton", "Lain-lain"),
        ("Jajan makanan", "Lain-lain"),
        ("Dimsum", "Lain-lain"),
        ("Skincare", "Lain-lain"),
        ("Galon", "Makan & Minum"),
        ("Deposit kosan", "Kos & Tempat Tinggal"),
        ("Pulsa", "Lain-lain"),
        ("Sesuatu aneh", None),
    ],
)
def test_tebak_kategori(desc, cat):
    assert guess_category(desc) == cat


def test_deteksi_pemasukan():
    assert looks_like_income("kiriman masuk 5.729.000")
    assert looks_like_base_income("kiriman masuk 5.729.000")
    assert looks_like_income("dapet fee 500rb") and not looks_like_base_income("dapet fee 500rb")
    assert not looks_like_income("makan siang 25rb")


@pytest.mark.parametrize(
    ("text", "ans"),
    [("ya", "yes"), ("Iya!", "yes"), ("oke", "yes"), ("batal", "no"), ("gak", "no"),
     ("catat aja", "record_only"), ("kopi 10rb", None)],
)
def test_ya_tidak(text, ans):
    assert yes_no(text) == ans


def test_undo():
    assert is_undo("undo") and is_undo("Undo!") and not is_undo("undo kopi tadi dong please")


# --- gaji & tahun -------------------------------------------------------------------

def test_gaji_adalah_pemasukan_dasar():
    assert looks_like_base_income("gaji masuk 5.729.000")
    assert looks_like_base_income("gajian 5729000")
    assert not looks_like_base_income("bonus gaji 500rb")
    assert not looks_like_base_income("thr cair 1jt")


@pytest.mark.parametrize(
    ("text", "values"),
    [
        ("20 November 2026 bayar deposit kosan 300rb", [300_000]),
        ("deposit 20 desember 2026", []),
        ("tahun 2026", []),
        ("2026-11-20", []),
        ("parkir 2000", [2_000]),  # angka 2000 biasa tetap nominal
    ],
)
def test_tahun_bukan_nominal(text, values):
    assert [t.value for t in find_amounts(text)] == values
