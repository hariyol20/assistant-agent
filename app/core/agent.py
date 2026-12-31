"""Agent: pesan -> tool -> balasan. Modul keuangan (Sprint 1), to-do & jadwal (Sprint 2), lowongan (Sprint 5).

Urutan: (1) jawaban atas pertanyaan tertunda (ya/batal/nominal), (2) "undo",
(3) perintah lowongan/profil (pola KODE, app/jobs/commands.py), (4) LLM memilih tool,
(5) cadangan pengenal pola KODE bila LLM tidak ada/gagal.
Output LLM tidak dipercaya mentah: nominal harus cocok dengan nominal yang
benar-benar ada di pesan, tanggal/jam harus berasal dari ungkapan di pesan, dan
kategori harus ada di database. Tanggal/jam to-do dihitung app/when.py (prefer_past=False).
"""

import re
from collections.abc import Callable
from datetime import date, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.codes import CODE_BEFORE, CODE_CATEGORIES, CODE_HELP, LOAN, MOVE, PIN, TODO, asks_codes, code_category, has_code, split_coded, strip_codes, unknown_code
from app.config import Settings
from app.errors import log_error
from app.finance.fmt import WIB, rp, tgl, today_wib
from app.finance.parsing import (
    DEFAULT_CATEGORY,
    MEAL_CATEGORY,
    ParsedItem,
    clean_description,
    find_amounts,
    find_dates,
    _is_one_item,
    guess_category,
    is_main_meal,
    is_undo,
    looks_like_base_income,
    looks_like_income,
    match_category_fix,
    normalize,
    parse_amount,
    parse_date,
    parse_items,
    strip_dates,
    strip_fix_verb,
    yes_no,
)
from app.finance.debt import debt
from app.finance.seed import DEFAULT_CATEGORIES
from app.finance.service import (
    PERIODS,
    Changes,
    debt_report,
    get_pending,
    mark_as_loan,
    money_report,
    move_from_saving,
    saving_report,
    set_daily_allowance,
    set_saving_opening,
    set_saving_target,
    Ctx,
    Draft,
    budget_status,
    edit_transaction,
    find_transaction,
    propose_transactions,
    resolve_category,
    resolve_pending,
    set_budget,
    spending_summary,
    undo_last,
)
from app.jobs import commands as job_commands
from app.web import commands as web_commands
from app.models import Task
from app.llm.base import LLMError, LLMProvider, ToolCall, ToolSpec
from app.tasks.parsing import (
    TASK_ACTIONS,
    TASK_RANGES,
    TaskDraft,
    bare_task_query,
    clean_title,
    default_date_for_time,
    looks_like_task,
    match_task_update,
    parse_tasks,
    place_recurrence,
    priority_from_text,
    query_range,
    reschedule_target,
    strong_task_signal,
    task_query,
)
from app.tasks.service import (
    add_tasks,
    attachment_route,
    find_task_candidates,
    list_tasks,
    note_route,
    pinned_lines,
    update_task,
)
from app.when import When, all_when, find_recurrence, parse_when

MAX_CALLS = 3
MAX_TEXT_REPLY = 1500

HELP = (
    "Aku bisa bantu to-do dan keuangan:\n"
    '• to-do: "besok jam 10 meeting sama klien, jam 3 sore bayar listrik"\n'
    '• jadwal: "hari ini ngapain aja?", "minggu ini ada apa?", "tugas yang belum selesai?"\n'
    '• ubah tugas: "meeting udah selesai", "pindahin meeting ke Jumat jam 2", "hapus tugas meeting"\n'
    '• catat uang: "makan siang 25rb, kopi 18k, parkir 2000"\n'
    '• lupa catat kemarin? sebut tanggalnya: "kemarin makan 19rb", "tgl 22 kopi 8rb", "22 des parkir 2rb"\n'
    '• koreksi: "yang kopi tadi salah, harusnya 15rb" atau "undo"\n'
    '• kode unik (opsional): akhiri dengan @TODO, @KOSAN, @MKNMM, @TBG, atau @LAIN; ketik "kode unik"\n'
    '• cek: "sisa jatah harian berapa?", "bulan ini paling banyak habis buat apa?"\n'
    '• anggaran/siklus: "anggaran lain-lain jadi 700rb", "gaji masuk 5.729.000"\n'
    '• tabungan bulan ini lebih sedikit: "target tabungan 1,5jt" (siklus ini saja)\n'
    '• sematkan tugas penting (diingatkan tiap pagi & malam): "sematkan tagih deposit kos", "tagih deposit kos @PIN", '
    '"lepas pin ...", "pin" (daftar)\n'
    '• jatah makan harian (Rp50.000): "jatah harian 60rb"\n'
    '• pindah dari tabungan ke pos (jadi utang): "300rb @PINDAH @LAIN"\n'
    '• saldo: "saldo tabungan", "saldo tabungan awal 5jt" (tabungan sebelum pakai bot)\n'
    '• tagihan kos: "bayar kos 1.550.000" (otomatis lunas), "kos udah dibayar belum?"\n'
    '• dashboard web: "dashboard" (tautan masuk), "keluar semua dashboard"\n'
    '• ekspor: "ekspor csv","ekspor csv siklus lalu", "ekspor csv semua", "ekspor csv termasuk dihapus", '
    '"ekspor csv tugas", "ekspor csv lowongan" (file titik koma)\n'
    '• lowongan: digest Senin-Sabtu 08.00; balas "simpan 2", "lamar 1", "abaikan 3", '
    '"simpan 2 tenggat 15 Des", "wawancara 1 Jumat jam 10"; "lowongan", '
    '"lowongan lain", "lamaran", "cek lowongan"; draf "cover letter 2", "saran cv 2" (cuma draf, nggak dikirim)\n'
    '• profil kerja: "profil kerja", kirim CV (PDF), "tambah skill Tableau", "gaji minimal 6jt", "hindari sales"'
)
NOTHING_PENDING = "Nggak ada yang lagi nunggu jawaban kok. Mau catat apa?"

CATEGORY_NAMES = [c[0] for c in DEFAULT_CATEGORIES]
# Parameter OPSIONAL tidak memakai "enum": Groq menolak seluruh panggilan (400 tool_use_failed)
# bila model mengisi "" yang tidak ada di enum. Pilihan cukup di deskripsi; kode memvalidasi.
_CATEGORY_HINT = "Salah satu: " + "; ".join(CATEGORY_NAMES) + ". Hilangkan bila tidak perlu."
_OPTIONAL_CATEGORY = {"type": "string", "description": _CATEGORY_HINT}

# --- Prompt & skema tool ----------------------------------------------------------

SYSTEM_PROMPT = """Kamu asisten pribadi pengguna lewat Telegram. Bahasa Indonesia santai, singkat.
Zona waktu Asia/Jakarta. Mata uang Rupiah. Hari ini: {today}.
Kamu menangani dua modul: (1) to-do & jadwal, (2) keuangan anak kos (catat pengeluaran/pemasukan,
koreksi, undo, rekap, status anggaran/jatah harian, ubah anggaran). Lowongan kerja punya perintah
sendiri: bila ditanya soal lowongan/CV, balas teks singkat: ketik "lowongan", "profil kerja", atau "cover letter 2" (pakai nomor lowongan).

Aturan umum:
- Semua baca/tulis data WAJIB lewat tool. Jangan pernah menyebut angka, total, sisa, tanggal,
  jam, atau isi daftar tugas dari ingatanmu sendiri.

To-do & jadwal:
- Rencana/kegiatan/pengingat ("besok jam 10 meeting", "ingetin bayar wifi tgl 20") = add_task.
  Banyak tugas dalam satu pesan: masukkan semuanya ke SATU panggilan add_task.
- date_text dan time_text: salin ungkapan PERSIS dari pesan ("besok", "Senin depan", "tgl 20",
  "jam 3 sore", "sore"); hilangkan bila tidak ada. Jangan menghitung tanggal sendiri.
- recurrence_text: salin ungkapan pengulangan persis ("tiap Senin", "setiap tanggal 1").
- "hari ini ngapain aja?", "minggu ini ada apa?", "besok ada apa?", "tugas yang belum selesai?" = list_tasks.
- "yang meeting udah selesai" = update_task action done; "pindahin meeting ke Jumat jam 2" =
  action reschedule; "hapus tugas meeting"/"meeting nggak jadi" = action delete.
- Kegiatan TANPA nominal uang bukan transaksi.

Keuangan:
- amount_text: salin nominal PERSIS seperti ditulis pengguna ("25rb", "18k", "5.729.000").
- date_text: salin ungkapan tanggal persis ("kemarin", "tadi", "tgl 5", "22 Desember", "2 hari lalu");
  kosongkan jika tidak ada.
- Pengeluaran hari lalu yang baru dicatat sekarang tetap add_transactions, bukan add_task.
- Satu pesan bisa berisi banyak transaksi: masukkan semuanya ke SATU panggilan add_transactions.
- Kategori pilih dari daftar. Nabung = Tabungan. Bayar kos = Kos & Tempat Tinggal. Jajan/kopi dan lainnya = Lain-lain.
- "kos udah dibayar belum?"/"tagihan kos kapan?" = get_budget_status category Kos & Tempat Tinggal.
- "gaji"/"gajian"/"kiriman" = type income, income_kind base. Pemasukan lain (fee, bonus, hadiah uang) = income_kind extra.
- Pertanyaan "bulan ini"/"siklus ini" = period this_cycle.
- Koreksi ("yang kopi tadi salah, harusnya 15rb") = edit_transaction, target = kata kunci ("kopi").
- Pesan bukan soal to-do atau keuangan: balas teks singkat tanpa tool.
- Jika nominal/kategori benar-benar ambigu: balas SATU pertanyaan singkat tanpa tool."""

_ITEM_SCHEMA = {
    "type": "object",
    "properties": {
        "description": {"type": "string", "description": "Nama singkat, mis. 'Makan siang'"},
        "amount_text": {"type": "string", "description": "Nominal persis seperti ditulis pengguna"},
        "category": _OPTIONAL_CATEGORY,
        "date_text": {"type": "string", "description": "Ungkapan tanggal persis dari pesan; hilangkan bila tidak ada"},
        "type": {"type": "string", "enum": ["expense", "income"]},
        "income_kind": {"type": "string", "description": "Untuk income: base (gaji) atau extra"},
    },
    "required": ["description", "amount_text", "type"],
}

_TASK_ITEM_SCHEMA = {
    "type": "object",
    "properties": {
        "title": {"type": "string", "description": "Judul singkat tanpa tanggal/jam, mis. 'Meeting sama klien'"},
        "date_text": {"type": "string", "description": "Ungkapan tanggal persis dari pesan; hilangkan bila tidak ada"},
        "time_text": {"type": "string", "description": "Ungkapan jam persis dari pesan; hilangkan bila tidak ada"},
        "priority": {"type": "string", "description": "tinggi, sedang, atau rendah; hilangkan bila tidak disebut"},
        "notes": {"type": "string", "description": "Catatan tambahan bila ada"},
        "recurrence_text": {"type": "string", "description": "Ungkapan pengulangan persis ('tiap Senin'); hilangkan bila tidak ada"},
    },
    "required": ["title"],
}

TOOLS = [
    ToolSpec(
        "add_task",
        "Tambah satu atau beberapa to-do/jadwal/pengingat dari pesan pengguna.",
        {"type": "object", "properties": {"items": {"type": "array", "items": _TASK_ITEM_SCHEMA}},
         "required": ["items"]},
    ),
    ToolSpec(
        "list_tasks",
        "Tampilkan to-do/jadwal: hari ini, besok, minggu ini, minggu depan, tanggal tertentu, atau yang belum selesai.",
        {"type": "object", "properties": {
            "range": {"type": "string", "enum": TASK_RANGES},
            "date_text": {"type": "string", "description": "Untuk range date: ungkapan tanggal persis dari pesan"},
            "status": {"type": "string", "description": "open (hanya yang belum selesai) atau all; hilangkan bila tidak perlu"},
        }, "required": ["range"]},
    ),
    ToolSpec(
        "update_task",
        "Ubah to-do: tandai selesai (done), ubah jadwal (reschedule), hapus (delete), atau buka lagi (reopen).",
        {"type": "object", "properties": {
            "target": {"type": "string", "description": "Kata kunci judul tugas, mis. 'meeting'"},
            "action": {"type": "string", "enum": TASK_ACTIONS},
            "date_text": {"type": "string", "description": "Untuk reschedule: ungkapan tanggal baru persis dari pesan"},
            "time_text": {"type": "string", "description": "Untuk reschedule: ungkapan jam baru persis dari pesan"},
            "all_in_series": {"type": "boolean", "description": "true bila tugas berulang dihapus seterusnya"},
        }, "required": ["target", "action"]},
    ),
    ToolSpec(
        "add_transactions",
        "Catat satu atau beberapa pengeluaran/pemasukan dari pesan pengguna.",
        {"type": "object", "properties": {"items": {"type": "array", "items": _ITEM_SCHEMA}},
         "required": ["items"]},
    ),
    ToolSpec(
        "edit_transaction",
        "Ubah atau hapus transaksi yang sudah dicatat (koreksi).",
        {"type": "object", "properties": {
            "target": {"type": "string", "description": "Kata kunci transaksi ('kopi') atau 'terakhir'"},
            "new_amount_text": {"type": "string", "description": "Nominal baru persis seperti ditulis pengguna"},
            "new_category": _OPTIONAL_CATEGORY,
            "new_description": {"type": "string"},
            "new_date_text": {"type": "string"},
            "delete": {"type": "boolean"},
        }, "required": ["target"]},
    ),
    ToolSpec("undo_last", "Batalkan tindakan terakhir.", {"type": "object", "properties": {}}),
    ToolSpec(
        "get_spending_summary",
        "Rekap pengeluaran per kategori atau 5 pengeluaran terbesar.",
        {"type": "object", "properties": {
            "period": {"type": "string", "enum": PERIODS},
            "group_by": {"type": "string", "description": "category (bawaan) atau top_items"},
        }, "required": ["period"]},
    ),
    ToolSpec(
        "get_budget_status",
        "Status anggaran siklus berjalan: sisa, jatah harian, per kategori, status tagihan kos.",
        {"type": "object", "properties": {"category": _OPTIONAL_CATEGORY}},
    ),
    ToolSpec(
        "set_budget",
        "Ubah anggaran per siklus untuk satu kategori.",
        {"type": "object", "properties": {
            "category": {"type": "string", "enum": CATEGORY_NAMES},
            "amount_text": {"type": "string", "description": "Nominal persis seperti ditulis pengguna"},
        }, "required": ["category", "amount_text"]},
    ),
]


def build_system_prompt(today: date) -> str:
    return SYSTEM_PROMPT.format(today=f"{tgl(today)} {today.year}")


# --- Pengenal pola (cadangan tanpa LLM) -------------------------------------------

_SET_BUDGET_RE = re.compile(
    r"^(?:set\s+|ubah\s+|ganti\s+)?(?:anggaran|budget)\s+(?P<cat>.+?)\s+"
    r"(?:jadi|=|ke|diubah jadi|ganti jadi|dibikin|jd)\s+(?P<amt>.+)$", re.I)
_DELETE_RE = re.compile(r"^(?:hapus|delete|buang)\s+(?:yang|yg)?\s*(?P<target>.+)$", re.I)
_EDIT_CAT_RE = re.compile(
    r"^(?:yang|yg)\s+(?P<target>.+?)\s+(?:kategorinya|kategori|masukin ke|masuk ke|pindah ke)\s+(?P<cat>.+)$", re.I)
_EDIT_RE = re.compile(
    r"^(?:yang|yg)?\s*(?P<target>.+?)[\s,]+(?:harusnya|seharusnya|hrsnya|hrusnya|mestinya|sebenernya)\s+(?P<rest>.+)$",
    re.I)
_STATUS_RE = re.compile(
    r"jatah|sisa\s+(?:uang|anggaran|budget|duit|saldo)|status\s+(?:anggaran|budget|keuangan)|"
    r"(?:anggaran|budget)(?:ku)?\s+(?:gimana|berapa|aman)|masih aman", re.I)
_BILL_Q_RE = re.compile(r"(?<!\w)(?:kos|kost|kosan|tagihan)(?!\w)", re.I)
_BILL_ASK_RE = re.compile(r"\?|(?<!\w)(?:udah|udh|sudah|dah|belum|blm|lunas|kapan|status|cek)(?!\w)", re.I)
_REMIND_RE = re.compile(r"(?<!\w)(?:ingetin|ingatin|ingatkan|remind(?:er)?)(?!\w)", re.I)
_SUMMARY_RE = re.compile(
    r"habis\s+(?:buat|untuk|di)\s+apa|abis\s+(?:buat|untuk|di)\s+apa|paling\s+banyak|pengeluaran|rekap|"
    r"ringkasan|total\s+belanja|(?:keluar|habis|abis)\s+berapa|terbesar|paling\s+mahal", re.I)


def _period_from_text(t: str) -> str:
    if re.search(r"kemar[ie]n", t):
        return "yesterday"
    if re.search(r"hari ini", t):
        return "today"
    if re.search(r"minggu ini|pekan ini", t):
        return "this_week"
    if re.search(r"7 hari|seminggu terakhir", t):
        return "last_7_days"
    if re.search(r"siklus (?:lalu|kemarin|sebelumnya)|bulan (?:lalu|kemarin)", t):
        return "last_cycle"
    return "this_cycle"


def rule_route(text: str, today: date) -> list[ToolCall] | None:
    t = normalize(text)
    amounts = find_amounts(text)
    m = _SET_BUDGET_RE.match(t)
    if m and parse_amount(m.group("amt")):
        return [ToolCall("set_budget", {"category": m.group("cat"), "amount_text": m.group("amt")})]
    if not amounts:
        bare = bare_task_query(text, today)  # "tugas hari ini", "tugas yang belum selesai": daftar, bukan "selesai"
        if bare:
            return [ToolCall("list_tasks", {"range": bare[0], **({"date_text": bare[1].isoformat()} if bare[1] else {})})]
        um = match_task_update(text, today)
        if um:
            args: dict[str, Any] = {"target": um.target, "action": um.action}
            if um.when_text:
                args["date_text"] = um.when_text
            if um.all_series:
                args["all_in_series"] = True
            return [ToolCall("update_task", args)]
    m = _DELETE_RE.match(t)
    if m:
        return [ToolCall("edit_transaction", {"target": m.group("target"), "delete": True})]
    m = _EDIT_CAT_RE.match(t)
    if m and resolve_category_name(m.group("cat")):
        return [ToolCall("edit_transaction", {"target": m.group("target"), "new_category": m.group("cat")})]
    m = _EDIT_RE.match(t)
    if m:
        rest = m.group("rest")
        rest_amounts = find_amounts(rest)
        past = parse_date(rest, today)
        if not rest_amounts and reschedule_target(rest, today) and (past is None or past > today):
            # "yang meeting harusnya jam 3" -> ubah jadwal tugas, bukan transaksi
            return [ToolCall("update_task", {"target": m.group("target"), "action": "reschedule", "date_text": rest})]
        args = {"target": m.group("target")}
        if rest_amounts:
            args["new_amount_text"] = rest_amounts[0].text
        elif resolve_category_name(rest):
            args["new_category"] = rest
        elif parse_date(rest, today):
            args["new_date_text"] = rest
        return [ToolCall("edit_transaction", args)]
    if not amounts:
        if _STATUS_RE.search(t):
            return [ToolCall("get_budget_status", {})]
        if _BILL_Q_RE.search(t) and _BILL_ASK_RE.search(text) and not _REMIND_RE.search(t):
            # "kos udah dibayar belum?", "tagihan kos kapan?"
            return [ToolCall("get_budget_status", {"category": "Kos & Tempat Tinggal"})]
        if _SUMMARY_RE.search(t):
            group = "top_items" if re.search(r"terbesar|paling mahal", t) else "category"
            return [ToolCall("get_spending_summary", {"period": _period_from_text(t), "group_by": group})]
        q = task_query(text, today)
        if q:
            qargs: dict[str, Any] = {"range": q[0]}
            if q[1] is not None:
                qargs["date_text"] = q[1].isoformat()
            return [ToolCall("list_tasks", qargs)]
        if looks_like_task(text, today):
            return [ToolCall("add_task", {"items": []})]  # item dipecah kode (parse_tasks)
        cat = guess_category(t)
        if cat and "?" not in text and len(t.split()) <= 6:
            # "makan siang" tanpa nominal -> tanya nominalnya (satu pertanyaan klarifikasi).
            desc = clean_description(t)
            return [ToolCall("add_transactions", {"items": [
                {"description": desc, "amount_text": "", "type": "expense", "category": cat}]})]
        return None
    if strong_task_signal(text, today):
        return [ToolCall("add_task", {"items": []})]
    items = []
    income = looks_like_income(text)
    for it in parse_items(text, today):
        if income:
            kind = "base" if looks_like_base_income(text) else "extra"
            items.append({"description": it.description, "amount_text": it.amount_text, "type": "income",
                          "income_kind": kind, "date_text": it.tx_date.isoformat()})
        else:
            items.append({"description": it.description, "amount_text": it.amount_text, "type": "expense",
                          "category": guess_category(it.description), "date_text": it.tx_date.isoformat()})
    return [ToolCall("add_transactions", {"items": items})] if items else None


def resolve_category_name(name: str) -> str | None:
    """Versi tanpa DB untuk pengenal pola: cocokkan ke nama kategori bawaan."""
    n = normalize(name)
    for c in CATEGORY_NAMES:
        if normalize(c) == n or (n and n in normalize(c)):
            return c
    return guess_category(n)


# --- Validasi argumen tool --------------------------------------------------------


def valid_amount(value: Any, message: str) -> int | None:
    """Nominal dari LLM hanya sah jika nilainya ada di pesan pengguna."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int | float):
        amount = int(value) if float(value).is_integer() else None
    else:
        amount = parse_amount(str(value)) if value not in (None, "") else None
    allowed = {a.value for a in find_amounts(message)}
    return amount if amount is not None and amount in allowed else None


def valid_date(value: Any, message: str, today: date) -> date | None:
    """Tanggal dari LLM hanya sah jika ungkapan tanggal itu ada di pesan."""
    if not value:
        return None
    d = parse_date(str(value), today)
    allowed = {x.value for x in find_dates(message, today)}
    return d if d in allowed else None


def drafts_from_items(s: Session, items: list[Any], message: str, today: date) -> list[Draft] | None:
    """Item dari LLM/pengenal pola -> Draft. None = ada nominal yang tidak sah (pakai cadangan)."""
    msg_dates = find_dates(message, today)
    default_date = msg_dates[0].value if len({d.value for d in msg_dates}) == 1 else today
    drafts: list[Draft] = []
    for raw in items:
        if not isinstance(raw, dict):
            return None
        amount_text = raw.get("amount_text", raw.get("amount"))
        amount = None
        if amount_text not in (None, ""):
            amount = valid_amount(amount_text, message)
            if amount is None:
                return None
        desc = clean_description(strip_dates(str(raw.get("description") or ""), today)) or "Pengeluaran"
        tx_date = valid_date(raw.get("date_text"), message, today) or default_date
        if raw.get("type") == "income":
            kind = raw.get("income_kind")
            if looks_like_base_income(desc) or looks_like_base_income(message):
                kind = "base"
            drafts.append(Draft("income", amount, desc, None, tx_date, kind if kind in ("base", "extra") else "extra"))
        else:
            cat = resolve_category(s, raw.get("category"))
            guessed = guess_category(desc)
            # Aturan pengguna (jajan dkk = Lain-lain; sarapan/makan = Makan) menang atas pilihan LLM.
            name = guessed if guessed == DEFAULT_CATEGORY or cat is None else cat.name
            if is_main_meal(desc, message if len(items) == 1 else ""):
                name = MEAL_CATEGORY
            name = name or DEFAULT_CATEGORY
            drafts.append(Draft("expense", amount, desc, name, tx_date))
    with_amount = sum(1 for d in drafts if d.amount is not None)
    if drafts and with_amount < len(find_amounts(message)):
        return None  # LLM melewatkan item: pakai pemecah kode
    if len(drafts) > 1 and with_amount == 1 and len(find_amounts(message)) == 1 and (
            _is_one_item(message) or ("(" in message and len(parse_items(message, today)) == 1)):
        # "ayam goreng + nasi 26k", "warteg (tahu, bakwan) 17k": satu nominal untuk beberapa nama = satu catatan
        paid = next(d for d in drafts if d.amount is not None)
        paid.description = " + ".join(d.description for d in drafts)
        return [paid]
    return drafts or None


def _rule_drafts(s: Session, message: str, today: date) -> list[Draft] | None:
    calls = rule_route(message, today)
    if calls and calls[0].name == "add_transactions":
        return drafts_from_items(s, calls[0].args["items"], message, today)
    return None


def _now_wib(ctx: Ctx) -> datetime:
    return ctx.now.astimezone(WIB)


def _when_values(message: str, today: date) -> tuple[set[date], set[Any]]:
    """Tanggal (arah depan dan belakang) dan jam yang benar-benar ada di pesan."""
    d1, t1 = all_when(message, today, prefer_past=False)
    d2, t2 = all_when(message, today, prefer_past=True)
    return d1 | d2, t1 | t2


_BARE_TIME_RE = re.compile(r"\d{1,2}(?:[.:]\d{2})?")


def valid_when(date_text: Any, time_text: Any, message: str, today: date) -> When | None:
    """Tanggal/jam dari LLM -> When. None = ungkapan tidak sah/tidak ada di pesan."""
    if isinstance(time_text, int) or (isinstance(time_text, str) and _BARE_TIME_RE.fullmatch(time_text.strip())):
        time_text = f"jam {str(time_text).strip()}"  # LLM kadang menulis "2" untuk "jam 2"
    raw = " ".join(str(x) for x in (date_text, time_text) if x not in (None, "")).strip()
    if not raw:
        return When()
    w = parse_when(raw, today, prefer_past=False)
    if w.date is None and w.time is None:
        return None
    dates, times = _when_values(message, today)
    if w.date is not None and w.date not in dates:
        return None
    if w.time is not None and w.time not in times:
        return None
    return w


def _keep_verb(title: str, message: str) -> str:
    """LLM kadang membuang kata kerja di depan judul ("daftar KPP Mining" -> "KPP Mining", dikira minta daftar):
    ambil lagi dari pesan bila persis mendahului judulnya."""
    if not title:
        return title
    m = re.search(rf"(?<!\w)(?:daftar(?:in|kan)?|bayar|beli|kirim|isi|cek|batal(?:in|kan)?)\s+{re.escape(title)}(?!\w)",
                  message, re.I)
    return (m.group(0)[:1].upper() + m.group(0)[1:]) if m else title


def task_drafts_from_items(items: list[Any], message: str, now_wib: datetime) -> list[TaskDraft] | None:
    """Item add_task dari LLM -> TaskDraft. None = ada yang tidak sah (pakai parse_tasks)."""
    today = now_wib.date()
    drafts: list[TaskDraft] = []
    carry: date | None = None
    for raw in items:
        if not isinstance(raw, dict):
            return None
        title = _keep_verb(clean_title(str(raw.get("title") or "")), message)
        w = valid_when(raw.get("date_text"), raw.get("time_text"), message, today)
        if not title or w is None:
            return None
        rec_text = str(raw.get("recurrence_text") or "")
        rec = find_recurrence(rec_text) if rec_text else None
        if rec_text and (rec is None or find_recurrence(message) is None):
            return None
        rec = rec or find_recurrence(str(raw.get("date_text") or ""))  # "tiap Senin" di date_text
        d = w.date or carry
        if w.date:
            carry = w.date
        rule = None
        if rec:
            rule, d = place_recurrence(rec.rule, d, w.time, now_wib)
        elif d is None and w.time is not None:
            d = default_date_for_time(w.time, now_wib, w.day_shift)
        notes = str(raw.get("notes") or "").strip()[:500] or None
        drafts.append(TaskDraft(title, d, w.time, priority_from_text(raw.get("priority")) or 2, notes, rule))
    if find_recurrence(message) and not any(d.recurrence for d in drafts):
        return None  # LLM melewatkan pengulangan
    return drafts or None


_DONE_TAIL_RE = re.compile(
    r"^(?:tugas\s+)?(?:yang\s+|yg\s+)?(?P<t>.+?)\s+(?:(?:udah|sudah|dah|telah)\s+)?(?:selesai|beres|kelar|done)"
    r"(?:\s+(?:dikerjakan|dikerjain|ya|kok|nih|dong))?$", re.I)


def _add_task(ctx: Ctx, items: list[Any], message: str) -> str:
    now_wib = _now_wib(ctx)
    done = _DONE_TAIL_RE.match(message.strip().rstrip("!."))
    if done and find_task_candidates(ctx.session, done.group("t"), ctx.today, ("open",)):
        # "tugas X selesai" menyelesaikan tugas yang ADA; bukan tugas baru berjudul "X selesai".
        return update_task(ctx, done.group("t"), "done")
    rule_drafts = parse_tasks(message, now_wib)
    drafts = task_drafts_from_items(items, message, now_wib) if items else None
    if drafts is None or len(drafts) < len(rule_drafts):
        drafts = rule_drafts  # LLM tidak sah/melewatkan item: pakai pemecah kode
    if not drafts:
        return 'Tugasnya apa? Contoh: "besok jam 10 meeting sama klien".'
    named = [d for d in drafts if re.search(r"[^\W\d_]", d.title)]  # minimal ada satu huruf
    if not named:  # mis. "2" (jawaban nomor yang pertanyaannya sudah hangus) bukan tugas
        title = drafts[0].title
        return (f'"{title}" saja belum jelas buat jadi tugas, jadi nggak kucatat. Sebut judulnya ya, '
                'mis. "beli galon besok". (Kalau tadi mau jawab pilihan, ulangi perintahnya dulu.)')
    return add_tasks(ctx, named)


def _list_tasks(ctx: Ctx, a: dict[str, Any], message: str) -> str:
    today = ctx.today
    rng = a.get("range") if a.get("range") in TASK_RANGES else None
    day = None
    if rng == "date":
        w = valid_when(a.get("date_text"), None, message, today)
        day = w.date if w is not None else None
    if rng is None or (rng == "date" and day is None):
        rng, day = query_range(message, today)
    open_only = normalize(str(a.get("status") or "")) in ("open", "belum selesai")
    return list_tasks(ctx, rng, day, open_only)


_TIME_CHANGE_RE = re.compile(
    r"(?:jadi|menjadi|ubah|ganti|tambah\w*|pindah\w*|jadikan)\s+(?:jamnya\s+|waktunya\s+)?(?:jadi\s+)?(?:jam|pukul)\s*\d", re.I)
_DELETE_WORD_RE = re.compile(r"(?<!\w)(?:hapus|buang|delete|nggak\s+jadi|ga\s+jadi|gak\s+jadi)(?!\w)", re.I)


def _update_task(ctx: Ctx, a: dict[str, Any], message: str) -> str:
    today = ctx.today
    action = str(a.get("action") or "")
    target = str(a.get("target") or "")
    um = match_task_update(message, today)
    if action == "delete" and _TIME_CHANGE_RE.search(message) and not _DELETE_WORD_RE.search(message):
        # "batalkan pembayaran grab, tambahkan jamnya jadi jam 09.00": "batalkan" bagian judul, ini ubah jam.
        action, a = "reschedule", {"target": re.sub(r"^tugas\s+", "", str(a.get("target") or ""), flags=re.I)}
        return update_task(ctx, a["target"], "reschedule", parse_when(message, today, prefer_past=False))
    if action == "reschedule" and um and um.when_text:
        when: When | None = parse_when(um.when_text, today)  # pola kode atas pesan asli lebih dipercaya
    else:
        when = valid_when(a.get("date_text"), a.get("time_text"), message, today)
    return update_task(ctx, target, action, when, a.get("all_in_series") is True or _mentions_all(message))


def _mentions_all(message: str) -> bool:
    return bool(re.search(r"(?<!\w)(?:semua(?:nya)?|seterusnya|selamanya)(?!\w)", message, re.I))


def execute(ctx: Ctx, call: ToolCall, message: str) -> str:
    a = call.args if isinstance(call.args, dict) else {}
    today = ctx.today
    if call.name == "add_task":
        if find_amounts(message) and not strong_task_signal(message, today) and _rule_drafts(ctx.session, message, today):
            return execute(ctx, ToolCall("add_transactions", {"items": []}), message)
        return _add_task(ctx, a.get("items") if isinstance(a.get("items"), list) else [], message)
    if call.name == "list_tasks":
        return _list_tasks(ctx, a, message)
    if call.name == "update_task":
        return _update_task(ctx, a, message)
    if call.name == "add_transactions":
        if (not find_amounts(message) and looks_like_task(message, today)) or strong_task_signal(message, today):
            return _add_task(ctx, [], message)  # kegiatan tanpa nominal / pengingat bukan transaksi
        items = a.get("items") if isinstance(a.get("items"), list) else []
        drafts = drafts_from_items(ctx.session, items, message, today) if items else None
        drafts = drafts or _rule_drafts(ctx.session, message, today)
        if not drafts:
            return 'Nominalnya nggak kebaca. Contoh: "makan siang 25rb, parkir 2000".'
        return propose_transactions(ctx, drafts)
    if call.name == "edit_transaction":
        target = str(a.get("target") or "")
        if find_transaction(ctx.session, target, today) is None and target.strip() and \
                find_task_candidates(ctx.session, target, today,
                                     ("open", "done") if a.get("delete") is True else ("open",)):
            # "hapus yang meeting": bukan transaksi, tapi ada tugasnya
            if a.get("delete") is True:
                return update_task(ctx, target, "delete", all_series=_mentions_all(message))
            w = valid_when(a.get("new_date_text"), None, message, today)
            if w is not None and (w.date or w.time):
                return update_task(ctx, target, "reschedule", w)
        amount = None
        if a.get("new_amount_text") not in (None, ""):
            amount = valid_amount(a["new_amount_text"], message)
            if amount is None:
                return 'Nominal barunya nggak kebaca. Contoh: "yang kopi tadi harusnya 15rb".'
        ch = Changes(
            amount=amount,
            category=a.get("new_category") or None,
            description=clean_description(str(a.get("new_description") or "")) or None,
            tx_date=valid_date(a.get("new_date_text"), message, today),
            delete=a.get("delete") is True,
        )
        return edit_transaction(ctx, str(a.get("target") or ""), ch)
    if call.name == "undo_last":
        return undo_last(ctx)
    if call.name == "get_spending_summary":
        group = a.get("group_by") if a.get("group_by") in ("category", "top_items") else "category"
        return spending_summary(ctx, str(a.get("period") or "this_cycle"), group)
    if call.name == "get_budget_status":
        return budget_status(ctx, a.get("category") or None)
    if call.name == "set_budget":
        amount = valid_amount(a.get("amount_text"), message)
        if amount is None:
            return 'Nominal anggarannya nggak kebaca. Contoh: "anggaran transport jadi 150rb".'
        return set_budget(ctx, str(a.get("category") or ""), amount)
    return HELP


# --- Titik masuk ------------------------------------------------------------------


def respond(
    session_factory: sessionmaker[Session],
    settings: Settings,
    msg_id: str,
    text: str,
    llm: LLMProvider | None,
    now: datetime,
) -> tuple[str, str]:
    """Mengembalikan (intent, balasan)."""
    text = text.strip()
    today = today_wib(now)
    with session_factory() as s:
        ctx = Ctx(s, now, msg_id)
        outcome = resolve_pending(ctx, text)
        if outcome.handled:
            s.commit()
            return outcome.intent, outcome.reply
        if is_undo(text):
            reply = undo_last(ctx)
            s.commit()
            return "undo_last", reply
        routed = (
            web_commands.route(ctx, text, settings)
            or note_route(ctx, text)
            or attachment_route(ctx, text)
            or saving_route(ctx, strip_codes(text))
            or move_route(ctx, text)
            or pin_route(ctx, text)
            or daily_route(ctx, strip_codes(text))
            or money_route(ctx, strip_codes(text))
            or backdate_route(ctx, text)
            or target_route(ctx, text)
            or debt_route(ctx, strip_codes(text))
            or code_route(ctx, text)
            or category_fix_route(ctx, strip_codes(text))
            or job_commands.route(
                ctx, strip_codes(text), llm, job_sources(settings), job_commands.llm_error_logger(session_factory, settings))
        )
        s.commit()  # simpan pembatalan pertanyaan tertunda (jika ada) + perintah lowongan
    if routed is not None:
        intent, reply = routed
        return intent, ("(Pertanyaan sebelumnya kuanggap batal.)\n" if outcome.dropped else "") + reply
    if not outcome.dropped and yes_no(text) is not None:
        return "chat", NOTHING_PENDING
    note = "(Pertanyaan sebelumnya kuanggap batal.)\n" if outcome.dropped else ""
    text = strip_codes(text) or text  # pemasukan berkode: LLM tidak perlu melihat kodenya

    calls: list[ToolCall] = []
    llm_text: str | None = None
    if llm is not None:
        try:
            result = llm.complete(build_system_prompt(today), text, TOOLS)
            calls, llm_text = result.tool_calls[:MAX_CALLS], result.text
        except LLMError as exc:
            log_error(session_factory, settings, "llm", exc, {"provider": llm.name})
    if not calls:
        # Tanpa tool: jangan percaya teks LLM bila pola kode menemukan tindakan
        # (mencegah balasan "sudah dicatat" padahal tidak ada yang tersimpan).
        calls = rule_route(text, today) or []
    if not calls:
        return "chat", note + ((llm_text or "")[:MAX_TEXT_REPLY] or HELP)

    with session_factory() as s:
        ctx = Ctx(s, now, msg_id)
        replies = [execute(ctx, call, text) for call in calls]
        s.commit()
    intent = "+".join(dict.fromkeys(c.name for c in calls))
    return intent, note + "\n\n".join(r for r in replies if r)


def category_fix_route(ctx: Ctx, text: str) -> tuple[str, str] | None:
    """"Yang bubur ayam itu dimasukkan ke makan": ubah pos catatan yang ADA (tanpa LLM, jadi tidak pernah
    menjadi pengeluaran baru yang dobel)."""
    found = match_category_fix(text)
    if found is None:
        return None
    target, word = found
    if target.rstrip(".)").isdigit():
        return "edit_transaction", ('Nomor itu dari ringkasan per pos, bukan dari catatan. Sebut nama catatannya, '
                                    'mis. "yang bubur ayam masuk ke makan".')
    return "edit_transaction", edit_transaction(ctx, target, Changes(category=resolve_category_name(word)))


# Pemasukan berkode harus jelas dari awal kalimat: "bayar kos bulanan @KOSAN" tetap pengeluaran.
_CODED_INCOME_RE = re.compile(
    r"^(?:\+|(?:aku\s+|saya\s+)?(?:dapet|dapat|terima|diterima|dikasih|fee|honor|bonus|thr|pemasukan|transferan|"
    r"uang\s+(?:masuk|tambahan)|tambah(?:kan|in)?\s+(?:ke\s+)?(?:uang|jatah|anggaran))(?!\w))", re.I)
_SALARY_RE = re.compile(r"(?<!\w)(gaji|gajian)(?!\w)", re.I)

_PIN_RE = re.compile(r"^(?:tolong\s+)?(?:pin|sematkan|semat|sematin)\s+(?:tugas\s+)?(?P<t>.+?)[\s.!]*$", re.I)
_UNPIN_RE = re.compile(
    r"^(?:(?:lepas|copot|hapus|batalkan|cabut)\s+(?:pin|sematan)|unpin)\s+(?:tugas\s+)?(?P<t>.+?)[\s.!]*$", re.I)
_PIN_LIST_RE = re.compile(
    r"^(?:daftar\s+|lihat\s+|cek\s+)?(?:pin|sematan|yang\s+disematkan|tugas\s+(?:yang\s+)?disematkan|tugas\s+penting)"
    r"[\s?.!]*$", re.I)


def pin_route(ctx: Ctx, text: str) -> tuple[str, str] | None:
    """"sematkan tagih deposit kos" / "lepas pin ..." / "pin" (daftar), tanpa LLM."""
    plain = strip_codes(text)
    if _PIN_LIST_RE.match(plain):
        lines = pinned_lines(ctx.session, ctx.today)
        return "list_tasks", "\n".join(lines) if lines else (
            'Belum ada tugas yang disematkan. Mis. "sematkan tagih deposit kos" atau "tagih deposit kos @PIN".')
    m = _UNPIN_RE.match(plain)
    if m:
        return "update_task", update_task(ctx, m.group("t"), "unpin")
    m = _PIN_RE.match(plain)
    if m and not has_code(text, PIN):
        return "update_task", update_task(ctx, m.group("t"), "pin")
    return None


def pin_new_tasks(ctx: Ctx) -> str:
    """Tugas yang baru dibuat pesan ini (ber-@PIN) langsung disematkan."""
    s = ctx.session
    new = list(s.scalars(select(Task).where(Task.source_msg_id == ctx.msg_id, Task.status == "open")))
    for t in new:
        t.pinned_at = ctx.now
    s.flush()
    return ("📌 Disematkan: " + ", ".join(t.title for t in new)
            + ". Muncul di ringkasan pagi dan tinjauan malam sampai selesai.") if new else ""


_REPAY_RE = re.compile(
    r"^(?P<verb>bayar|lunasi|cicil|balikin|kembalikan)\s+(?:utang|hutang)(?:\s+(?:ke\s+)?tabungan)?"
    r"(?:\s+(?P<rest>.+?))?[\s.!]*$", re.I)
_DEBT_ASK_RE = re.compile(
    r"^(?:cek\s+|lihat\s+)?(?:utang|hutang)(?:\s+(?:ku|aku|saya))?(?:\s+(?:ke\s+)?tabungan)?(?:\s+berapa)?[\s?.!]*$",
    re.I)


_TARGET_RE = re.compile(
    r"^(?:ubah\s+|ganti\s+|set\s+)?target\s+(?:tabungan|nabung)(?:\s+(?:bulan|siklus)\s+ini)?"
    r"(?:\s+(?:jadi|ke))?\s+(?P<amt>.+?)(?:\s+(?:aja|saja))?(?:\s+(?:bulan|siklus)\s+ini)?[\s.!]*$", re.I)


_MOVE_RE = re.compile(
    r"^(?:tolong\s+)?(?:pindah(?:kan|in)?|ambil(?:kan)?|tarik)\s+(?P<amt>.+?)\s+dari\s+tabungan"
    r"(?:\s+(?:ke|buat|untuk)\s+(?:uang\s+|pos\s+|kategori\s+)?(?P<pos>.+?))?[\s.!]*$", re.I)
_MOVE_CODE_RE = re.compile(CODE_BEFORE + r"@[ \t]?" + MOVE + r"(?![\w@])", re.I)


def move_route(ctx: Ctx, text: str) -> tuple[str, str] | None:
    """Tabungan dipindah ke satu pos: "300rb @PINDAH @LAIN" atau "ambil 300rb dari tabungan buat makan"."""
    plain = strip_codes(text)
    pos = code_category(text)
    if _MOVE_CODE_RE.search(text):
        amounts = find_amounts(plain)
        if len(amounts) != 1:
            return "move_from_saving", 'Berapa yang dipindah? Mis. "300rb @PINDAH @LAIN".'
        word = re.search(r"(?<!\w)(?:ke|buat|untuk)\s+(\S+(?:\s+(?:minum|lain))?)", plain, re.I)
        pos = pos or (resolve_category_name(word.group(1)) if word else None) or DEFAULT_CATEGORY
        return "move_from_saving", move_from_saving(ctx, amounts[0].value, pos)
    m = _MOVE_RE.match(plain)
    if m is None:
        return None
    amounts = find_amounts(m.group("amt"))
    if len(amounts) != 1 or m.group("amt").strip() != amounts[0].text.strip():
        return None
    target = m.group("pos")
    pos = pos or (resolve_category_name(target) if target else DEFAULT_CATEGORY)
    if pos is None:
        return None
    return "move_from_saving", move_from_saving(ctx, amounts[0].value, pos)


_MONEY_RE = re.compile(
    r"^(?:cek\s+|lihat\s+)?(?:"
    r"(?:sisa|total)\s+(?:uang|duit)(?:ku)?(?:\s+(?:bulanan|bulan\s+ini|siklus\s+ini|saat\s+ini|sekarang|saya|aku|ku|"
    r"tinggal|masih|ada|berapa))*"
    r"|(?:uang|duit)(?:ku)?(?:\s+(?:bulanan|bulan\s+ini|siklus\s+ini|saat\s+ini|sekarang|saya|aku|ku|tinggal|masih|ada))*"
    r"\s+berapa(?:\s+(?:sekarang|saat\s+ini|bulan\s+ini))?)[\s?.!]*$", re.I)


def money_route(ctx: Ctx, text: str) -> tuple[str, str] | None:
    """"sisa uang bulanan berapa?" / "uang saya berapa": uang saat ini + sisa tiap pos (tanpa LLM)."""
    if _MONEY_RE.match(text):
        return "get_budget_status", money_report(ctx)
    return None


_FORGOT_ASK_RE = re.compile(
    r"(?<!\w)(?:lupa\s+(?:(?:di)?(?:catat|catet)|nyatat|nyatet|mencatat)"
    r"|(?:catat(?:kan|in)?|catet(?:in)?|mencatat|dicatat|tambah(?:kan|in)?|masuk(?:kan|in)?|input(?:kan)?)"
    r"(?:\s+\w+)?\s+pengeluaran(?:ku)?)(?!\w)", re.I)
_NOT_FORGOT_RE = re.compile(r"(?<!\w)(?:jangan\s+lupa|ingetin|ingatin|ingatkan|remind\w*|tugas|jadwal|agenda)(?!\w)", re.I)


def backdate_route(ctx: Ctx, text: str) -> tuple[str, str] | None:
    """"Bisa catat pengeluaran kemarin?" / "lupa catat makan": belum ada nominal, jadi jelaskan caranya.
    Tanpa ini LLM bisa menjadikannya to-do."""
    if (find_amounts(text) or has_code(text, TODO) or has_code(text, PIN)
            or not _FORGOT_ASK_RE.search(text) or _NOT_FORGOT_RE.search(text)):
        return None
    if any(d.value > ctx.today for d in find_dates(text, ctx.today)):
        return None
    return "add_transactions", (
        "Bisa. Sebut tanggalnya sekalian dengan isi dan nominalnya, misalnya:\n"
        '• "kemarin makan 19rb @MKNMM"\n'
        '• "tgl 22 sarapan 10rb, makan siang 20rb"\n'
        '• "22 des parkir 2rb" atau "2 hari lalu bensin 30rb"'
    )


_DAILY_RE = re.compile(
    r"^(?:ubah\s+|ganti\s+|set\s+)?jatah\s+(?:harian|makan(?:\s+harian)?)(?:\s+(?:jadi|=))?\s+(?P<amt>.+?)[\s.!]*$", re.I)


def daily_route(ctx: Ctx, text: str) -> tuple[str, str] | None:
    """"jatah harian 60rb": ubah jatah makan per hari (tanpa LLM)."""
    m = _DAILY_RE.match(text)
    if m is None:
        return None
    amounts = find_amounts(m.group("amt"))
    if len(amounts) != 1 or m.group("amt").strip() != amounts[0].text.strip():
        return None
    return "set_daily_allowance", set_daily_allowance(ctx, amounts[0].value)


_OPENING_RE = re.compile(
    r"^(?:set\s+)?saldo\s+(?:awal\s+tabungan|tabungan\s+awal)(?:\s+(?:jadi|=))?\s+(?P<amt>.+?)[\s.!]*$", re.I)
_BALANCE_RE = re.compile(  # "saldo tabungan", "jumlah tabungan jadi berapa", "tabunganku berapa"
    r"^(?:cek\s+|lihat\s+)?(?:"
    r"(?:saldo|jumlah|total|uang)\s+tabungan(?:ku)?(?:\s+(?:saya|aku|ku|berapa|sekarang|jadi))*"
    r"|tabungan(?:ku)?(?:\s+(?:saya|aku|ku|sekarang|jadi))*\s+berapa(?:\s+sekarang)?"
    r"|berapa\s+(?:saldo\s+|jumlah\s+|total\s+|uang\s+)?tabungan(?:ku)?(?:\s+(?:saya|aku|ku|sekarang))*"
    r")[\s?.!]*$", re.I)


def saving_route(ctx: Ctx, text: str) -> tuple[str, str] | None:
    """"saldo tabungan" / "saldo tabungan awal 5jt" (tanpa LLM)."""
    if _BALANCE_RE.match(text):
        return "saving_balance", saving_report(ctx)
    m = _OPENING_RE.match(text)
    if m is None:
        return None
    amounts = find_amounts(m.group("amt"))
    if len(amounts) != 1 or m.group("amt").strip() != amounts[0].text.strip():
        return None
    return "saving_balance", set_saving_opening(ctx, amounts[0].value)


def target_route(ctx: Ctx, text: str) -> tuple[str, str] | None:
    """"target tabungan 1,5jt" (opsional "@MKNMM" = ke pos mana selisihnya): siklus ini saja, tanpa LLM."""
    plain = strip_codes(text)
    m = _TARGET_RE.match(plain)
    if m is None:
        return None
    amounts = find_amounts(m.group("amt"))
    if len(amounts) != 1 or m.group("amt").strip() != amounts[0].text.strip():
        return None
    return "set_saving_target", set_saving_target(ctx, amounts[0].value, code_category(text))


def debt_route(ctx: Ctx, text: str) -> tuple[str, str] | None:
    """"bayar utang 100rb" / "lunasi utang" / "utang": utang ke tabungan sendiri (tanpa LLM). Kalimat lain
    ("bayar utang Budi 50rb") bukan urusan ini dan dicatat seperti biasa."""
    if _DEBT_ASK_RE.match(text):
        return "debt", debt_report(ctx)
    m = _REPAY_RE.match(" ".join(text.split()))
    if m is None:
        return None
    rest = (m.group("rest") or "").strip()
    amounts = find_amounts(rest)
    everything = rest.lower() in ("lunas", "semua", "semuanya") or (not rest and m.group("verb").lower() == "lunasi")
    if rest and not everything and not (len(amounts) == 1 and rest == amounts[0].text.strip()):
        return None
    owed = debt(ctx.session).remaining
    if not owed:
        return "debt", ('Nggak ada utang ke tabungan. Kalau utang ke orang lain, sebut namanya, '
                        'mis. "bayar utang Budi 100rb".')
    if not everything and not amounts:
        return "debt", f'Utang ke tabungan {rp(owed)}. Bayar berapa? Mis. "bayar utang 100rb" atau "lunasi utang".'
    amount = owed if everything else amounts[0].value
    if amount > owed:
        return "debt", (f"Utangmu tinggal {rp(owed)}, jadi {rp(amount)} kelebihan dan belum kucatat. "
                        'Ketik "lunasi utang", sisanya catat sebagai "nabung ...".')
    return "debt", propose_transactions(ctx, [Draft("repay", amount, "Bayar utang tabungan", None, ctx.today)])


def code_route(ctx: Ctx, text: str) -> tuple[str, str] | None:
    """Perintah berkode unik (@TODO, @KOSAN, ...) diproses KODE, tanpa LLM: kode yang menentukan tujuannya.
    None = tidak berkode, atau pemasukan (biar jalur biasa yang menanganinya)."""
    if asks_codes(text):
        return "chat", CODE_HELP
    wrong = unknown_code(text)
    if wrong:
        return "chat", f"Kode @{wrong} nggak ada, jadi belum kucatat.\n{CODE_HELP}"
    parts = split_coded(text, lambda t: bool(find_amounts(t)))
    if not parts:
        return None
    if any(code != TODO and _SALARY_RE.search(seg) for seg, code in parts):
        return None  # gaji: jalur biasa (menawarkan siklus baru)
    today = ctx.today
    replies: list[str] = []
    intents: list[str] = []
    drafts: list[Draft] = []
    missing: list[Draft] = []  # bagian berkode yang belum menyebut nominal
    # "kemarin makan 10k @MKNMM, parkir 2k @LAIN": satu tanggal lampau berlaku untuk semua bagian.
    dates = {d.value for d in find_dates(strip_codes(text), today)}
    past = next(iter(dates)) if len(dates) == 1 and min(dates) < today else None
    pin = has_code(text, PIN)
    replies_pin: list[str] = []
    for seg, code in parts:
        if code in (TODO, PIN):
            if pin and re.match(r"(?:untuk\s+)?(?:yang|yg)\b", seg, re.I):  # "yang tagih deposit @PIN" = sematkan yang ada
                target = re.sub(r"^(?:untuk\s+)?(?:yang|yg)\s+", "", seg, flags=re.I)
                replies_pin.append(update_task(ctx, target, "pin"))
                intents.append("update_task")
            continue
        category = CODE_CATEGORIES.get(code or "")
        if category and re.match(r"(?:untuk\s+)?(?:yang|yg)\b", seg, re.I):  # "yang bubur ayam @MKNMM" = koreksi pos
            found = match_category_fix(f"{strip_fix_verb(seg)} masuk ke makan")
            if found is not None:
                replies.append(edit_transaction(ctx, found[0], Changes(category=category)))
                intents.append("edit_transaction")
                continue
        if code == LOAN and re.match(r"(?:untuk\s+)?(?:yang|yg)\b", seg, re.I):  # "yang denda @PINJAM" = jadikan utang
            found = match_category_fix(f"{strip_fix_verb(seg)} masuk ke makan")
            if found is not None:
                replies.append(mark_as_loan(ctx, found[0]))
                intents.append("edit_transaction")
                continue
        income = category is not None and _CODED_INCOME_RE.match(seg) is not None
        priced = bool(find_amounts(seg))
        if priced:
            items = parse_items(seg, today)
        elif income and code == "TBG":  # dua catatan sekaligus (masuk + setor): minta ketik ulang lengkap
            replies.append(f'"{seg}" nominalnya berapa? Contoh: "{seg.lower()} 10rb @{code}".')
            intents.append("add_transactions")
            continue
        else:  # tanpa nominal: satu catatan yang nominalnya ditanyakan
            own = find_dates(seg, today)
            name = clean_description(strip_dates(seg, today)) or "Pengeluaran"
            items = [ParsedItem(name, None, None, own[0].value if own else today, bool(own))]
        target = drafts if priced else missing
        for it in items:
            if past and not it.has_own_date:
                it.tx_date = past
            if income:
                target.append(Draft("income", it.amount, it.description, category, it.tx_date, "extra"))
                if code == "TBG":  # masuk tabungan = sekalian disetor
                    target.append(Draft("expense", it.amount, f"Setor: {it.description}", category, it.tx_date))
                continue
            if code == LOAN:
                target.append(Draft("loan", it.amount, it.description, None, it.tx_date))
                continue
            name = category or guess_category(it.description) or DEFAULT_CATEGORY
            target.append(Draft("expense", it.amount, it.description, name, it.tx_date))
    if drafts:
        replies.append(propose_transactions(ctx, drafts))
        intents.append("add_transactions")
    if missing:
        intents.append("add_transactions")
        if get_pending(ctx) is None:  # bertanya sambil MENGINGAT, jadi balasan "10k" cukup
            replies.append(propose_transactions(ctx, missing))
        else:
            replies += [f'"{d.description}" nominalnya berapa? Ketik ulang lengkap dengan nominalnya.' for d in missing]
    todo = ", ".join(seg for seg, code in parts if code in (TODO, PIN)
                     and not (pin and re.match(r"(?:untuk\s+)?(?:yang|yg)\b", seg, re.I)))
    replies += replies_pin
    if todo:
        calls = rule_route(todo, today) or []
        if calls and calls[0].name in ("list_tasks", "update_task"):
            replies.append(execute(ctx, calls[0], todo))
            intents.append(calls[0].name)
        else:
            replies.append(_add_task(ctx, [], todo))
            intents.append("add_task")
            if pin:
                replies.append(pin_new_tasks(ctx))
    if not replies:
        return None
    return "+".join(dict.fromkeys(intents)), "\n\n".join(replies)


def job_sources(settings: Settings) -> dict[str, bool]:
    return {
        "Gmail": bool(settings.gmail_address and settings.gmail_app_password.get_secret_value()),
        "Remotive": settings.remotive_enabled,
        "Jooble": bool(settings.jooble_api_key.get_secret_value()),
    }


def respond_file(
    session_factory: sessionmaker[Session],
    settings: Settings,
    msg_id: str,
    file_name: str,
    mime: str,
    fetch: Callable[[], bytes | None],
    llm: LLMProvider | None,
    now: datetime,
) -> tuple[str, str]:
    """Dokumen masuk: hanya CV PDF (J-01). Isi PDF tidak disimpan; kontak dibuang sebelum ke LLM."""
    if mime != "application/pdf" and not file_name.lower().endswith(".pdf"):
        return "unsupported", 'Untuk sekarang aku cuma bisa baca CV dalam PDF. Atau tempel isinya: "cv: <isi CV>".'
    data = fetch()
    with session_factory() as s:
        ctx = Ctx(s, now, msg_id)
        reply = job_commands.respond_document(ctx, file_name, mime, data, llm,
                                              job_commands.llm_error_logger(session_factory, settings))
        s.commit()
    return "job_cv", reply
