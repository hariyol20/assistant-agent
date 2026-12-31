"""Kode unik di perintah (permintaan pengguna 17 Des 2026): "lari besok jam 5 @TODO", "nasi 12rb @MKNMM".

Kode opsional. Kalau dipakai, kode yang menentukan ke mana catatan masuk, bukan tebakan LLM atau kata kunci.
Kode berlaku untuk teks di DEPANNYA, jadi satu pesan boleh berisi beberapa kode.
"""

import difflib
import re

TODO = "TODO"
LOAN = "PINJAM"  # dibayar pakai uang tabungan: jadi utang
CODE_CATEGORIES = {
    "KOSAN": "Kos & Tempat Tinggal",
    "MKNMM": "Makan & Minum",
    "TBG": "Tabungan",
    "LAIN": "Lain-lain",
}
PIN = "PIN"  # sematkan: tugas penting yang diingatkan tiap pagi dan malam
MOVE = "PINDAH"  # tabungan dipindah ke satu pos: menambah anggaran pos itu dan jadi utang
CODES = (TODO, PIN, LOAN, MOVE, *CODE_CATEGORIES)

# Di depan @ tidak boleh huruf (supaya alamat email bukan kode), kecuali akhiran nominal: "15K@mknmm", "1,5jt@tbg".
CODE_BEFORE = r"(?:(?<![A-Za-z_/@.])|(?<=\dk)|(?<=\drb)|(?<=\djt)|(?<=\dribu)|(?<=\djuta))"
# Satu spasi sesudah @ masih diterima ("@ mknmm" dari keyboard HP).
_CODE_RE = re.compile(CODE_BEFORE + r"@[ \t]?(" + "|".join(CODES) + r")(?![\w@]|\.\w)", re.I)
_ASK_RE = re.compile(r"^(?:apa\s+)?(?:daftar\s+|list\s+)?kode(?:\s*unik)?(?:nya)?(?:\s+apa(?:\s+(?:aja|saja))?)?[\s?!.]*$", re.I)
_LAST_WORD_RE = re.compile(r"(?<![\w./@])@([A-Za-z]{2,10})[\s.!]*$")
_FILLER = {"ya", "yaa", "dong", "deh", "aja", "saja", "tolong", "makasih", "thanks", "nih", "kak"}

CODE_HELP = (
    "🔖 Kode unik (taruh di belakang perintah):\n"
    "• @TODO — kegiatan/tugas: \"lari besok jam 05.00 @TODO\"\n"
    "• @PIN — sematkan tugas penting (diingatkan tiap pagi & malam): \"tagih deposit kos @PIN\"\n"
    "• @KOSAN — bayar kos: \"bayar kos 1,55jt @KOSAN\"\n"
    "• @MKNMM — makan & minum: \"nasi padang 18rb @MKNMM\"\n"
    "• @TBG — tabungan: \"nabung 2jt @TBG\"\n"
    "• @LAIN — lain-lain: \"parkir 2rb @LAIN\"\n"
    "• @PINJAM — dibayar pakai uang tabungan (jadi utang): \"denda motor 300rb @PINJAM\"\n"
    "• @PINDAH — pindahkan tabungan ke satu pos (jadi utang): \"300rb @PINDAH @LAIN\"\n"
    "  Bayar utangnya: \"bayar utang 100rb\" atau \"lunasi utang\". Cek: \"utang\".\n"
    "• Pemasukan tambahan ke satu pos (siklus ini saja): \"dapet fee 200rb @MKNMM\"\n"
    "Tanpa kode juga bisa; bot menebak seperti biasa. Lupa kodenya? Ketik \"kode unik\"."
)


def has_code(text: str, code: str) -> bool:
    return any(m.group(1).upper() == code for m in _CODE_RE.finditer(text or ""))


def asks_codes(text: str) -> bool:
    return bool(_ASK_RE.match((text or "").strip()))


def unknown_code(text: str) -> str | None:
    """Kode salah ketik di akhir pesan (mis. @MAKAN, @TOD). Sebutan lain seperti @budi dibiarkan."""
    if _CODE_RE.search(text):
        return None
    m = _LAST_WORD_RE.search(text or "")
    if m and difflib.get_close_matches(m.group(1).upper(), CODES, n=1, cutoff=0.6):
        return m.group(1)
    return None


def strip_codes(text: str) -> str:
    """Tanpa kode -> teks dikembalikan apa adanya (baris baru penting untuk CV yang ditempel)."""
    if not _CODE_RE.search(text or ""):
        return text or ""
    return re.sub(r"[ \t]{2,}", " ", _CODE_RE.sub(" ", text)).strip()


def code_category(text: str) -> str | None:
    """Kategori dari kode keuangan pertama di teks (untuk keterangan foto struk)."""
    for m in _CODE_RE.finditer(text or ""):
        category = CODE_CATEGORIES.get(m.group(1).upper())
        if category:
            return category
    return None


def _clean(segment: str) -> str:
    return re.sub(r"^(?:[\s,;.]|(?:dan|terus|lalu)(?!\w))+|[\s,;]+$", "", segment, flags=re.I)


def split_coded(text: str, has_amount) -> list[tuple[str, str | None]]:
    """Pesan berkode -> [(teks, KODE | None)]. [] bila tidak ada kode. Sisa sesudah kode terakhir yang
    bernominal jadi bagian tanpa kode; yang tanpa nominal dianggap lanjutan bagian terakhir."""
    found = list(_CODE_RE.finditer(text or ""))
    if not found:
        return []
    parts: list[tuple[str, str | None]] = []
    if not _clean(text[: found[0].start()]):  # kode ditaruh di depan: berlaku untuk teks sesudahnya
        ends = [m.start() for m in found[1:]] + [len(text)]
        parts = [(_clean(text[m.end():end]), m.group(1).upper()) for m, end in zip(found, ends, strict=True)]
        return [(seg, code) for seg, code in parts if seg]
    prev = 0
    for m in found:
        seg = _clean(text[prev: m.start()])
        if seg:
            parts.append((seg, m.group(1).upper()))
        prev = m.end()
    tail = _clean(text[prev:])
    if tail and parts and not all(w.lower().strip(".!") in _FILLER for w in tail.split()):
        if has_amount(tail):
            parts.append((tail, None))
        else:
            seg, code = parts[-1]
            parts[-1] = (f"{seg} {tail}", code)
    return parts
