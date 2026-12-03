"""Agent keuangan Sprint 1: pesan -> tool -> balasan.

Urutan: (1) jawaban atas pertanyaan tertunda (ya/batal/nominal), (2) "undo",
(3) LLM memilih tool, (4) cadangan pengenal pola KODE bila LLM tidak ada/gagal.
Output LLM tidak dipercaya mentah: nominal harus cocok dengan nominal yang
benar-benar ada di pesan, tanggal harus berasal dari ungkapan di pesan, dan
kategori harus ada di database.
"""

import re
from datetime import date, datetime
from typing import Any

from sqlalchemy.orm import Session, sessionmaker

from app.config import Settings
from app.errors import log_error
from app.finance.fmt import tgl, today_wib
from app.finance.parsing import (
    DEFAULT_CATEGORY,
    clean_description,
    find_amounts,
    find_dates,
    guess_category,
    is_undo,
    looks_like_base_income,
    looks_like_income,
    normalize,
    parse_amount,
    parse_date,
    parse_items,
    yes_no,
)
from app.finance.seed import DEFAULT_CATEGORIES
from app.finance.service import (
    PERIODS,
    Changes,
    Ctx,
    Draft,
    budget_status,
    edit_transaction,
    propose_transactions,
    resolve_category,
    resolve_pending,
    set_budget,
    spending_summary,
    undo_last,
)
from app.llm.base import LLMError, LLMProvider, ToolCall, ToolSpec

MAX_CALLS = 3
MAX_TEXT_REPLY = 1500

HELP = (
    "Sekarang aku bisa bantu urusan keuangan dulu ya:\n"
    '• catat: "makan siang 25rb, kopi 18k, parkir 2000"\n'
    '• koreksi: "yang kopi tadi salah, harusnya 15rb" atau "undo"\n'
    '• cek: "sisa jatah harian berapa?", "bulan ini paling banyak habis buat apa?"\n'
    '• anggaran: "anggaran transport jadi 150rb"\n'
    '• siklus: "kiriman masuk 5.729.000"\n'
    "To-do dan lowongan menyusul di sprint berikutnya."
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
Saat ini kamu menangani modul keuangan anak kos: catat pengeluaran/pemasukan, koreksi,
undo, rekap, status anggaran/jatah harian, ubah anggaran. To-do dan lowongan belum tersedia.

Aturan:
- Semua baca/tulis data keuangan WAJIB lewat tool. Jangan pernah menyebut angka, total,
  sisa, atau tanggal dari ingatanmu sendiri.
- amount_text: salin nominal PERSIS seperti ditulis pengguna ("25rb", "18k", "5.729.000").
- date_text: salin ungkapan tanggal persis ("kemarin", "tadi", "tgl 5"); kosongkan jika tidak ada.
- Satu pesan bisa berisi banyak transaksi: masukkan semuanya ke SATU panggilan add_transactions.
- Kategori pilih dari daftar. Nabung = Tabungan. Token listrik = Listrik. Bayar kos = Kos & Tempat Tinggal.
- "kiriman"/"uang bulanan" = type income, income_kind base. Pemasukan lain (fee, bonus, hadiah uang) = income_kind extra.
- Pertanyaan "bulan ini"/"siklus ini" = period this_cycle.
- Koreksi ("yang kopi tadi salah, harusnya 15rb") = edit_transaction, target = kata kunci ("kopi").
- Pesan bukan soal keuangan: balas teks singkat tanpa tool.
- Jika nominal/kategori benar-benar ambigu: balas SATU pertanyaan singkat tanpa tool."""

_ITEM_SCHEMA = {
    "type": "object",
    "properties": {
        "description": {"type": "string", "description": "Nama singkat, mis. 'Makan siang'"},
        "amount_text": {"type": "string", "description": "Nominal persis seperti ditulis pengguna"},
        "category": _OPTIONAL_CATEGORY,
        "date_text": {"type": "string", "description": "Ungkapan tanggal persis dari pesan; hilangkan bila tidak ada"},
        "type": {"type": "string", "enum": ["expense", "income"]},
        "income_kind": {"type": "string", "description": "Untuk income: base (kiriman) atau extra"},
    },
    "required": ["description", "amount_text", "type"],
}

TOOLS = [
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
        "Status anggaran siklus berjalan: sisa, jatah harian, per kategori.",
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
        args: dict[str, Any] = {"target": m.group("target")}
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
        if _SUMMARY_RE.search(t):
            group = "top_items" if re.search(r"terbesar|paling mahal", t) else "category"
            return [ToolCall("get_spending_summary", {"period": _period_from_text(t), "group_by": group})]
        cat = guess_category(t)
        if cat and "?" not in text and len(t.split()) <= 6:
            # "makan siang" tanpa nominal -> tanya nominalnya (satu pertanyaan klarifikasi).
            desc = clean_description(t)
            return [ToolCall("add_transactions", {"items": [
                {"description": desc, "amount_text": "", "type": "expense", "category": cat}]})]
        return None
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
        desc = clean_description(str(raw.get("description") or "")) or "Pengeluaran"
        tx_date = valid_date(raw.get("date_text"), message, today) or default_date
        if raw.get("type") == "income":
            kind = raw.get("income_kind")
            if looks_like_base_income(desc) or looks_like_base_income(message):
                kind = "base"
            drafts.append(Draft("income", amount, desc, None, tx_date, kind if kind in ("base", "extra") else "extra"))
        else:
            cat = resolve_category(s, raw.get("category"))
            name = cat.name if cat else (guess_category(desc) or DEFAULT_CATEGORY)
            drafts.append(Draft("expense", amount, desc, name, tx_date))
    with_amount = sum(1 for d in drafts if d.amount is not None)
    if drafts and with_amount < len(find_amounts(message)):
        return None  # LLM melewatkan item: pakai pemecah kode
    return drafts or None


def _rule_drafts(s: Session, message: str, today: date) -> list[Draft] | None:
    calls = rule_route(message, today)
    if calls and calls[0].name == "add_transactions":
        return drafts_from_items(s, calls[0].args["items"], message, today)
    return None


def execute(ctx: Ctx, call: ToolCall, message: str) -> str:
    a = call.args if isinstance(call.args, dict) else {}
    today = ctx.today
    if call.name == "add_transactions":
        items = a.get("items") if isinstance(a.get("items"), list) else []
        drafts = drafts_from_items(ctx.session, items, message, today) if items else None
        drafts = drafts or _rule_drafts(ctx.session, message, today)
        if not drafts:
            return 'Nominalnya nggak kebaca. Contoh: "makan siang 25rb, parkir 2000".'
        return propose_transactions(ctx, drafts)
    if call.name == "edit_transaction":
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
        s.commit()  # simpan pembatalan pertanyaan tertunda (jika ada)
    if not outcome.dropped and yes_no(text) is not None:
        return "chat", NOTHING_PENDING
    note = "(Pertanyaan sebelumnya kuanggap batal.)\n" if outcome.dropped else ""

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
