"""Grafik dashboard: fungsi murni, tanpa database."""

import pytest

from app.web import charts


@pytest.mark.parametrize("value, expected", [
    (0, "0"), (900, "900"), (48_400, "48rb"), (1_500_000, "1,5jt"), (2_000_000, "2jt"), (-18_000, "-18rb"),
])
def test_compact(value, expected):
    assert charts.compact(value) == expected


@pytest.mark.parametrize("value, expected", [
    (0, 1000), (1, 1), (999, 1000), (1000, 1000), (65_000, 80_000), (180_000, 200_000), (2_379_000, 3_000_000),
])
def test_nice_max(value, expected):
    assert charts.nice_max(value) == expected


def test_meter_tanda_80_dan_100_persen():
    ok, warn, over = charts.meter("Makan", 10, 100), charts.meter("Makan", 80, 100), charts.meter("Makan", 150, 100)
    assert 'class="fill ok"' in ok and "⚠️" not in ok and "sisa Rp90" in ok
    assert 'class="fill warn"' in warn and "⚠️" in warn
    assert 'class="fill over"' in over and "🚨" in over and "lewat Rp50" in over and "width:100.0%" in over
    assert "tanpa anggaran" in charts.meter("X", 5, 0)
    assert "width:0.0%" in charts.meter("X", 0, 0)


def test_teks_di_escape():
    out = charts.meter("<script>", 1, 2) + charts.daily_columns([("<b>", 5)])
    out += charts.cycle_columns([charts.CycleBar("<i>", 1, 2, '"x"')])
    out += charts.stacked_bar([("<u>", 5, "c1")], 10)
    for raw in ("<script>", "<b>", "<i>", "<u>"):
        assert raw not in out


def test_data_kosong_dan_satu_hari():
    assert charts.daily_columns([]) == ""
    assert charts.cumulative_lines([], [], []) == ""
    assert charts.cycle_columns([]) == ""
    assert charts.stacked_bar([("a", 0, "c1")], 0) == ""
    assert "<svg" in charts.daily_columns([("1", None)])
    assert "<svg" in charts.cumulative_lines(["1 Des"], [0], [0.0])
    one = charts.cycle_columns([charts.CycleBar("17 Nov", 0, 0, "-")])
    assert "<svg" in one and "nan" not in one.lower()


def test_kolom_belum_terjadi_tidak_digambar():
    out = charts.daily_columns([("1", 100), ("2", None), ("3", 0)])
    assert out.count("<path") == 1


def test_stacked_bagian_nol_dilewati():
    out = charts.stacked_bar([("Kos", 0, "c2"), ("Variabel", 50, "c1")], 100)
    assert "Kos" not in out and "50%" in out
