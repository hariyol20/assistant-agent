"""Konfigurasi dari environment variable (di Vercel) atau file .env (di laptop).

Semua rahasia memakai SecretStr agar tidak ikut tercetak bila objek Settings
muncul di log atau pesan error.
"""

from functools import lru_cache
from pathlib import Path

from pydantic import SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    database_url: SecretStr = SecretStr("")
    # Hanya untuk pytest dan `alembic -x target=dev`; isi dengan string pooled branch Neon "dev".
    test_database_url: SecretStr = SecretStr("")
    telegram_bot_token: SecretStr = SecretStr("")
    telegram_webhook_secret: SecretStr = SecretStr("")
    # Kosong = mode setup: bot hanya membalas "ID kamu: <id>".
    owner_telegram_id: str = ""
    # Nama wajib CRON_SECRET: Vercel Schedules mengirimnya sebagai
    # "Authorization: Bearer <CRON_SECRET>" ke target path.
    cron_secret: SecretStr = SecretStr("")
    public_base_url: str = ""

    # LLM (Sprint 1). groq | gemini | none. Tanpa key = bot jalan dengan pengenal pola kode.
    llm_provider: str = "groq"
    llm_model: str = ""  # kosong = bawaan provider (app/llm/__init__.py)
    groq_api_key: SecretStr = SecretStr("")
    gemini_api_key: SecretStr = SecretStr("")
    llm_timeout_seconds: float = 15.0
    vision_model: str = ""  # model baca foto struk; kosong = bawaan (app/llm/vision.py)

    # Lowongan (Sprint 5). Gmail lewat IMAP + App Password, dibaca READ-ONLY oleh kode.
    gmail_address: str = ""
    gmail_app_password: SecretStr = SecretStr("")
    gmail_label: str = "Lowongan"
    # Jooble: key berlaku per domain negara (mis. id.jooble.org). Kosong = sumber dilewati.
    jooble_api_key: SecretStr = SecretStr("")
    jooble_host: str = "id.jooble.org"
    remotive_enabled: bool = True

    # K-09 dashboard web. false = semua rute /dashboard mati (tombol darurat).
    dashboard_enabled: bool = True
    # Hash sandi (scripts/make_dashboard_hash.py). Kosong = login sandi mati, hanya tautan dari bot.
    dashboard_password_hash: SecretStr = SecretStr("")

    @field_validator("owner_telegram_id", "public_base_url", "gmail_address", "jooble_host", mode="before")
    @classmethod
    def _strip(cls, value: object) -> str:
        return str(value or "").strip()

    @property
    def setup_mode(self) -> bool:
        return not self.owner_telegram_id

    def secret_values(self) -> list[str]:
        """Semua nilai rahasia yang tidak boleh muncul di log/error_log."""
        values = [
            self.database_url.get_secret_value(),
            self.test_database_url.get_secret_value(),
            self.telegram_bot_token.get_secret_value(),
            self.telegram_webhook_secret.get_secret_value(),
            self.cron_secret.get_secret_value(),
            self.groq_api_key.get_secret_value(),
            self.gemini_api_key.get_secret_value(),
            self.gmail_app_password.get_secret_value(),
            self.jooble_api_key.get_secret_value(),
            self.dashboard_password_hash.get_secret_value(),
        ]
        for url in values[:2]:
            password = _password_of(url)
            if password:
                values.append(password)
        return [v for v in values if v]


def _password_of(url: str) -> str | None:
    if not url:
        return None
    try:
        from sqlalchemy.engine import make_url

        return make_url(url).password
    except Exception:
        return None


@lru_cache
def get_settings() -> Settings:
    return Settings()
