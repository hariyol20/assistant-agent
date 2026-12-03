"""Pasang (atau hapus) webhook Telegram, lalu tampilkan getWebhookInfo.

Pemakaian (dari folder proyek, .venv aktif):
    python scripts/set_webhook.py           # setWebhook ke PUBLIC_BASE_URL/webhook/telegram
    python scripts/set_webhook.py --delete  # hapus webhook

Semua nilai dibaca dari .env. Token tidak pernah diterima lewat argumen
dan tidak pernah dicetak.
"""

import argparse
import sys
from datetime import UTC, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import Settings  # noqa: E402
from app.messaging.telegram import SECRET_TOKEN_RE, TelegramAdapter, TelegramError  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--delete", action="store_true", help="hapus webhook")
    args = parser.parse_args()

    settings = Settings()
    if not settings.telegram_bot_token.get_secret_value():
        print("TELEGRAM_BOT_TOKEN belum diisi di .env", file=sys.stderr)
        return 1
    secret = settings.telegram_webhook_secret.get_secret_value()
    adapter = TelegramAdapter(settings.telegram_bot_token.get_secret_value(), secret)

    try:
        if args.delete:
            adapter.call("deleteWebhook", {"drop_pending_updates": True})
            print("Webhook dihapus.")
        else:
            base = settings.public_base_url.rstrip("/")
            if not base.startswith("https://"):
                print("PUBLIC_BASE_URL harus diisi dan diawali https:// (mis. https://nama-proyek.vercel.app)", file=sys.stderr)
                return 1
            if not SECRET_TOKEN_RE.fullmatch(secret):
                print("TELEGRAM_WEBHOOK_SECRET harus 1-256 karakter A-Z a-z 0-9 _ -", file=sys.stderr)
                return 1
            adapter.call(
                "setWebhook",
                {
                    "url": f"{base}/webhook/telegram",
                    "secret_token": secret,
                    "allowed_updates": ["message"],
                    "drop_pending_updates": True,
                },
            )
            print("setWebhook: berhasil.")

        info = adapter.call("getWebhookInfo", {}) or {}
    except TelegramError as exc:
        print(f"Gagal: {exc}", file=sys.stderr)
        return 1

    last_error_date = info.get("last_error_date")
    print("--- getWebhookInfo ---")
    print(f"url                  : {info.get('url') or '(kosong)'}")
    print(f"pending_update_count : {info.get('pending_update_count', 0)}")
    print(f"last_error_message   : {info.get('last_error_message') or '-'}")
    if last_error_date:
        print(f"last_error_date (UTC): {datetime.fromtimestamp(last_error_date, UTC):%Y-%m-%d %H:%M:%S}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
