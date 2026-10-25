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
    # Resume extraction generates a lot of JSON; give it more time than a quick prompt.
    ollama_extraction_timeout_seconds: float = 600.0
    # Context window (tokens) requested from Ollama. Must fit the resume plus the reply.
    ollama_num_ctx: int = 8192

    max_upload_size_mb: int = 10
    # Longest resume text (characters) sent to the model; the rest is still stored.
    max_resume_chars_for_llm: int = 16000

    frontend_url: str = "http://localhost:5173"
    # Host names the backend answers to. Requests for any other host are refused, which stops
    # websites from reaching this local API through DNS rebinding. "testserver" is the name
    # the automated tests use; it isn't a real address.
    allowed_hosts: list[str] = Field(default_factory=lambda: ["127.0.0.1", "localhost", "::1", "testserver"])

    # Job sources. Keys are optional; a source without its key is shown as "not configured".
    # They are read from backend/.env only and never stored in the database or sent to the browser.
    adzuna_app_id: str = ""
    adzuna_app_key: str = ""
    reed_api_key: str = ""
    job_http_timeout_seconds: float = 20.0

    # The "Open and fill" browser assistant (optional; needs requirements-apply.txt).
    # Keep this false so you can see and check the form; tests run it without a window.
    browser_headless: bool = False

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
    def _check_model(cls, value: str) -> str:
        value = value.strip()
        if any(ch.isspace() for ch in value):
            raise ValueError(
                f"OLLAMA_MODEL must be a single model name such as 'qwen2.5:7b', but it is {value!r}. "
                "Fix the OLLAMA_MODEL line in backend/.env (something else may have been pasted onto it)."
            )
        return value

    @property
    def resolved_database_url(self) -> str:
        if self.database_url:
            return self.database_url
        return f"sqlite:///{(self.data_dir / 'careerpilot.db').as_posix()}"

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_size_mb * 1024 * 1024

    @property
    def uploads_dir(self) -> Path:
        return self.data_dir / "uploads"

    @property
    def is_sqlite(self) -> bool:
        return self.resolved_database_url.startswith("sqlite")

    def ensure_data_dirs(self) -> None:
        for sub in ("", "uploads", "generated"):
            (self.data_dir / sub).mkdir(parents=True, exist_ok=True)


@lru_cache
def get_settings() -> Settings:
    return Settings()
