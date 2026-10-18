"""Application configuration.

All settings come from environment variables (or a local ``backend/.env`` file).
Nothing secret is hard-coded here; see ``.env.example`` for the full list.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# backend/ directory — used to resolve relative paths regardless of where the
# server is started from.
BACKEND_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=BACKEND_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "CareerPilot AI"
    app_env: str = "development"
    app_host: str = "127.0.0.1"
    app_port: int = 8000

    # Where uploads, generated documents and the SQLite database live.
    # Kept outside the frontend so private files are never served statically.
    data_dir: Path = Field(default=BACKEND_DIR / "data")

    # Leave empty to use a SQLite file inside data_dir.
    database_url: str = ""
    auto_migrate: bool = True

    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = ""
    ollama_timeout_seconds: float = 120.0
    ollama_health_timeout_seconds: float = 3.0

    max_upload_size_mb: int = 10

    frontend_url: str = "http://localhost:5173"

    @field_validator("data_dir", mode="after")
    @classmethod
    def _resolve_data_dir(cls, value: Path) -> Path:
        return value if value.is_absolute() else (BACKEND_DIR / value).resolve()

    @field_validator("ollama_base_url", mode="after")
    @classmethod
    def _strip_trailing_slash(cls, value: str) -> str:
        return value.rstrip("/")

    @field_validator("ollama_model", mode="after")
    @classmethod
    def _strip_model(cls, value: str) -> str:
        return value.strip()

    @property
    def resolved_database_url(self) -> str:
        if self.database_url:
            return self.database_url
        return f"sqlite:///{(self.data_dir / 'careerpilot.db').as_posix()}"

    @property
    def is_sqlite(self) -> bool:
        return self.resolved_database_url.startswith("sqlite")

    def ensure_data_dirs(self) -> None:
        for sub in ("", "uploads", "generated"):
            (self.data_dir / sub).mkdir(parents=True, exist_ok=True)


@lru_cache
def get_settings() -> Settings:
    return Settings()
