from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, DateTime, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.models.app_setting import utcnow


class PrepRun(Base):
    """One press of "Prepare applications": the settings used and how far it got.

    The jobs to prepare are chosen when the run starts and stored as items, so the list
    doesn't change while it runs, and a stopped run can be continued later.
    """

    __tablename__ = "prep_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    # running | stopping | stopped | completed | failed
    status: Mapped[str] = mapped_column(String(10), nullable=False, index=True)
    criteria: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    message: Mapped[str] = mapped_column(String(500), nullable=False, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    items: Mapped[list[PrepItem]] = relationship(
        back_populates="run", cascade="all, delete-orphan", order_by="PrepItem.position", passive_deletes=True
    )


class PrepItem(Base):
    """One job in a run."""

    __tablename__ = "prep_items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    run_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("prep_runs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    job_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("jobs.id", ondelete="SET NULL"), nullable=True
    )
    job_title: Mapped[str] = mapped_column(String(300), nullable=False, default="")
    company: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    match_score: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # pending | working | done | skipped | failed
    status: Mapped[str] = mapped_column(String(10), nullable=False, default="pending")
    step: Mapped[str] = mapped_column(String(100), nullable=False, default="")
    message: Mapped[str] = mapped_column(String(500), nullable=False, default="")
    application_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("applications.id", ondelete="SET NULL"), nullable=True
    )
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    run: Mapped[PrepRun] = relationship(back_populates="items")
