"""Uji cepat LLM yang dikonfigurasi di .env (LLM_PROVIDER, GROQ_API_KEY, ...).

Mengirim contoh pesan HANDOFF bagian 11 ke LLM dan mencetak tool yang dipilih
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

EXAMPLES = [
    "makan siang 25rb, kopi 18k, parkir 2000",
    "yang kopi tadi salah, harusnya 15rb",
    "undo",
    "sisa jatah harian berapa?",
    "bulan ini paling banyak habis buat apa?",
    "kiriman masuk 5.729.000",
    "kemarin token listrik 100rb",
    "halo",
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
    for text in EXAMPLES:
        t0 = time.perf_counter()
        try:
            result = llm.complete(system, text, TOOLS)
        except LLMError as exc:
            failed += 1
            print(f"\n> {text}\n  GAGAL: {redact(str(exc), settings)}")
            continue
        ms = int((time.perf_counter() - t0) * 1000)
        print(f"\n> {text}  ({ms} ms)")
        for call in result.tool_calls:
            print(f"  tool {call.name}: {json.dumps(call.args, ensure_ascii=False)}")
        if result.text:
            print(f"  teks: {result.text[:200]}")
        time.sleep(2.5)  # jaga di bawah batas RPM tier gratis
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
