"""Uji cepat LLM yang dikonfigurasi di .env (LLM_PROVIDER, GROQ_API_KEY, ...).

Mengirim contoh pesan keuangan (HANDOFF bagian 11) dan to-do (Sprint 2) ke LLM dan mencetak tool yang dipilih
beserta argumennya. Tidak menyentuh database dan tidak mencetak API key.

    .\\.venv\\Scripts\\python.exe scripts\\llm_smoke.py
"""

import json
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import Settings  # noqa: E402
from app.core.agent import TOOLS, build_system_prompt  # noqa: E402
from app.errors import redact  # noqa: E402
from app.finance.fmt import today_wib  # noqa: E402
from app.llm import DEFAULT_MODELS, build_llm  # noqa: E402
from app.llm.base import LLMError  # noqa: E402

# (pesan, tool yang diharapkan; None = balasan teks tanpa tool)
EXAMPLES = [
    ("makan siang 25rb, kopi 18k, parkir 2000", "add_transactions"),
    ("yang kopi tadi salah, harusnya 15rb", "edit_transaction"),
    ("undo", "undo_last"),
    ("sisa jatah harian berapa?", "get_budget_status"),
    ("bulan ini paling banyak habis buat apa?", "get_spending_summary"),
    ("gaji masuk 5.729.000", "add_transactions"),
    ("jajan boba 22rb sama beli skincare 80rb", "add_transactions"),
    ("kemarin token listrik 100rb", "add_transactions"),
    ("halo", None),
    # Sprint 2: to-do & jadwal
    ("besok jam 10 meeting sama klien, jam 3 sore bayar listrik", "add_task"),
    ("lusa jam 9 ke dokter gigi", "add_task"),
    ("ingetin Senin depan presentasi skripsi", "add_task"),
    ("tiap Senin jam 6 olahraga", "add_task"),
    ("hari ini ngapain aja?", "list_tasks"),
    ("minggu ini ada apa?", "list_tasks"),
    ("tugas yang belum selesai apa aja?", "list_tasks"),
    ("yang meeting udah selesai", "update_task"),
    ("pindahin meeting ke Jumat jam 2", "update_task"),
    ("hapus tugas meeting", "update_task"),
    # Sprint 3: tagihan kos & peringatan anggaran
    ("bayar kos 1.550.000", "add_transactions"),
    ("kos udah dibayar belum?", "get_budget_status"),
]


def main() -> int:
    settings = Settings()
    llm = build_llm(settings)
    if llm is None:
        print(f"LLM tidak aktif: LLM_PROVIDER={settings.llm_provider!r}, API key kosong?")
        return 1
    model = settings.llm_model or DEFAULT_MODELS.get(settings.llm_provider, "?")
    print(f"Provider: {llm.name}, model: {model}")
    system = build_system_prompt(today_wib(datetime.now(UTC)))
    failed = 0
    for text, expected in EXAMPLES:
        t0 = time.perf_counter()
        try:
            result = llm.complete(system, text, TOOLS)
        except LLMError as exc:
            failed += 1
            print(f"\n> {text}\n  GAGAL: {redact(str(exc), settings)}")
            time.sleep(15)
            continue
        ms = int((time.perf_counter() - t0) * 1000)
        names = [c.name for c in result.tool_calls]
        ok = (expected is None and not names) or (expected is not None and names[:1] == [expected])
        failed += 0 if ok else 1
        print(f"\n> {text}  ({ms} ms) {'OK' if ok else f'BEDA (harap {expected})'}")
        for call in result.tool_calls:
            print(f"  tool {call.name}: {json.dumps(call.args, ensure_ascii=False)}")
        if result.text:
            print(f"  teks: {result.text[:200]}")
        time.sleep(15)  # Groq gratis: 8.000 token/menit, ~1.750 token per panggilan
    print(f"\n{len(EXAMPLES) - failed}/{len(EXAMPLES)} sesuai harapan")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
