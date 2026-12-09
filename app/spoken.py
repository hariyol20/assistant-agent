"""Rapikan hasil transkripsi voice note dengan KODE sebelum masuk ke agent.

Parser nominal membaca angka ("25rb", "25.000"), bukan kata. Transkripsi kadang menulis
"dua puluh lima ribu", jadi kata bilangan diubah menjadi angka. Hanya diubah bila jelas
bilangan uang (ada ratus/ribu/juta) atau mengikuti "jam/pukul/tanggal"; "dua porsi" tetap.
"""

import re
from decimal import Decimal

_UNITS = {
    "nol": 0, "satu": 1, "dua": 2, "tiga": 3, "empat": 4, "lima": 5,
    "enam": 6, "tujuh": 7, "delapan": 8, "sembilan": 9,
}
_FIXED = {"sepuluh": 10, "sebelas": 11, "seratus": 100}
_SCALES = {"ribu": 1000, "rb": 1000, "juta": 1_000_000, "jt": 1_000_000}
_SE_SCALES = {"seribu": 1000, "sejuta": 1_000_000}
_SLANG = {"seceng": 1000, "goceng": 5000, "ceban": 10_000, "goban": 50_000, "gocap": 50_000}

_NUMBER_WORDS = set(_UNITS) | set(_FIXED) | set(_SE_SCALES) | {"belas", "puluh", "ratus", "setengah"}
_WORD = "|".join(sorted(_NUMBER_WORDS | set(_SCALES), key=len, reverse=True))
_TOKEN = rf"(?:\d+(?:[.,]\d+)*|(?:{_WORD})(?![a-z]))"
# Deretan bilangan: token dipisah spasi/strip saja, jadi koma dan titik memutus deretan.
_RUN_RE = re.compile(rf"(?<![\w.,]){_TOKEN}(?:[ \-]+{_TOKEN})*", re.IGNORECASE)
_TIME_CONTEXT_RE = re.compile(r"(?:jam|pukul|tanggal|tgl)\.?\s*$", re.IGNORECASE)
_SLANG_RE = re.compile(rf"(?<!\w)({'|'.join(_SLANG)})(?!\w)", re.IGNORECASE)


def _value(tokens: list[str]) -> Decimal | None:
    """Nilai deretan token; None bila susunannya bukan satu bilangan ("dua tiga")."""
    total = Decimal(0)  # bagian ribuan/jutaan yang sudah jadi
    section = Decimal(0)  # bagian < 1000 yang sedang disusun
    current: Decimal | None = None  # angka yang menunggu satuannya
    last_scale = 0
    for tok in tokens:
        if tok in _UNITS or tok[0].isdigit():
            if current is not None:
                return None
            if tok in _UNITS:
                current = Decimal(_UNITS[tok])
            elif re.fullmatch(r"\d+,\d+", tok):
                current = Decimal(tok.replace(",", "."))
            elif re.fullmatch(r"\d{1,3}(?:\.\d{3})+|\d+", tok):
                current = Decimal(tok.replace(".", ""))
            else:
                return None
        elif tok in _FIXED:
            if current is not None:
                return None
            section += _FIXED[tok]
        elif tok in ("belas", "puluh", "ratus"):
            if current is None:
                return None
            section += current + 10 if tok == "belas" else current * (10 if tok == "puluh" else 100)
            current = None
        elif tok in _SCALES:
            amount = section + (current or 0)
            if amount <= 0:
                return None
            last_scale = _SCALES[tok]
            total += amount * last_scale
            section, current = Decimal(0), None
        elif tok in _SE_SCALES:
            if current is not None:
                return None
            last_scale = _SE_SCALES[tok]
            total += last_scale
        elif tok == "setengah":
            if current is not None:  # "dua setengah juta"
                current += Decimal("0.5")
            elif last_scale and not section:  # "sejuta setengah"
                total += Decimal(last_scale) / 2
            else:
                return None
    return total + section + (current or 0)


def _fmt(value: Decimal) -> str:
    n = int(value)
    return f"{n:,}".replace(",", ".") if n >= 1000 else str(n)


def words_to_numbers(text: str) -> str:
    def replace(m: re.Match[str]) -> str:
        run = m.group(0)
        tokens = [t.lower() for t in re.split(r"[ \-]+", run)]
        if not any(t in _NUMBER_WORDS for t in tokens):
            return run  # "25 ribu" sudah dipahami parser
        money = any(t in _SCALES or t in _SE_SCALES or t in ("ratus", "seratus") for t in tokens)
        after_time_word = bool(_TIME_CONTEXT_RE.search(text[: m.start()]))
        if not money and not after_time_word:
            return run
        value = _value(tokens)
        if value is None or value != value.to_integral_value():
            return run
        return _fmt(value)

    out = _RUN_RE.sub(replace, text)
    return _SLANG_RE.sub(lambda m: _fmt(Decimal(_SLANG[m.group(1).lower()])), out)


def normalize_transcript(text: str) -> str:
    """Kalimat transkripsi -> bentuk seperti pesan ketikan: antar-kalimat jadi koma, angka jadi digit."""
    t = re.sub(r"\s+", " ", text or "").strip()
    t = re.sub(r"(?<=\w)[.!?]+ +(?=\w)", ", ", t)
    return words_to_numbers(t.rstrip(" .!?,"))
