"""Buat hash sandi dashboard. Jalankan di laptop sendiri:

    .\\.venv\\Scripts\\python.exe scripts\\make_dashboard_hash.py

Sandi diketik tersembunyi (tidak tampil, tidak disimpan). Yang dicetak hanya HASH; salin baris itu ke
.env dan ke env Vercel sebagai DASHBOARD_PASSWORD_HASH. Jangan tempel sandi atau hash ke chat.
"""

import sys
from getpass import getpass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.web.auth import MIN_PASSWORD_LEN, hash_password  # noqa: E402


def main() -> None:
    print(f"Buat sandi dashboard (minimal {MIN_PASSWORD_LEN} karakter). Ketikan tidak akan tampil.")
    first = getpass("Sandi: ")
    if getpass("Ulangi sandi: ") != first:
        raise SystemExit("Tidak sama. Jalankan lagi.")
    try:
        hashed = hash_password(first)
    except ValueError as exc:
        raise SystemExit(f"Ditolak: {exc}.") from None
    print("\nSalin baris di bawah ke .env dan ke Vercel (Settings > Environment Variables):\n")
    print(f"DASHBOARD_PASSWORD_HASH={hashed}")


if __name__ == "__main__":
    main()
