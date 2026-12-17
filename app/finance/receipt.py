"""Foto struk -> satu draf pengeluaran (total saja) -> disimpan HANYA setelah dikonfirmasi.

Model foto hanya melaporkan isi struk; total dan tanggal divalidasi di sini. Foto tidak disimpan.
"""

import re
from collections.abc import Callable
from datetime import date, datetime, timedelta
from typing import Any

from app.codes import code_category, strip_codes
from app.config import Settings
from app.db import SessionFactory
from app.errors import log_error
from app.finance.fmt import rp, tgl, today_wib
from app.finance.parsing import DEFAULT_CATEGORY, guess_category, normalize, parse_money, yes_no
from app.finance.service import (
    Ctx,
    Draft,
    PendingOutcome,
    commit_transactions,
    get_pending,
    set_pending,
)
from app.llm.base import LLMError
from app.llm.vision import CATEGORIES, GroqVision

MAX_IMAGE_BYTES = 3 * 1024 * 1024
RECENT_DAYS = 31  # tanggal struk di luar rentang ini dianggap salah baca -> hari ini
PENDING_KIND = "receipt"

REPLY_OFF = "Baca struk belum aktif (GROQ_API_KEY kosong). Ketik aja dulu, mis. \"belanja 45rb\"."
REPLY_TOO_BIG = "Fotonya kebesaran. Kirim sebagai foto biasa (bukan file) ya."
REPLY_BUSY = "Kuota baca struk lagi penuh. Coba lagi sebentar, atau ketik aja totalnya."
REPLY_FAILED = "Struknya belum bisa kubaca sekarang. Coba kirim lagi atau ketik aja, mis. \"belanja 45rb\"."
REPLY_NOT_RECEIPT = "Itu kayaknya bukan struk. Kalau mau dicatat, ketik aja, mis. \"belanja 45rb\"."
RUPIAH = {"", "IDR", "RP", "RUPIAH"}
REPLY_FOREIGN = ('Struk ini dalam {code}, sedangkan aku cuma mencatat rupiah. '
                 'Ketik aja totalnya dalam rupiah, mis. "belanja 45rb".')
REPLY_NO_TOTAL ="Totalnya nggak kebaca. Foto lagi yang lebih jelas, atau ketik aja, mis. \"belanja 45rb\"."

_URL_RE = re.compile(r"(?:https?://|www\.)\S+", re.I)
_NOT_ITEMS_RE = re.compile(r"pembayaran|transfer|qris|transaksi|berhasil", re.I)
_AMOUNT_PREFIX_RE = re.compile(
    r"^\s*(?:(?:total(?:nya)?|harusnya|nominal(?:nya)?|yang (?:benar|bener))\s*:?\s*)?", re.I
)
_CATEGORY_ALIASES = {
    "makan": "Makan & Minum", "makan minum": "Makan & Minum", "makan dan minum": "Makan & Minum",
    "lain": "Lain-lain", "lain lain": "Lain-lain", "lainnya": "Lain-lain", "jajan": "Lain-lain",
    "kos": "Kos & Tempat Tinggal", "tabungan": "Tabungan",
}


def _clean(value: Any, limit: int) -> str:
    text = _URL_RE.sub("", str(value or ""))
    text = re.sub(r"[\x00-\x1f\x7f]+", " ", text)
    text = re.sub(r"\s+", " ", text).strip(" ,.:-")
    return text[:limit].strip()


def parse_total(raw: Any) -> int | None:
    """Total seperti tercetak di struk -> rupiah bulat, apa pun gaya angkanya (lihat parsing.parse_money).
    Selain satu nominal -> None."""
    if isinstance(raw, bool):
        return None
    if isinstance(raw, int | float):
        return parse_money(f"{raw:.2f}".rstrip("0").rstrip(".")) if raw > 0 else None
    return parse_money(raw)


def _printed_date(raw: Any) -> date | None:
    try:
        return date.fromisoformat(str(raw or "").strip())
    except ValueError:
        return None


def _receipt_date(raw: Any, today: date) -> date:
    value = _printed_date(raw)
    return value if value and today - timedelta(days=RECENT_DAYS) <= value <= today else today


def date_warning(raw: Any, today: date) -> str:
    """Tanggal di struk terbaca tapi tidak dipakai: bilang ke pengguna, jangan diam-diam diganti."""
    value = _printed_date(raw)
    if value is None or value == _receipt_date(raw, today):
        return ""
    return f"⚠️ Di struk tertulis {tgl(value, False)} {value.year}, jadi kutaruh di hari ini."


def draft_from_report(report: dict[str, Any], caption: str, today: date) -> Draft | None:
    total = parse_total(report.get("total"))
    if total is None:
        return None
    coded = code_category(caption)
    caption = _clean(strip_codes(caption), 60)
    merchant = _clean(report.get("merchant"), 40)
    if merchant.isupper():
        merchant = merchant.title()
    summary = _clean(report.get("summary"), 50)
    # Bukti transfer/QRIS tidak merinci barang: ringkasan yang hanya mengulang tidak dipakai.
    if _NOT_ITEMS_RE.search(summary) or (merchant and merchant.lower() in summary.lower()):
        summary = ""
    if caption:
        description = caption
    else:
        description = f"{merchant or 'Struk'} ({summary})" if summary else merchant or "Struk"
    category = coded or (guess_category(caption) if caption else None)  # kode/keterangan dari pengguna menang
    if category is None:
        reported = report.get("category")
        category = reported if reported in CATEGORIES else DEFAULT_CATEGORY
    return Draft("expense", total, description[:100], category, _receipt_date(report.get("date"), today))


def propose_receipt(ctx: Ctx, draft: Draft, warning: str = "") -> str:
    set_pending(ctx, PENDING_KIND, {"drafts": [draft.to_json()]})
    return "\n".join(line for line in [
        f"🧾 Dari struk ({tgl(draft.tx_date)}):",
        f"• {draft.description}: {rp(draft.amount or 0)} ({draft.category})",
        warning,
        'Simpan? Balas "ya" atau "batal".',
        'Kalau keliru, balas total yang benar (mis. "45rb") atau kategorinya (mis. "makan").',
    ] if line)


def resolve_receipt(ctx: Ctx, payload: dict[str, Any], text: str) -> PendingOutcome:
    """Jawaban atas struk yang menunggu. Pesan lain (mis. "kopi 18rb") membatalkannya."""
    draft = Draft.from_json(payload["drafts"][0])
    answer = yes_no(text)
    if answer in ("yes", "record_only"):
        return PendingOutcome(True, "add_transactions", commit_transactions(ctx, [draft]))
    if answer == "no":
        return PendingOutcome(True, "cancel", "Oke, struknya nggak jadi dicatat.")
    amount = parse_money(_AMOUNT_PREFIX_RE.sub("", text))
    if amount is not None:
        draft.amount = amount
        return PendingOutcome(True, PENDING_KIND, propose_receipt(ctx, draft))
    key = re.sub(r"^(?:kategori(?:nya)?|masukin ke|ke)\s+", "", normalize(text))
    if key in _CATEGORY_ALIASES:
        draft.category = _CATEGORY_ALIASES[key]
        return PendingOutcome(True, PENDING_KIND, propose_receipt(ctx, draft))
    return PendingOutcome(False, dropped=True)


def respond_receipt(
    session_factory: SessionFactory,
    settings: Settings,
    msg_id: str,
    caption: str,
    mime: str,
    fetch: Callable[[], bytes | None],
    reader: GroqVision | None,
    now: datetime,
    attachment: dict[str, Any] | None = None,
) -> tuple[str, str]:
    """Foto masuk dari pemilik. Mengembalikan (intent, balasan). Tidak menyimpan transaksi apa pun.
    Bila bukan struk, foto ditawarkan sebagai lampiran tugas (`attachment`)."""
    if reader is None:
        return "receipt_failed", REPLY_OFF
    try:
        image = fetch()
        if image is None:
            return "receipt_failed", REPLY_TOO_BIG
        report = reader.read_receipt(image, mime)
    except LLMError as exc:
        log_error(session_factory, settings, "llm:struk", exc, {"msg_id": msg_id})
        return "receipt_failed", REPLY_BUSY if "429" in str(exc) else REPLY_FAILED
    except Exception as exc:  # gagal unduh dari Telegram, dll.
        log_error(session_factory, settings, "agent:struk", exc, {"msg_id": msg_id})
        return "receipt_failed", REPLY_FAILED
    if report.get("is_receipt") is not True:
        if attachment:
            from app.tasks.service import offer_attach  # impor lambat: tasks.service memakai finance.service

            return offer_attach(session_factory, msg_id, attachment, now, "Itu kayaknya bukan struk. ")
        return "receipt_failed", REPLY_NOT_RECEIPT
    code = re.sub(r"[^A-Za-z]", "", str(report.get("currency") or "")).upper()[:5]
    if code not in RUPIAH:  # jangan mencatat angka dolar/ringgit sebagai rupiah
        return "receipt_failed", REPLY_FOREIGN.format(code=code)
    draft = draft_from_report(report, caption, today_wib(now))
    if draft is None:
        return "receipt_failed", REPLY_NO_TOTAL
    with session_factory() as s:
        ctx = Ctx(s, now, msg_id)
        waiting = get_pending(ctx)
        note = ""
        if waiting is not None and waiting["kind"] == PENDING_KIND:
            note = "(Struk sebelumnya belum disimpan, kuanggap batal.)\n"
        reply = note + propose_receipt(ctx, draft, date_warning(report.get("date"), today_wib(now)))
        s.commit()
    return PENDING_KIND, reply
