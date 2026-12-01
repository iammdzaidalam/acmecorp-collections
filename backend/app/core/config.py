"""Settings from the environment. Secrets live only here and in .env."""

from datetime import date
from functools import lru_cache
from pathlib import Path

from pydantic import SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.domain.dates import today_ist

REPO_ROOT = Path(__file__).resolve().parents[3]
PLACEHOLDER_PASSWORD = "change-me"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=REPO_ROOT / ".env", extra="ignore")

    admin_password: SecretStr

    mongodb_uri: str = "mongodb://localhost:27017/?replicaSet=rs0&directConnection=true"
    mongodb_db: str = "acme"
    data_dir: Path = REPO_ROOT / "data"

    org_email: str = ""
    smtp_host: str = "smtp.gmail.com"
    smtp_port: int = 465
    smtp_user: str = ""
    smtp_password: SecretStr = SecretStr("")
    imap_host: str = "imap.gmail.com"
    imap_port: int = 993
    imap_user: str = ""
    imap_password: SecretStr = SecretStr("")
    imap_poll_seconds: int = 60

    llm_providers: str = "fake"
    gemini_api_key: SecretStr = SecretStr("")
    gemini_model: str = "gemini-flash-lite-latest"
    groq_api_key: SecretStr = SecretStr("")
    groq_model: str = "openai/gpt-oss-20b"

    reminder_cooldown_days: int = 7
    cors_origins: str = "http://localhost:5173"
    outbound_allowlist: str = ""
    app_today: date | None = None

    @field_validator("admin_password")
    @classmethod
    def _reject_placeholder(cls, value: SecretStr) -> SecretStr:
        if value.get_secret_value() in ("", PLACEHOLDER_PASSWORD):
            raise ValueError("set ADMIN_PASSWORD in .env to something other than the placeholder")
        return value

    @field_validator("app_today", mode="before")
    @classmethod
    def _blank_is_none(cls, value: object) -> object:
        return value or None

    @property
    def mail_configured(self) -> bool:
        return bool(self.smtp_user and self.imap_user and self.org_email)

    def today(self) -> date:
        return self.app_today or today_ist()

    def csv(self, raw: str) -> list[str]:
        return [part.strip().lower() for part in raw.split(",") if part.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
