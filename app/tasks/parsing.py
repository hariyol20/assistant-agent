"""Parsing pesan to-do dengan KODE: judul, tanggal, jam, prioritas, catatan, pengulangan.

Tanggal/jam memakai app/when.py dengan prefer_past=False (to-do mengarah ke depan).
LLM paling jauh hanya menyalin ungkapan ("besok sore"); nilainya dihitung di sini.
"""

import re
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Any

from app.finance.parsing import guess_category, normalize
from app.when import find_recurrence, first_occurrence, next_occurrence, parse_when, resolve_rule

TASK_RANGES = ["today", "tomorrow", "this_week", "next_week", "date", "open"]
TASK_ACTIONS = ["done", "reschedule", "delete", "reopen"]

_ADD_KW_RE = re.compile(
    r"^\s*(?:tolong\s+)?(?:"
    r"ingetin|ingatin|ingatkan|inget(?:in)?\s+aku|remind(?:er)?|"
    r"(?:catat|catet|tambah(?:in|kan)?|bikin|buat|buatin|bikinin|masukin)\s+(?:tugas|jadwal|agenda|to-?do|kegiatan|acara)|"
    r"to-?do|(?:tugas|jadwal|agenda)\s*:"
    r")(?!\w)",
    re.IGNORECASE,
)
_HEAD_FILLER_RE = re.compile(
    r"^(?:(?:tolong|ingetin|ingatin|ingatkan|inget|remind|reminder|aku|saya|gue|gw|catat|catet|tambah|"
    r"tambahin|tambahkan|bikin|bikinin|buat|buatin|masukin|tugas|jadwal|agenda|todo|to-do|kegiatan|acara|ada|"
    r"harus|mesti|perlu|mau|terus|trus|dan|pas|pada|untuk|utk|kalau|kalo|ya)(?:\s+|\s*:\s*|$)|[:\-–,.]\s*)+",
    re.IGNORECASE,
)
_TAIL_FILLER_RE = re.compile(
    r"(?:\s+(?:ya|yaa|yah|dong|deh|ok|oke|pls|please|tuh|nih|jam|pukul|pada|pas|di|ke|tiap|setiap)|[\s,.;:!\-–])+$",
    re.IGNORECASE,
)
_LOW_RE = re.compile(
    r"(?<!\w)(?:(?:gak|ga|nggak|ngga|enggak|tidak|gk)\s+penting|santai\s+aja|prioritas\s+rendah|prio\s+rendah|"
    r"kal(?:au|o)\s+semp[ae]t)(?!\w)",
    re.IGNORECASE,
)
_HIGH_RE = re.compile(
    r"(?<!\w)(?:penting\s+banget|penting|urgent|urgen|mendesak|prioritas\s+tinggi|prio\s+tinggi)(?!\w)", re.IGNORECASE
)
_NOTES_RE = re.compile(r"[\s,]*[(\[]?(?:catatan|note|notes|ket|keterangan)\s*[:=]\s*(?P<n>[^)\]]+)[)\]]?\s*$", re.I)
_SPLIT_RE = re.compile(r"[;\n]|,(?!\d)|\s+(?:terus|trus|abis\s+itu|habis\s+itu|setelah\s+itu)\s+", re.IGNORECASE)


@dataclass
class TaskDraft:
    title: str
    due_date: date | None
    due_time: time | None
    priority: int = 2
    notes: str | None = None
    recurrence: str | None = None  # daily | weekly:mon | monthly:1

    def to_json(self) -> dict[str, Any]:
        return {
            "title": self.title, "priority": self.priority, "notes": self.notes, "recurrence": self.recurrence,
            "due_date": self.due_date.isoformat() if self.due_date else None,
            "due_time": self.due_time.strftime("%H:%M") if self.due_time else None,
        }

    @classmethod
    def from_json(cls, d: dict[str, Any]) -> "TaskDraft":
        return cls(
            title=d["title"], priority=d.get("priority", 2), notes=d.get("notes"), recurrence=d.get("recurrence"),
            due_date=date.fromisoformat(d["due_date"]) if d.get("due_date") else None,
            due_time=time.fromisoformat(d["due_time"]) if d.get("due_time") else None,
        )


def _blank(text: str, spans: list[tuple[int, int]]) -> str:
    """Ganti potongan teks dengan spasi (indeks tetap)."""
    chars = list(text)
    for s, e in spans:
        for i in range(s, min(e, len(chars))):
            chars[i] = " "
    return "".join(chars)


def clean_title(text: str) -> str:
    t = re.sub(r"[(\[]\s*[)\]]", " ", text)  # sisa "(penting)" setelah kata dibuang
    t = re.sub(r"\s+", " ", t).strip()
    for _ in range(3):
        t = _HEAD_FILLER_RE.sub("", t).strip()
        t = _TAIL_FILLER_RE.sub("", t).strip()
    return (t[:1].upper() + t[1:])[:120] if t else ""


def priority_of(text: str) -> tuple[int, list[tuple[int, int]]]:
    low = list(_LOW_RE.finditer(text))
    if low:
        return 3, [(m.start(), m.end()) for m in low]
    high = list(_HIGH_RE.finditer(text))
    if high:
        return 1, [(m.start(), m.end()) for m in high]
    return 2, []


def priority_from_text(value: Any) -> int | None:
    """Prioritas dari LLM ("tinggi", "high", 1) -> 1/2/3; selain itu None."""
    if isinstance(value, bool) or value in (None, ""):
        return None
    if isinstance(value, int | float):
        return int(value) if value in (1, 2, 3) else None
    v = normalize(str(value))
    if v in ("1", "tinggi", "high", "penting", "urgent"):
        return 1
    if v in ("2", "sedang", "medium", "normal", "biasa"):
        return 2
    if v in ("3", "rendah", "low", "santai"):
        return 3
    return None


def default_date_for_time(tm: time, now_wib: datetime, shift: int = 0) -> date:
    """Jam tanpa tanggal: hari ini, atau besok bila jamnya sudah lewat."""
    today = now_wib.date()
    if shift:
        return today + timedelta(days=shift)
    return today if tm > now_wib.time().replace(second=0, microsecond=0) else today + timedelta(days=1)


def place_recurrence(rule: str, start: date | None, tm: time | None, now_wib: datetime) -> tuple[str, date]:
    """Aturan final + tanggal kejadian pertama (>= hari ini; jam yang sudah lewat = kejadian berikutnya)."""
    today = now_wib.date()
    base = start or today
    rule = resolve_rule(rule, base)
    first = first_occurrence(rule, base)
    if first == today and tm is not None and tm <= now_wib.time():
        first = next_occurrence(rule, first)
    return rule, first


def parse_tasks(text: str, now_wib: datetime) -> list[TaskDraft]:
    """"besok jam 10 meeting sama klien, jam 3 sore bayar listrik" -> 2 tugas.
    Segmen tanpa tanggal mewarisi tanggal segmen sebelumnya."""
    today = now_wib.date()
    notes = None
    m = _NOTES_RE.search(text)
    if m:
        notes = m.group("n").strip()[:500] or None
        text = text[: m.start()]
    km = _ADD_KW_RE.match(text)
    if km:
        text = text[km.end():]
    drafts: list[TaskDraft] = []
    carry: date | None = None
    for seg in _SPLIT_RE.split(text):
        if not seg or not seg.strip():
            continue
        rec = find_recurrence(seg)
        work = _blank(seg, [(rec.start, rec.end)]) if rec else seg
        w = parse_when(work, today, prefer_past=False)
        prio, pspans = priority_of(work)
        title = clean_title(_blank(work, w.spans + pspans))
        if not title:
            if drafts and w.time and drafts[-1].due_time is None and not w.date:
                drafts[-1].due_time = w.time  # "meeting, jam 10"
            continue
        d = w.date or carry
        if w.date:
            carry = w.date
        rule = None
        if rec:
            rule, d = place_recurrence(rec.rule, d, w.time, now_wib)
        elif d is None and w.time is not None:
            d = default_date_for_time(w.time, now_wib, w.day_shift)
        drafts.append(TaskDraft(title, d, w.time, prio, None, rule))
    if drafts and notes:
        drafts[-1].notes = notes
    return drafts


def looks_like_task(text: str, today: date) -> bool:
    """Pesan TANPA nominal yang terlihat seperti to-do (dipakai pengenal pola cadangan)."""
    if "?" in text:
        return False
    if _ADD_KW_RE.match(text) or find_recurrence(text):
        return True
    w = parse_when(text, today, prefer_past=False)
    if w.time is not None:
        return True
    if w.date is not None and w.date > today:
        return True
    return w.date == today and guess_category(text) is None


# --- query ------------------------------------------------------------------------

_QUERY_RE = re.compile(
    r"ngapain|ada\s+apa|apa\s+aja|apa\s+saja|agenda|jadwal|tugas|to-?do|kegiatan|acara|rencana|"
    r"belum\s+(?:selesai|beres|kelar|dikerjain)",
    re.IGNORECASE,
)
_QUESTION_RE = re.compile(
    r"\?|(?<!\w)(?:apa|ngapain|gimana|cek|lihat|liat|list|daftar|tampilkan|tunjukin|mana|kasih\s+tau)(?!\w)",
    re.IGNORECASE,
)
_OPEN_RE = re.compile(r"belum\s+(?:selesai|beres|kelar|dikerjain)|(?<!\w)(?:pending|nunggak|tertunda)(?!\w)", re.I)


_BARE_QUERY_RE = re.compile(r"^\s*(?:tugas|agenda|jadwal|to-?do|kegiatan|acara)(?:ku|nya)?\s+(?P<rest>\S.*?)\s*$",
                            re.IGNORECASE)
_BARE_FILLER = {"yang", "ini", "itu", "aku", "saya", "ku", "dong", "deh", "ya", "aja", "saja", "apa"}


def bare_task_query(text: str, today: date) -> tuple[str, date | None] | None:
    """Permintaan singkat tanpa kata tanya: "tugas hari ini", "tugas besok", "jadwal minggu depan",
    "tugas yang belum selesai". Hanya bila sisanya SEMUA ungkapan waktu/penyaring (bukan judul tugas)."""
    m = _BARE_QUERY_RE.match(text)
    if m is None or "?" in text:
        return None
    rest = m.group("rest")
    if len(rest.split()) > 5:
        return None
    if _OPEN_RE.search(rest):
        return "open", None
    leftover = re.sub(r"(?<!\w)(?:minggu|pekan)\s+(?:ini|depan)(?!\w)", " ", rest, flags=re.I)
    w = parse_when(leftover, today, prefer_past=False)
    if w.time is not None or w.date is None and leftover == rest:
        return None
    for st, en in sorted(w.spans, reverse=True):
        leftover = leftover[:st] + " " + leftover[en:]
    words = [x for x in re.findall(r"\w+", leftover.lower()) if x not in _BARE_FILLER]
    if words or (w.date is None and leftover.strip() == rest.strip()):
        return None
    return query_range(rest, today)


def task_query(text: str, today: date) -> tuple[str, date | None] | None:
    """("today" | "tomorrow" | "this_week" | "next_week" | "open" | "date", tanggal) atau None."""
    bare = bare_task_query(text, today)
    if bare is not None:
        return bare
    if not _QUERY_RE.search(text) or not _QUESTION_RE.search(text) or _ADD_KW_RE.match(text):
        return None
    return query_range(text, today)


def query_range(text: str, today: date) -> tuple[str, date | None]:
    t = text.lower()
    if _OPEN_RE.search(t):
        return "open", None
    if re.search(r"(?:minggu|pekan)\s+depan", t) and not re.search(r"hari\s+minggu\s+depan", t):
        return "next_week", None
    if re.search(r"(?:minggu|pekan)\s+ini|seminggu", t):
        return "this_week", None
    w = parse_when(t, today, prefer_past=False)
    if w.date is None or w.date == today:
        # nama hari/tanggal di masa lalu tetap boleh ("kemarin ngapain aja?")
        past = parse_when(t, today, prefer_past=True).date
        if past is not None and past != today:
            return "date", past
        return "today", None
    if w.date == today + timedelta(days=1):
        return "tomorrow", None
    return "date", w.date


# --- ubah tugas (pengenal pola) ---------------------------------------------------

_DONE_RES = [
    re.compile(r"^(?:yang|yg)?\s*(?P<t>.+?)\s+(?:udah|sudah|dah|udh|sdh|telah)\s+"
               r"(?:selesai|beres|kelar|done|dikerjain|dikerjakan|dibayar|dikirim)(?:\s+(?:ya|kok|nih|dong))?$", re.I),
    re.compile(r"^(?:selesai|beres|kelar|done|centang|ceklis|checklist|tandai\s+selesai)\s*[:,\-]?\s+"
               r"(?:yang|yg)?\s*(?P<t>.+)$", re.I),
]
_DONE_SHORT_RE = re.compile(r"^(?:yang|yg)?\s*(?P<t>.+?)\s+(?:selesai|beres|kelar|done)$", re.I)
_RESCHED_RES = [
    re.compile(r"^(?:tolong\s+)?(?:pindahin|pindahkan|pindah|undur|undurin|mundurin|majuin|majukan|geser|"
               r"reschedule|jadwalin\s+ulang|ubah\s+jadwal|ganti\s+jadwal)\s+(?:yang|yg)?\s*(?P<t>.+?)\s+"
               r"(?:ke|jadi|jd)\s+(?P<w>.+)$", re.I),
    re.compile(r"^(?:yang|yg)?\s*(?P<t>.+?)\s+(?:diundur|dimundurin|dimajuin|dimajukan|dipindah|dipindahin|"
               r"dipindahkan|digeser|diganti|jadinya)\s+(?:ke|jadi|jd)?\s*(?P<w>.+)$", re.I),
]
_DELETE_RES = [
    re.compile(r"^(?:hapus|batalin|batalkan|cancel|buang|apus)\s+(?:tugas|jadwal|agenda|to-?do|acara|kegiatan)\s+"
               r"(?:yang|yg)?\s*(?P<t>.+)$", re.I),
    re.compile(r"^(?:yang|yg)?\s*(?P<t>.+?)\s+(?:gak|ga|nggak|ngga|enggak|gk|tidak)\s+jadi$", re.I),
    re.compile(r"^(?:yang|yg)?\s*(?P<t>.+?)\s+(?:batal|dibatalin|dibatalkan|dicancel|dihapus)$", re.I),
]
_ALL_SERIES_RE = re.compile(r"(?<!\w)(?:semua(?:nya)?|seterusnya|selamanya|tiap|setiap)(?!\w)", re.I)


@dataclass
class UpdateMatch:
    action: str
    target: str
    when_text: str | None = None
    all_series: bool = False


def match_task_update(text: str, today: date) -> UpdateMatch | None:
    """Pola ubah tugas (tanpa LLM). Dipanggil hanya untuk pesan tanpa nominal."""
    t = text.strip().rstrip("!.")
    if "?" in t:
        return None
    all_series = bool(_ALL_SERIES_RE.search(t))
    for rx in _DONE_RES:
        m = rx.match(t)
        if m:
            return UpdateMatch("done", m.group("t"))
    m = _DONE_SHORT_RE.match(t)
    if m and len(t.split()) <= 5:
        return UpdateMatch("done", m.group("t"))
    for rx in _RESCHED_RES:
        m = rx.match(t)
        if m:
            w = parse_when(m.group("w"), today, prefer_past=False)
            if w.date or w.time:
                return UpdateMatch("reschedule", m.group("t"), m.group("w"))
    for rx in _DELETE_RES:
        m = rx.match(t)
        if m:
            return UpdateMatch("delete", m.group("t"), all_series=all_series)
    return None


_NOTE_VERB = r"(?:tambah(?:kan|in)?|taruh(?:kan)?|simpan(?:kan)?|masuk(?:kan|in)|catat(?:kan)?|catet(?:in)?)"
_NOTE_KIND = r"(?:link|tautan|url|catatan|note|keterangan)"
_NOTE_A = re.compile(  # "untuk tugas registrasi tambahkan link berikut: https://..."
    rf"^\s*(?:tolong\s+)?(?:untuk|buat|pada|di|ke)\s+(?:tugas|jadwal|agenda|to-?do|kegiatan|acara)\s+"
    rf"(?P<t>.+?)[\s,]+(?:tolong\s+)?{_NOTE_VERB}\s+(?:sebuah\s+)?{_NOTE_KIND}(?!\w)\s*"
    rf"(?:berikut|ini|nya)?\s*[:\-–]?\s*(?P<n>\S.*)$",
    re.IGNORECASE | re.DOTALL,
)
_NOTE_B = re.compile(  # "tambahkan catatan bawa laptop ke tugas meeting"
    rf"^\s*(?:tolong\s+)?{_NOTE_VERB}\s+(?:sebuah\s+)?{_NOTE_KIND}(?!\w)\s*(?:berikut|ini)?\s*[:\-–]?\s*"
    rf"(?P<n>\S.*?)\s+(?:ke|di|pada|untuk|buat)\s+(?:tugas|jadwal|agenda|to-?do|kegiatan|acara)\s+(?P<t>\S.*)$",
    re.IGNORECASE | re.DOTALL,
)
MAX_NOTES = 1000


@dataclass
class NoteMatch:
    target: str
    notes: str


def match_task_note(text: str) -> NoteMatch | None:
    """"Tambahkan link/catatan ke tugas X": isi catatan diambil KODE dari pesan (bukan LLM), supaya
    tidak membuat tugas baru yang kembar. Hanya bila tugas disebut jelas ("untuk tugas ...", "ke tugas ...")."""
    for rx in (_NOTE_A, _NOTE_B):
        m = rx.match(text.strip())
        if m:
            target, notes = m.group("t").strip(" ,.:-"), m.group("n").strip(" \t\r\n:-–")
            if target and notes:
                return NoteMatch(target, notes[:MAX_NOTES])
    return None


_RELINK_URL = r"(?:link\s+)?(?:berikut\s*:?\s*|baru\s*:?\s*)?(?P<url>https?://\S+)"
_RELINK_RES = [
    # "ganti link ujian sertifikasi dengan link berikut https://..."
    re.compile(rf"^\s*(?:tolong\s+)?(?:ganti|ubah|update|perbarui)\s+link\s+(?:untuk\s+|ke\s+)?(?:tugas\s+)?(?P<t>.+?)"
               rf"\s+(?:dengan|jadi|menjadi|ke)\s+{_RELINK_URL}\s*$", re.IGNORECASE | re.DOTALL),
    # "untuk tugas ujian sertifikasi ganti link dengan https://..."
    re.compile(rf"^\s*(?:untuk\s+)?(?:tugas\s+)?(?P<t>.+?)\s+(?:ganti|ubah|update|perbarui)\s+link\s+"
               rf"(?:dengan|jadi|menjadi|ke)\s+{_RELINK_URL}\s*$", re.IGNORECASE | re.DOTALL),
]


def match_task_relink(text: str) -> NoteMatch | None:
    """"Ganti link <tugas> dengan link berikut <url>": link lama di catatan tugas diganti (bukan ditambah)."""
    for rx in _RELINK_RES:
        m = rx.match(text.strip())
        if m:
            target = m.group("t").strip(" ,.:-")
            if target:
                return NoteMatch(target, m.group("url").rstrip(".,;)"))
    return None


_TASK_WORDS = r"(?:tugas|jadwal|agenda|to-?do|kegiatan|acara)"
_ATTACH_CAPTION_RES = [
    # "untuk tugas ujian", "lampirkan ke tugas ujian", "simpan file ini di tugas ujian"
    re.compile(
        r"^\s*(?:tolong\s+)?(?:(?:lampir(?:kan|in)?|attach|tempel(?:kan|in)?|simpan(?:kan)?|tambah(?:kan|in)?|"
        r"masuk(?:kan|in)?)\s+(?:ini\s+|file\s+|berkas\s+|foto\s+|gambar\s+|dokumen\s+)*)?"
        rf"(?:ke|untuk|buat|di|pada)\s+{_TASK_WORDS}\s+(?P<t>\S.*)$", re.IGNORECASE | re.DOTALL),
    re.compile(rf"^\s*(?:lampiran|lampirkan|attach)\s+(?:ke\s+|untuk\s+)?(?:{_TASK_WORDS}\s+)?(?P<t>\S.*)$",
               re.IGNORECASE | re.DOTALL),
    re.compile(rf"^\s*{_TASK_WORDS}\s*[:\-–]\s*(?P<t>\S.*)$", re.IGNORECASE | re.DOTALL),
]
_ATTACH_QUERY_RE = re.compile(
    rf"^\s*(?:tolong\s+)?(?:(?:lihat|kirim(?:in|kan)?|tampilkan|mana)\s+)?lampiran\s+(?:dari\s+|untuk\s+|ke\s+)?"
    rf"(?:{_TASK_WORDS}\s+)?(?P<t>\S.*?)\s*\??$",
    re.IGNORECASE | re.DOTALL,
)


def match_attach_caption(caption: str | None) -> str | None:
    """Keterangan foto/berkas yang menyebut tugas ("untuk tugas X", "lampirkan ke tugas X") -> judul/kata
    kunci tugas. Selain itu None (foto = struk, PDF = CV, berkas lain = ditanya)."""
    for rx in _ATTACH_CAPTION_RES:
        m = rx.match((caption or "").strip())
        if m and m.group("t").strip(" ,.:-"):
            return m.group("t").strip(" ,.:-")
    return None


def match_attachment_query(text: str) -> str | None:
    """"lampiran ujian" / "kirim lampiran tugas ujian" -> kata kunci tugas."""
    m = _ATTACH_QUERY_RE.match(text.strip())
    return m.group("t").strip(" ,.:-") if m and m.group("t").strip(" ,.:-") else None


def reschedule_target(text_rest: str, today: date) -> bool:
    """Untuk "yang meeting harusnya jam 3": sisa kalimat berisi jam atau tanggal ke depan."""
    w = parse_when(text_rest, today, prefer_past=False)
    return w.time is not None or (w.date is not None and w.date > today)


_PAST_MARK_RE = re.compile(
    r"(?<!\w)(?:tadi|td|barusan|kemar[ie]n|kmrn|semalam|semalem|hari\s+(?:(?:yang|yg)\s+)?lalu|udah|sudah|abis|habis)"
    r"(?!\w)", re.I)


def strong_task_signal(text: str, today: date) -> bool:
    """Pesan BERNOMINAL yang tetap to-do: "ingetin bayar kos 1,55jt tgl 20", "besok jam 10 bayar wifi 300rb".
    "tgl 5" (yang untuk keuangan berarti tanggal lalu) tidak dihitung sebagai sinyal to-do."""
    from app.finance.parsing import find_dates as finance_dates, parse_date as finance_date  # prefer_past=True

    if _ADD_KW_RE.match(text) or find_recurrence(text):
        return True
    if _PAST_MARK_RE.search(text):
        return False
    if any(d.named_month and d.value < today for d in finance_dates(text, today)):
        return False  # "22 des jam 12 makan 19k": catatan tanggal mundur, bukan pengingat tahun depan
    w = parse_when(text, today, prefer_past=False)
    if w.time is not None:
        return True
    if w.date is not None and w.date > today:
        past = finance_date(text, today)
        return past is None or past > today
    return False
