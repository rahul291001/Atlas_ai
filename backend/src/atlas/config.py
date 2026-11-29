"""Application configuration.

Settings come from environment variables (prefix ``ATLAS_``) or local ``.env``
files. Nothing secret is hard-coded. Personal data, OAuth tokens and the
database live under ``data_dir`` / ``creds_dir``, both git-ignored.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_ROOT = Path(__file__).resolve().parents[2]
PROJECT_ROOT = BACKEND_ROOT.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="ATLAS_",
        env_file=(
            PROJECT_ROOT / "creds" / ".env",
            PROJECT_ROOT / ".env",
            BACKEND_ROOT / ".env",
        ),
        extra="ignore",
    )

    data_dir: Path = Field(default=PROJECT_ROOT / "data")
    creds_dir: Path = Field(default=PROJECT_ROOT / "creds")
    database_url: str | None = None

    # Network: local only. Binding beyond loopback must be a deliberate change.
    host: str = "127.0.0.1"
    port: int = 8000
    allowed_hosts: list[str] = ["127.0.0.1", "localhost", "testserver"]
    cors_origins: list[str] = [
        "http://127.0.0.1:5173",
        "http://localhost:5173",
        "http://127.0.0.1:8000",
        "http://localhost:8000",
    ]

    # LLM provider (local by default; others optional)
    llm_provider: str = "ollama"
    ollama_url: str = "http://127.0.0.1:11434"
    ollama_model: str = "qwen3:8b"
    llm_timeout_seconds: float = 180.0

    # Optional external provider. Unused unless configured.
    openai_compatible_url: str = ""
    openai_compatible_key: str = ""
    openai_compatible_model: str = ""

    # Locale
    timezone: str = "Australia/Melbourne"
    date_order: str = "DMY"
    currency: str = "AUD"

    # Job sources
    adzuna_app_id: str = ""
    adzuna_app_key: str = ""
    adzuna_country: str = "au"

    # Google
    google_client_secret_file: Path | None = None
    google_redirect_port: int = 8790

    # Native toasts from the backend. The desktop app turns this off and shows its own.
    desktop_notifications: bool = True

    # Background worker
    worker_enabled: bool = True
    worker_interval_seconds: int = 30
    backup_keep: int = 14

    @property
    def db_url(self) -> str:
        if self.database_url:
            return self.database_url
        return f"sqlite:///{(self.data_dir / 'atlas.db').as_posix()}"

    @property
    def secrets_dir(self) -> Path:
        return self.data_dir / "secrets"

    def google_client_file(self) -> Path | None:
        if self.google_client_secret_file and self.google_client_secret_file.exists():
            return self.google_client_secret_file
        for base in (self.secrets_dir, self.creds_dir):
            if base.exists():
                matches = sorted(base.glob("client_secret*.json"))
                if matches:
                    return matches[0]
        return None

    def ensure_dirs(self) -> None:
        for sub in ("", "backups", "secrets", "uploads", "documents", "inbox"):
            (self.data_dir / sub).mkdir(parents=True, exist_ok=True)


@lru_cache
def get_settings() -> Settings:
    return Settings()
