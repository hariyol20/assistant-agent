"""Parsing nominal, tanggal, dan item transaksi dengan KODE (bukan LLM).

LLM hanya boleh menyalin potongan teks ("25rb", "kemarin"); angka dan tanggal
akhirnya selalu dihitung di sini, dan nominal dari LLM harus cocok dengan salah
satu nominal yang benar-benar ada di pesan pengguna.
"""

import calendar
import re
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from app.when import _MONTH_RE_PART, DAY_INDEX, month_number

# --- Nominal ----------------------------------------------------------------------

_MULTIPLIER = {"": 1, "rb": 1000, "ribu": 1000, "k": 1000, "jt": 1_000_000, "juta": 1_000_000}

_AMOUNT_RE = re.compile(
    r"""
    (?<![\w.,])                       # tidak menempel ke kata/angka lain
    (?P<rp>rp\.?\s*)?
    (?P<num>\d+(?:[.,]\d+)*)
    (?:\s*(?P<suf>ribu|rb|k|juta|jt)(?![a-z]))?
    (?![\w])
    """,
    re.IGNORECASE | re.VERBOSE,
)
# Tahun pada tanggal ("20 November 2026", "tahun 2026", "2026-11-20") bukan nominal.
_BEFORE_YEAR_RE = re.compile(
    r"(?<![a-z])(?:januari|februari|maret|april|mei|juni|juli|agustus|september|oktober|november|"
    r"desember|jan|feb|mar|apr|jun|jul|agu|agt|ags|aug|sep|sept|okt|oct|nov|des|dec|tahun|thn)\.?\s*$",
    re.IGNORECASE,
)


def _is_year(m: re.Match[str], value: int) -> bool:
    if m.group("rp") or m.group("suf") or len(m.group("num")) != 4 or not 2000 <= value <= 2099:
        return False
    if re.match(r"-\d{1,2}(?!\d)", m.string[m.end():]):
        return True
    before = m.string[: m.start()]
    return bool(_BEFORE_YEAR_RE.search(before) or re.search(r"(?<!\d)\d{1,2}/\d{1,2}/$", before))


# Angka polos (tanpa Rp/akhiran) di bawah ini dianggap bukan uang ("2 porsi", "jam 10").
MIN_PLAIN_AMOUNT = 100


def _number_value(num: str, suffix: str) -> Decimal | None:
    """Ubah teks angka gaya Indonesia menjadi Decimal (belum dikali akhiran)."""
    if num.isdigit():
        return Decimal(num)
    if suffix:
        # Dengan akhiran: koma selalu desimal ("2,5jt"); titik desimal kecuali
        # pola ribuan persis ("1.500rb" = 1.500 ribu).
        if re.fullmatch(r"\d+,\d+", num):
            return Decimal(num.replace(",", "."))
        if re.fullmatch(r"\d{1,3}(?:\.\d{3})+", num):
            return Decimal(num.replace(".", ""))
        if re.fullmatch(r"\d+\.\d+", num):
            return Decimal(num)
        return None
    # Tanpa akhiran: titik = pemisah ribuan ("5.729.000"), koma 3 digit = gaya Inggris
    # ("15,000"), ",00" di ujung = sen nol ("15.000,00").
    if re.fullmatch(r"\d{1,3}(?:\.\d{3})+", num):
        return Decimal(num.replace(".", ""))
    if re.fullmatch(r"\d{1,3}(?:,\d{3})+", num):
        return Decimal(num.replace(",", ""))
    # Gaya Inggris lengkap dengan sen ("18,000.00"), dipakai bukti bayar bank seperti BCA.
    if re.fullmatch(r"\d{1,3}(?:,\d{3})+\.\d{2}", num):
        return Decimal(num.replace(",", ""))
    m =re.fullmatch(r"(\d{1,3}(?:\.\d{3})*|\d+),(\d{1,2})", num)
    if m:
        return Decimal(m.group(1).replace(".", "") + "." + m.group(2))
    return None


def _match_value(m: re.Match[str]) -> int | None:
    suffix = (m.group("suf") or "").lower()
    value = _number_value(m.group("num"), suffix)
    if value is None:
        return None
    try:
        total = value * _MULTIPLIER[suffix]
    except InvalidOperation:  # pragma: no cover
        return None
    if total != total.to_integral_value() or total <= 0:
        return None
    result = int(total)
    if not suffix and not m.group("rp") and result < MIN_PLAIN_AMOUNT:
        return None
    return result


@dataclass(frozen=True)
class AmountToken:
    start: int
    end: int
    value: int
    text: str


_URL_MASK_RE = re.compile(r"(?:https?://|www\.)\S+", re.IGNORECASE)


def mask_urls(text: str) -> str:
    """Alamat web diganti spasi (panjang sama): angka di dalam link bukan nominal."""
    return _URL_MASK_RE.sub(lambda m: " " * len(m.group(0)), text)


def find_amounts(text: str) -> list[AmountToken]:
    """Semua nominal di teks, berurutan. Angka di dalam link diabaikan."""
    found = []
    for m in _AMOUNT_RE.finditer(mask_urls(text)):
        value = _match_value(m)
        if value is not None and not _is_year(m, value):
            found.append(AmountToken(m.start(), m.end(), value, m.group(0).strip()))
    return found


def parse_amount(text: str | None) -> int | None:
    """Teks yang isinya satu nominal ("25rb", "Rp 15.000") -> rupiah. Selain itu None."""
    if not text:
        return None
    s = text.strip()
    tokens = find_amounts(s)
    if len(tokens) != 1:
        return None
    t = tokens[0]
    if s[: t.start].strip() or s[t.end :].strip(" .,"):
        return None
    return t.value


# --- Nominal dari struk: format mengikuti struknya --------------------------------

MONEY_MIN, MONEY_MAX = 100, 1_000_000_000  # rupiah; di luar ini hampir pasti salah baca
_MONEY_WORDS_RE = re.compile(r"(?<![a-z])(?:rp|idr|rupiah|total|jumlah)(?![a-z])\.?", re.IGNORECASE)
_MONEY_SUFFIX_RE = re.compile(r"\d\s*(?:ribu|rb|juta|jt|k)(?![a-z])", re.IGNORECASE)
_MONEY_SPACED_RE = re.compile(r"\d{1,3}(?: \d{3})+(?:[.,]\d{1,2})?")
_MONEY_TOKEN_RE = re.compile(r"\d(?:[\d.,'’]*\d)?")


def _grouped(groups: list[str]) -> bool:
    """Kelompok ribuan sah: yang pertama 1-3 digit, sisanya tepat 3 digit."""
    return 1 <= len(groups[0]) <= 3 and all(len(g) == 3 for g in groups[1:])


def _money_number(token: str) -> Decimal | None:
    """Satu angka dengan pemisah apa pun -> nilai. Pemisah dibaca dari POLANYA, bukan dari daftar format:
    titik/koma yang diikuti tepat 3 digit = ribuan (konteks rupiah), diikuti 1-2 digit = sen."""
    token = token.replace("'", "").replace("’", "")
    seps = re.findall(r"[.,]", token)
    if not seps:
        return Decimal(token)
    groups = re.split(r"[.,]", token)
    head, tail = groups[:-1], groups[-1]
    if len(tail) == 3:  # ribuan: semua pemisah harus sama ("1.234.567" atau "1,234,567")
        return Decimal("".join(groups)) if len(set(seps)) == 1 and _grouped(groups) else None
    if len(tail) in (1, 2):  # sen: pemisah terakhir desimal, sisanya (bila ada) ribuan dengan tanda berbeda
        if len(head) > 1 and (len(set(seps[:-1])) != 1 or seps[0] == seps[-1] or not _grouped(head)):
            return None
        return Decimal("".join(head) + "." + tail)
    return None


def parse_money(raw: str | None) -> int | None:
    """Total dari struk/bukti bayar -> rupiah bulat, apa pun gaya penulisannya: "18.000", "18,000.00",
    "Rp 18.000,-", "IDR18,000.00", "18 000", "1.234.567,50", "18000", "18rb". Teks lain di dalamnya
    (kata, dua angka) -> None. Sen dibulatkan ke rupiah terdekat."""
    text = _MONEY_WORDS_RE.sub(" ", str(raw or "")).replace(":", " ").strip()
    if not text:
        return None
    if _MONEY_SUFFIX_RE.search(text):
        return parse_amount(text)
    text = re.sub(r"\s*[.,/]?\s*[-–]+\s*$", "", text).strip()  # ",-" ".-" "/-" di ujung
    if not re.fullmatch(r"[\d.,'’ ]+", text):
        return None
    if _MONEY_SPACED_RE.fullmatch(text):
        text = text.replace(" ", "")
    tokens = _MONEY_TOKEN_RE.findall(text)
    if len(tokens) != 1 or re.sub(r"[\d.,'’]", "", text).strip():
        return None
    value = _money_number(tokens[0])
    if value is None:
        return None
    rupiah = int(value.quantize(Decimal(1), rounding=ROUND_HALF_UP))
    return rupiah if MONEY_MIN <= rupiah <= MONEY_MAX else None


# --- Tanggal ----------------------------------------------------------------------

_RELATIVE_DAYS = [
    (r"kemar[ie]n\s+lusa", -2),
    (r"kemar[ie]n|kmrn|kmarin|kmren|semalam|semalem", -1),
    (r"hari\s+ini|tadi|barusan|td", 0),
    (r"besok|bsk|esok", 1),
    (r"lusa", 2),
]
_AGO_WORDS = {"se": 1, "satu": 1, "dua": 2, "tiga": 3, "empat": 4, "lima": 5, "enam": 6, "tujuh": 7}
# Kata sambung di depan tanggal ikut dibuang dari nama catatan: "pada tanggal 22 Des", "di hari kemarin".
_DATE_RE = re.compile(
    r"(?<![\w/.,-])(?:(?:pada|di|untuk|utk|buat)\s+)?(?:hari\s+(?!ini(?!\w)|lalu(?!\w)))?(?:"
    r"(?P<ago>\d{1,2}|" + "|".join(_AGO_WORDS) + r")\s*hari\s+(?:(?:yang|yg)\s+)?lalu"
    # "minggu lalu" = pekan lalu, bukan hari Minggu ("hari minggu kemarin" tetap hari Minggu).
    r"|(?P<dn>senin|selasa|rabu|kamis|jum'?at|sabtu|ahad|(?<=hari )minggu)\s+(?:kemar[ie]n|lalu)"
    r"|(?:(?:"
    + "|".join(f"(?P<r{i}>{p})" for i, (p, _) in enumerate(_RELATIVE_DAYS))
    + r")(?:\s+(?:pagi|siang|sore|malam)(?!\w))?)"
    r"|(?:tgl|tanggal)\.?\s*(?P<day>\d{1,2})"
    r"(?:\s+(?P<tm>" + _MONTH_RE_PART + r")(?![a-z])(?:\s+(?P<ty>\d{4}))?"
    r"|/(?P<tmm>\d{1,2})(?:/(?P<tyy>\d{2,4}))?)?"
    r"|(?P<d2>\d{1,2})\s+(?P<m2>" + _MONTH_RE_PART + r")(?![a-z])(?:\s+(?P<y2>\d{4}))?"
    r"|(?P<d3>\d{1,2})/(?P<m3>\d{1,2})(?:/(?P<y3>\d{2,4}))?"
    r"|(?P<iso>\d{4}-\d{2}-\d{2})"
    r")(?![\w/-])",
    re.IGNORECASE,
)
# Tanpa tahun, "22 des" dianggap tanggal lampau hanya bila paling lama segini; lebih jauh = rencana (to-do):
# "bayar kos 20 jan" yang diketik 23 Desember berarti Januari depan, bukan 11 bulan lalu.
BACKDATE_DAYS = 62


def _calendar_date(day: int, month: int, year_text: str | None, today: date, prefer_past: bool) -> date | None:
    """Tanggal yang menyebut bulan. Tanpa tahun: kejadian terakhirnya, asalkan masih dekat."""
    year = int(year_text) if year_text else today.year
    year += 2000 if year < 100 else 0
    try:
        value = date(year, month, day)
        if year_text or not prefer_past:
            return value
        if value > today:
            value = date(year - 1, month, day)
    except ValueError:
        return None
    return value if (today - value).days <= BACKDATE_DAYS else None


def _shift_month(d: date, months: int) -> tuple[int, int]:
    idx = d.year * 12 + (d.month - 1) + months
    return idx // 12, idx % 12 + 1


@dataclass(frozen=True)
class DateToken:
    start: int
    end: int
    value: date
    named_month: bool = False  # "22 des", "22/12": tanggal yang menyebut bulan


def find_dates(text: str, today: date, prefer_past: bool = True) -> list[DateToken]:
    """Semua ungkapan tanggal di teks: "kemarin", "2 hari lalu", "senin kemarin", "tgl 5", "22 des", "22/12".
    "tgl 5" = tanggal 5 bulan ini; jika prefer_past dan tanggal itu belum lewat, pakai bulan lalu (untuk mencatat
    pengeluaran)."""
    out = []
    for m in _DATE_RE.finditer(text):
        g = m.groupdict()
        value: date | None = None
        named = False
        if g["iso"]:
            try:
                value = date.fromisoformat(g["iso"])
            except ValueError:
                value = None
        elif g["ago"]:
            ago = g["ago"].lower()
            days = _AGO_WORDS.get(ago) or int(ago)
            value = today - timedelta(days=days)
        elif g["dn"]:
            back = (today.weekday() - DAY_INDEX[g["dn"].lower().replace("'", "")]) % 7 or 7
            value = today - timedelta(days=back)
        elif g["day"] and (g["tm"] or g["tmm"]):
            month = month_number(g["tm"]) if g["tm"] else int(g["tmm"])
            value = _calendar_date(int(g["day"]), month or 0, g["ty"] or g["tyy"], today, prefer_past)
            named = True
        elif g["day"]:
            day = int(g["day"])
            year, month = today.year, today.month
            if prefer_past and day > today.day:
                year, month = _shift_month(today, -1)
            if 1 <= day <= calendar.monthrange(year, month)[1]:
                value = date(year, month, day)
        elif g["d2"]:
            value = _calendar_date(int(g["d2"]), month_number(g["m2"]) or 0, g["y2"], today, prefer_past)
            named = True
        elif g["d3"]:
            # "1/2 ekor" dan "3/4" adalah pecahan, "24/7" = buka terus: bukan tanggal.
            plain_fraction = not g["y3"] and len(g["m3"]) == 1 and int(g["d3"]) <= 12
            if not plain_fraction and f"{g['d3']}/{g['m3']}" != "24/7":
                value = _calendar_date(int(g["d3"]), int(g["m3"]), g["y3"], today, prefer_past)
                named = True
        else:
            for i, (_, offset) in enumerate(_RELATIVE_DAYS):
                if g[f"r{i}"]:
                    value = today + timedelta(days=offset)
                    break
        if value is not None:
            out.append(DateToken(m.start(), m.end(), value, named))
    return out


def parse_date(text: str | None, today: date, prefer_past: bool = True) -> date | None:
    """Tanggal pertama di teks ("kemarin", "tadi", "lusa", "tgl 5", "2026-12-01")."""
    if not text:
        return None
    found = find_dates(text, today, prefer_past)
    return found[0].value if found else None


# --- Ya / tidak ------------------------------------------------------------------

_YES = {
    "ya", "y", "iya", "iy", "yes", "yup", "ok", "oke", "okay", "okey", "gas", "lanjut",
    "betul", "bener", "benar", "boleh", "sip", "siap", "yoi", "mulai", "yaudah", "ya udah",
    "ya mulai", "iya mulai", "mulai aja", "ya catat", "yakin", "ya yakin", "iya yakin",
}
_NO = {
    "tidak", "tdk", "gak", "ga", "nggak", "ngga", "enggak", "engga", "no", "nope", "batal",
    "batalin", "jangan", "cancel", "gajadi", "ga jadi", "gak jadi", "nggak jadi", "enggak jadi",
}
_RECORD_ONLY = {"catat aja", "catat saja", "catat doang", "catat", "catet aja", "catat aja ya"}
_UNDO = {"undo", "batalkan", "batalin yang tadi", "urungkan", "undo dong", "undo ya"}


def normalize(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s,.]", " ", text.lower())).strip(" .,")


def yes_no(text: str) -> str | None:
    """'yes' | 'no' | 'record_only' | None."""
    t = normalize(text)
    if t in _RECORD_ONLY:
        return "record_only"
    if t in _YES:
        return "yes"
    if t in _NO:
        return "no"
    return None


def is_undo(text: str) -> bool:
    return normalize(text) in _UNDO


# --- Kategori otomatis (cadangan bila LLM tidak dipakai/gagal) ------------------

# Empat kategori. Makan = makan utama; jajan/kopi/cemilan dan semua selain Kos, Makan,
# Tabungan = Lain-lain (keputusan pengguna 8 Des 2026).
CATEGORY_KEYWORDS: dict[str, list[str]] = {
    "Makan & Minum": [
        "makan", "sarapan", "makan siang", "makan malam", "minum", "air minum", "galon", "aqua", "beras",
        "bakso", "nasi", "ayam", "mie", "mi", "soto", "sate", "gofood", "grabfood", "shopeefood",
        "warteg", "padang", "buah", "sayur", "indomie", "lauk", "geprek", "pecel", "burger", "pizza",
        "kfc", "mcd",
    ],
    "Lain-lain": [
        # jajan
        "jajan", "jajanan", "kopi", "teh", "es", "es krim", "boba", "jus", "susu", "snack", "cemilan",
        "gorengan", "martabak", "seblak", "cilok", "dimsum", "roti", "donat", "kue", "coklat", "keripik",
        "warkop", "nongkrong",
        # transport
        "parkir", "grab", "gojek", "ojol", "ojek", "bensin", "bbm", "pertalite", "pertamax", "angkot",
        "bus", "krl", "kereta", "transjakarta", "mrt", "lrt", "tol", "taksi", "maxim", "travel",
        "servis motor", "ban", "tiket",
        # listrik, pulsa, kebutuhan
        "listrik", "token listrik", "token", "pln", "pulsa", "kuota", "paket data", "internet", "wifi",
        "indihome", "sabun", "sampo", "shampo", "odol", "pasta gigi", "laundry", "deterjen", "detergen",
        "tisu", "tissue", "sikat", "alat mandi", "perlengkapan", "pembalut", "sandal", "gas",
        "tabung gas", "skincare", "facial", "sunscreen", "serum",
        # kesehatan, hiburan, sosial, belajar
        "obat", "apotek", "dokter", "klinik", "vitamin", "masker", "bpjs", "nonton", "bioskop",
        "netflix", "spotify", "game", "kondangan", "traktir", "kado", "hadiah", "youtube", "karaoke",
        "patungan", "sedekah", "infak", "kursus", "buku", "cetak cv", "print", "fotokopi",
        "sertifikasi", "udemy", "coursera", "seminar", "webinar", "les",
        # nama lama / umum
        "lain lain", "lainnya", "cadangan", "transport", "kesehatan", "hiburan", "kebutuhan harian",
    ],
    "Kos & Tempat Tinggal": ["kos", "kost", "kosan", "kostan", "sewa kamar", "bayar kos"],
    "Tabungan": ["nabung", "tabung", "tabungan", "reksadana", "investasi"],
}
DEFAULT_CATEGORY = "Lain-lain"
MEAL_CATEGORY = "Makan & Minum"
_JAJAN_RE = re.compile(r"(?<!\w)jajan(?:an)?(?!\w)")


def guess_category(description: str) -> str | None:
    """Kategori dari kata kunci; frasa terpanjang menang, "jajan" selalu Lain-lain.
    None jika tidak ada."""
    t = normalize(description)
    if _JAJAN_RE.search(t):
        return DEFAULT_CATEGORY
    best: tuple[int, str] | None = None
    for category, words in CATEGORY_KEYWORDS.items():
        for w in words:
            if re.search(rf"(?<!\w){re.escape(w)}(?!\w)", t) and (best is None or len(w) > best[0]):
                best = (len(w), category)
    return best[1] if best else None


_MEAL_RE = re.compile(r"(?<!\w)(sarapan|sahur|makan)(?!\w)", re.I)


def is_main_meal(description: str, message: str = "") -> bool:
    """Sarapan/sahur/makan = Makan & Minum walau LLM memilih lain. Kata jajan/kopi/sabun dst. di deskripsi
    tetap membuatnya Lain-lain."""
    d = normalize(description)
    if _JAJAN_RE.search(d) or any(
        re.search(rf"(?<!\w){re.escape(w)}(?!\w)", d) for w in CATEGORY_KEYWORDS[DEFAULT_CATEGORY]
    ):
        return False
    return bool(_MEAL_RE.search(d) or _MEAL_RE.search(message or ""))


# --- Koreksi kategori: "yang bubur ayam itu dimasukkan ke uang makan" ---------------

_CAT_WORD = r"(?:makan(?:\s*(?:&|dan|\+)?\s*minum(?:an)?)?|lain[\s\-]*lain|lainnya|jajan|kos(?:t|an)?|tabungan)"
_FIX_VERB = r"(?:di\s*)?(?:masuk(?:kan|in)?|pindah(?:kan|in)?|ganti|ubah|kategori(?:nya)?)"
_FIX_TO = r"(?:\s*(?:ke\s*dalam|kedalam|ke|jadi|di))?(?:\s+(?:uang|pos|kategori|budget|anggaran|bagian))?"
_FIX_TAIL = r"(?:\s+(?:ya|aja|saja|dong|deh))?[\s.!]*$"
_FIX_AFTER_RE = re.compile(  # "yang X itu dimasukkan ke makan"
    rf"^(?P<target>.*?)\s*(?<!\w){_FIX_VERB}{_FIX_TO}\s*(?P<cat>{_CAT_WORD}){_FIX_TAIL}", re.I)
_FIX_BEFORE_RE = re.compile(  # "pindahkan yang X ke makan"
    rf"^(?:tolong\s+)?{_FIX_VERB}\s+(?P<target>(?:yang|yg)\s+.+?)\s+(?:ke\s*dalam|kedalam|ke|jadi)"
    rf"(?:\s+(?:uang|pos|kategori))?\s*(?P<cat>{_CAT_WORD}){_FIX_TAIL}", re.I)
_REFERS_RE = re.compile(r"(?<!\w)(yang|yg|itu|tadi)(?!\w)|^\s*\d+[.)]?\s*$", re.I)


def strip_fix_verb(text: str) -> str:
    """Buang "... dimasukkan ke" di ujung kalimat koreksi, sisakan yang dimaksud."""
    return re.sub(rf"\s*(?<!\w){_FIX_VERB}{_FIX_TO}\s*$", "", text, flags=re.I)


def match_category_fix(text: str) -> tuple[str, str] | None:
    """(catatan yang dimaksud, kata kategori) bila pesan memindahkan pengeluaran yang SUDAH ada ke pos lain.
    Harus ada penunjuk ("yang", "itu", "tadi", atau nomor): "beli nasi 10k masukin ke makan" tetap catatan
    baru. Target "" = catatan terakhir."""
    t = " ".join((text or "").split())
    m = _FIX_BEFORE_RE.match(t) or _FIX_AFTER_RE.match(t)
    if not m or not _REFERS_RE.search(m.group("target")):
        return None
    target = m.group("target")
    for found in find_amounts(target):
        target = target.replace(found.text, " ")
    target = re.sub(r"(?<!\w)(untuk|yang|yg|kalau|kalo|tolong|eh|itu|tadi|beli|bayar|nya)(?!\w)", " ", target, flags=re.I)
    return " ".join(target.split()).strip(" ,.:;-"), m.group("cat")


# --- Pemasukan --------------------------------------------------------------------

_INCOME_RE = re.compile(
    r"(?<!\w)(kiriman|transferan|uang bulanan|bulanan|gaji|gajian|pemasukan|dapet|dapat|"
    r"terima|fee|honor|bonus|thr|cair)(?!\w)",
    re.IGNORECASE,
)
_BASE_INCOME_RE = re.compile(r"(?<!\w)(gaji|gajian|kiriman|uang bulanan|bulanan|transferan ortu)(?!\w)", re.I)
# "bonus gaji", "THR", "uang lembur" tetap pemasukan tambahan.
_EXTRA_INCOME_RE = re.compile(r"(?<!\w)(bonus|thr|lembur|insentif|fee|honor)(?!\w)", re.I)


def looks_like_income(text: str) -> bool:
    """Heuristik cadangan (tanpa LLM): "kiriman masuk 5.729.000", "dapet fee 500rb"."""
    if _INCOME_RE.search(text):
        return True
    return bool(re.search(r"(?<!\w)masuk(?!\w)", text, re.I)) and guess_category(text) is None


def looks_like_base_income(text: str) -> bool:
    return bool(_BASE_INCOME_RE.search(text)) and not _EXTRA_INCOME_RE.search(text)


# --- Memecah pesan menjadi item ---------------------------------------------------

# Pemisah item: titik koma, baris baru, koma yang tidak di antara dua angka, "dan"/"sama"/"+".
_SPLIT_RE = re.compile(r"[;\n]|(?<!\d),|,(?!\d)|\s+(?:dan|sama|terus|\+)\s+", re.IGNORECASE)
_FILLER_RE = re.compile(
    r"^(?:(?:tadi|td|habis|abis|barusan|buat|untuk|utk|beli|aku|saya|gue|gw|udah|sudah)\s+)+",
    re.IGNORECASE,
)


@dataclass
class ParsedItem:
    description: str
    amount: int | None
    amount_text: str | None
    tx_date: date
    has_own_date: bool = False
    extra_amounts: list[int] = field(default_factory=list)


# Kata perintah bukan bagian nama catatan: "tolong catat pengeluaran makan" -> "Makan".
_RECORD_WORDS_RE = re.compile(
    r"^(?:(?:tolong|mau|bisa|boleh|ada)\s+)*"
    r"(?:(?:(?:catat(?:kan|in)?|catet(?:in)?|tambah(?:kan|in)?|masuk(?:kan|in)?|input(?:kan)?)\s+)?"
    r"pengeluaran(?:ku)?(?!\w)|(?:catat(?:kan|in)?|catet(?:in)?)(?!\w))[\s:,\-]*",
    re.IGNORECASE,
)
_FORGOT_RE = re.compile(r"(?<!\w)(?:(?:yang|yg)\s+)?lupa\s+(?:(?:di)?(?:catat|catet)|nyatat|nyatet|mencatat)(?!\w)", re.I)


def clean_description(text: str) -> str:
    t = re.sub(r"\s+", " ", _FORGOT_RE.sub(" ", text)).strip(" ,.:-=")
    t = _RECORD_WORDS_RE.sub("", t).strip(" ,.:-=")
    t = _FILLER_RE.sub("", t).strip(" ,.:-=")
    t = re.sub(r"\(\s+", "(", re.sub(r"\s+\)", ")", t))
    return (t[:1].upper() + t[1:])[:100] if t else ""


def strip_dates(text: str, today: date) -> str:
    """Teks tanpa ungkapan tanggal (tanggalnya sudah disimpan terpisah, bukan bagian nama catatan)."""
    for d in reversed(find_dates(text, today)):
        text = text[: d.start] + " " + text[d.end :]
    return text


_HARD_SPLIT_RE = re.compile(r"[;\n]|(?<!\d),|,(?!\d)")
_JOINER_RE = re.compile(r"\s+(?:dan|sama|terus|\+)\s+", re.IGNORECASE)


_BRACKET_RE = re.compile(r"\([^()]*\)")


def _mask_brackets(text: str) -> str:
    """Isi kurung tanpa nominal ditutup (panjang sama): "warteg (telur, tahu) 17k" tidak dipecah di dalamnya."""
    return _BRACKET_RE.sub(lambda m: m.group(0) if find_amounts(m.group(0)) else "_" * len(m.group(0)), text)


def _split_items(text: str) -> list[str]:
    parts, last = [], 0
    for m in _SPLIT_RE.finditer(_mask_brackets(text)):
        parts.append(text[last : m.start()])
        last = m.end()
    return parts + [text[last:]]


def _is_one_item(text: str) -> bool:
    """Tepat satu nominal, ada "+"/"dan"/"sama", dan tidak ada koma/titik koma/baris baru."""
    masked = _mask_brackets(text)
    return (len(find_amounts(text)) == 1 and _JOINER_RE.search(masked) is not None
            and _HARD_SPLIT_RE.search(masked) is None)


def parse_items(text: str, today: date) -> list[ParsedItem]:
    """Pecah "makan siang 25rb, kopi 18k, parkir 2000" menjadi item transaksi."""
    message_dates = find_dates(text, today)
    default_date = message_dates[0].value if len(message_dates) == 1 else today
    items: list[ParsedItem] = []
    # "ayam goreng + nasi 26k": satu nominal untuk beberapa nama = satu catatan (bukan dua item, satu tanpa nominal).
    segments = [text] if _is_one_item(text) else _split_items(text)
    for segment in segments:
        if not segment or not segment.strip():
            continue
        amounts = find_amounts(segment)
        dates = find_dates(segment, today)
        desc = segment
        # Buang nominal dan ungkapan tanggal dari deskripsi (dari belakang agar indeks aman).
        spans = sorted([(a.start, a.end) for a in amounts] + [(d.start, d.end) for d in dates], reverse=True)
        for start, end in spans:
            desc = desc[:start] + " " + desc[end:]
        desc = clean_description(desc)
        if not desc and not amounts:
            continue
        if not desc and amounts and items and items[-1].amount is None:
            # "makan siang, 25rb" -> nominal milik item sebelumnya.
            items[-1].amount, items[-1].amount_text = amounts[-1].value, amounts[-1].text
            continue
        main = amounts[-1] if amounts else None
        items.append(
            ParsedItem(
                description=desc or "Pengeluaran",
                amount=main.value if main else None,
                amount_text=main.text if main else None,
                tx_date=dates[0].value if dates else default_date,
                has_own_date=bool(dates),
                extra_amounts=[a.value for a in amounts[:-1]],
            )
        )
    return items
