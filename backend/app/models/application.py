from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import CheckConstraint, Date, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.models.app_setting import utcnow


class Application(Base):
    """One job you are tracking, and how far you have got with it.

    Separate from job discovery: a job's "new / shortlisted / dismissed" state stays on the job,
    and nothing here is changed by searching. Every status change is made by you. The job's
    title, company, location and link are copied here so the record survives if the job row
    goes away, and so jobs found outside CareerPilot can be tracked too (``job_id`` empty).
    """

    __tablename__ = "applications"
    __table_args__ = (
        UniqueConstraint("job_id", name="uq_applications_job_id"),
        CheckConstraint(
            "status IN ('discovered','shortlisted','resume_generated','ready_to_review','applied',"
            "'assessment','interview','offer','rejected','withdrawn')",
            name="ck_applications_status",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    # One application per job (SQLite allows several NULLs, for jobs found elsewhere).
    job_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("jobs.id", ondelete="SET NULL"), nullable=True
    )
    job_title: Mapped[str] = mapped_column(String(300), nullable=False)
    company: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    location: Mapped[str] = mapped_column(String(300), nullable=False, default="")
    apply_url: Mapped[str] = mapped_column(String(1000), nullable=False, default="")
    # Normalised company + title + location, used to stop the same manual entry being added twice.
    dedup_key: Mapped[str] = mapped_column(String(800), nullable=False, index=True)

    # discovered | shortlisted | resume_generated | ready_to_review | applied | assessment |
    # interview | offer | rejected | withdrawn
    status: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    applied_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    deadline: Mapped[date | None] = mapped_column(Date, nullable=True)
    # Local wall-clock time, as entered.
    interview_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=False), nullable=True)
    follow_up_on: Mapped[date | None] = mapped_column(Date, nullable=True, index=True)
    notes: Mapped[str] = mapped_column(Text, nullable=False, default="")

    resume_version_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("resume_versions.id", ondelete="SET NULL"), nullable=True
    )
    cover_letter_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("cover_letters.id", ondelete="SET NULL"), nullable=True
    )
    # Which resume to send: "original" (your uploaded master resume, unchanged) or "tailored"
    # (the linked tailored resume version, once approved).
    resume_choice: Mapped[str] = mapped_column(String(10), nullable=False, default="original")
    # Set when the application was prepared by a "Prepare applications" run.
    prep_run_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("prep_runs.id", ondelete="SET NULL"), nullable=True
    )

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )

    events: Mapped[list[ApplicationEvent]] = relationship(
        back_populates="application",
        cascade="all, delete-orphan",
        order_by="ApplicationEvent.id",
        passive_deletes=True,
    )


class ApplicationEvent(Base):
    """A change you made to an application: when it was added, status moves, date and link changes."""

    __tablename__ = "application_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    application_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("applications.id", ondelete="CASCADE"), nullable=False, index=True
    )
    # created | status | details
    kind: Mapped[str] = mapped_column(String(10), nullable=False)
    from_status: Mapped[str | None] = mapped_column(String(20), nullable=True)
    to_status: Mapped[str | None] = mapped_column(String(20), nullable=True)
    message: Mapped[str] = mapped_column(String(300), nullable=False, default="")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False, index=True
    )

    application: Mapped[Application] = relationship(back_populates="events")
