from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.models.app_setting import utcnow


class CoverLetter(Base):
    """A cover letter drafted for one job. Never sent anywhere by CareerPilot.

    ``source_text`` is the resume/profile text the letter was checked against when it was
    created, so later edits are checked against the same evidence.
    """

    __tablename__ = "cover_letters"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    job_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("jobs.id", ondelete="SET NULL"), index=True
    )
    resume_version_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("resume_versions.id", ondelete="SET NULL"), nullable=True
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    job_title: Mapped[str] = mapped_column(String(300), nullable=False, default="")
    company: Mapped[str] = mapped_column(String(200), nullable=False, default="")

    status: Mapped[str] = mapped_column(String(10), nullable=False, default="draft")  # draft | approved
    method: Mapped[str] = mapped_column(String(10), nullable=False, default="ai")  # ai | template
    model: Mapped[str | None] = mapped_column(String(200), nullable=True)
    generation_note: Mapped[str] = mapped_column(String(1000), nullable=False, default="")

    greeting: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    body: Mapped[str] = mapped_column(Text, nullable=False, default="")
    closing: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    signature: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    generated_body: Mapped[str] = mapped_column(Text, nullable=False, default="")
    removed: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)

    contact: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    source_text: Mapped[str] = mapped_column(Text, nullable=False, default="")
    listing_text: Mapped[str] = mapped_column(Text, nullable=False, default="")
    candidate_skills: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    required_skills: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    allowed_names: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    # Extra skill names to look for (your profile's and the listing's), on top of the built-in list.
    vocabulary: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    education_rank: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    docx_filename: Mapped[str | None] = mapped_column(String(100), nullable=True)
    docx_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
