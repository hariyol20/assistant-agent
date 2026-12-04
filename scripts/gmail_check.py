"""Cek koneksi Gmail (IMAP, READ-ONLY) dari .env: login, label, jumlah email 3 hari terakhir.

Hanya mencetak jumlah email dan domain pengirim (bukan isi email, bukan alamat lengkap, bukan password).
Tidak menulis ke database dan tidak mengubah apa pun di Gmail (EXAMINE + BODY.PEEK).

    .\\.venv\\Scripts\\python.exe scripts\\gmail_check.py
"""

import sys
from collections import Counter
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import Settings  # noqa: E402
from app.errors import redact  # noqa: E402
from app.jobs.sources import GmailImap, SourceError, platform_of  # noqa: E402


def main() -> int:
    settings = Settings()
    if not settings.gmail_address or not settings.gmail_app_password.get_secret_value():
        print("GMAIL_ADDRESS / GMAIL_APP_PASSWORD belum diisi di .env")
        return 1
    label = settings.gmail_label or "Lowongan"
    g = GmailImap(settings.gmail_address, settings.gmail_app_password.get_secret_value(), label)
    since = date.today() - timedelta(days=3)
    try:
        emails = g.fetch(since, lambda _mid: False, 30)
    except SourceError as exc:
        print("GAGAL:", redact(str(exc), settings))
        return 1
    print(f"Login OK, label {label!r} ada. Email sejak {since:%d/%m}: {len(emails)}")
    senders = Counter(e.sender.split("@")[-1].strip("> ").lower() for e in emails)
    for domain, n in senders.most_common():
        print(f"  {n} email dari ...@{domain} (platform: {platform_of(domain)})")
    links = sum(len(e.links) for e in emails)
    print(f"Total tautan terbaca: {links}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
