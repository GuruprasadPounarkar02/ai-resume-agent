from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Boolean, DateTime, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.models.app_setting import utcnow


class Resume(Base):
    """An uploaded resume file. The original file is stored once and never modified;
    every upload is a separate record."""

    __tablename__ = "resumes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    # Sanitised name shown to the user. The file on disk uses ``stored_filename``.
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    stored_filename: Mapped[str] = mapped_column(String(100), nullable=False, unique=True)
    file_type: Mapped[str] = mapped_column(String(10), nullable=False)  # "pdf" | "docx"
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    page_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    extracted_text: Mapped[str] = mapped_column(Text, nullable=False)

    # not_started | parsed | partial | failed
    parse_status: Mapped[str] = mapped_column(String(20), nullable=False, default="not_started")
    parse_error: Mapped[str | None] = mapped_column(String(500), nullable=True)
    parsed_profile: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    parsed_model: Mapped[str | None] = mapped_column(String(200), nullable=True)
    parsed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    is_master: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
