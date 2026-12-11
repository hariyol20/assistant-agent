"""Komponen tampilan dashboard: warna panel, stiker, tombol, dan escape teks."""

from app.web import layout


def test_panel_dan_stiker():
    html = layout.card("Uji <b>", "<p>isi</p>", "check", panel_tone="mint",
                       sticker_html=layout.sticker("3 agenda <x>", "peach"))
    assert 'class="card panel p-mint"' in html and "Uji &lt;b&gt;" in html
    assert 'class="sticker p-peach"' in html and "3 agenda &lt;x&gt;" in html


def test_warna_tak_dikenal_jatuh_ke_putih():
    assert 'class="card"' in layout.card("A", "", panel_tone="neon")
    assert "p-neon" not in layout.tile("A", "1", tone="neon") and "p-cobalt" in layout.tile("A", "1", tone="cobalt")
    assert "p-butter" in layout.lead_icon("wallet", "tidak-ada")


def test_tombol_lanjut_dan_kembali():
    forward = layout.more("/dashboard/tugas", "Lihat detail to-do", solid=True)
    assert 'class="more solid"' in forward and forward.count("<svg") == 1
    back = layout.more("/dashboard/keuangan", "‹ Kembali ke Keuangan")
    assert "Kembali ke Keuangan" in back and "‹" not in back


def test_judul_dengan_lencana_dan_kolom():
    html = layout.heading("Judul <i>", "sub", layout.pill("2 agenda", "solid"))
    assert "Judul &lt;i&gt;" in html and "pill solid" in html
    assert 'class="cols r57 tall"' in layout.columns("a", "b", "r57 tall")


def test_kotak_cari_menuju_halaman_pencarian():
    html = layout.searchbar("/dashboard/tugas/cari", "Cari <tugas>")
    assert 'href="/dashboard/tugas/cari"' in html and "Cari &lt;tugas&gt;" in html


def test_tema_terang_dan_gelap_punya_variabel_sama():
    import re

    def names(block: str) -> set[str]:
        return set(re.findall(r"(--[a-z0-9-]+):", block))

    # semua warna yang dipakai gelap juga ada di terang (dan sebaliknya), supaya tak ada warna "bocor"
    assert names(layout._LIGHT) == names(layout._DARK)


def test_tidak_ada_huruf_kecil():
    """Kebutuhan pengguna: teks jangan kecil. Lantai 13px (.8125rem) untuk semua teks HTML; huruf di dalam SVG
    (satuan viewBox) diperiksa terpisah karena ikut menyusut bersama grafiknya."""
    import re

    css = layout.CSS
    html_rules = re.sub(r"\.(?:tick|value)\{[^}]*\}", "", css)
    px = [float(x) for x in re.findall(r"font(?:-size)?:[^;{}]*?(?<![\d.])(\d+(?:\.\d+)?)px", html_rules)]
    rem = [float(x) for x in re.findall(r"(?:font(?:-size)?|--fs-[a-z]+):[^;{}]*?(\d*\.?\d+)rem", html_rules)]
    assert all(size >= 13 for size in px), px
    assert rem and all(size >= 0.8125 for size in rem), rem
    # grafik di HP: huruf sumbu diperbesar
    assert "@media (max-width:899px){.tick{font-size:14px}" in css
