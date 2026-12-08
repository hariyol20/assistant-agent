from datetime import date

from app.finance.cycle import cycle_days, daily_allowance, expected_next_start
from app.finance.fmt import rp, rp_round, tgl


def test_panjang_siklus_asli_bukan_30():
    assert expected_next_start(date(2026, 12, 17), 17) == date(2027, 1, 17)  # 31 hari
    assert cycle_days(date(2026, 12, 17), date(2026, 12, 17), 17).total == 31
    assert cycle_days(date(2027, 1, 17), date(2027, 1, 17), 17).total == 31
    assert cycle_days(date(2027, 2, 17), date(2027, 2, 17), 17).total == 28


def test_kiriman_telat_atau_awal():
    assert expected_next_start(date(2026, 12, 15), 17) == date(2027, 1, 17)  # 33 hari
    assert expected_next_start(date(2026, 12, 20), 17) == date(2027, 1, 17)  # 28 hari
    assert expected_next_start(date(2026, 12, 3), 17) == date(2027, 1, 17)   # 17 Des terlalu dekat


def test_contoh_handoff_jatah_harian():
    # Siklus 17 Des - 16 Jan = 31 hari: makan ~Rp48.400/hari, fleksibel (makan + lain-lain) ~Rp70.300/hari.
    days = cycle_days(date(2026, 12, 17), date(2026, 12, 17), 17)
    assert rp_round(daily_allowance(1_500_000, 0, days.left)) == "Rp48.400"
    assert rp_round(daily_allowance(2_179_000, 0, days.left)) == "Rp70.300"


def test_sisa_hari_dan_lewat_perkiraan():
    d = cycle_days(date(2026, 12, 17), date(2027, 1, 16), 17)
    assert (d.day_no, d.left, d.overdue) == (31, 1, False)
    d = cycle_days(date(2026, 12, 17), date(2027, 1, 18), 17)
    assert d.overdue and d.left == 1


def test_jatah_tidak_negatif():
    assert daily_allowance(100_000, 150_000, 10) == 0


def test_format():
    assert rp(5_729_000) == "Rp5.729.000"
    assert rp(-2_500) == "-Rp2.500"
    assert tgl(date(2026, 12, 3)) == "Kam, 3 Des"
    assert tgl(date(2027, 1, 16), with_day=False) == "16 Jan"
