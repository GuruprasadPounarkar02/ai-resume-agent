from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, DateTime, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.models.app_setting import utcnow


class ResumeVersion(Base):
    """A resume tailored to one job. The master resume and profile are never modified.

    ``profile_snapshot`` is the profile as it was when the version was made, so the version
    stays reproducible; the document is assembled from it plus the accepted ``changes``.
    """

    __tablename__ = "resume_versions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    job_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("jobs.id", ondelete="SET NULL"), index=True
    )
    resume_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("resumes.id", ondelete="SET NULL"))
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    job_title: Mapped[str] = mapped_column(String(300), nullable=False, default="")
    company: Mapped[str] = mapped_column(String(200), nullable=False, default="")

    # draft | approved
    status: Mapped[str] = mapped_column(String(10), nullable=False, default="draft")
    # complete | partial (the model wasn't available for some or all wording)
    generation: Mapped[str] = mapped_column(String(10), nullable=False, default="complete")
    generation_note: Mapped[str] = mapped_column(String(1000), nullable=False, default="")
    model: Mapped[str | None] = mapped_column(String(200), nullable=True)

    profile_snapshot: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    profile_updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    master_section_order: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    match_snapshot: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    changes: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    omissions: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)

    docx_filename: Mapped[str | None] = mapped_column(String(100), nullable=True)
    docx_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
