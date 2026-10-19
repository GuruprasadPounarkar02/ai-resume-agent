from __future__ import annotations

from datetime import date, datetime
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.models.app_setting import utcnow


class Job(Base):
    """A job listing retrieved from a real job source.

    Rows are only ever created from a source's API response — never invented. Each row keeps
    where it came from (``source`` + ``source_job_id``), the link to the original listing and
    when it was first and last seen, so the user can judge how fresh it is.
    """

    __tablename__ = "jobs"
    __table_args__ = (UniqueConstraint("source", "source_job_id", name="uq_jobs_source_job"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    source: Mapped[str] = mapped_column(String(30), nullable=False, index=True)
    source_job_id: Mapped[str] = mapped_column(String(200), nullable=False)
    # Company board token (Greenhouse) or site name (Lever) the job came from, if any.
    source_board: Mapped[str] = mapped_column(String(100), nullable=False, default="")

    title: Mapped[str] = mapped_column(String(300), nullable=False)
    company: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    location: Mapped[str] = mapped_column(String(300), nullable=False, default="")
    country: Mapped[str] = mapped_column(String(60), nullable=False, default="", index=True)
    # remote | hybrid | onsite | "" (not stated)
    work_mode: Mapped[str] = mapped_column(String(10), nullable=False, default="")
    # europe | worldwide | other | "" — only for remote jobs whose region is stated
    remote_scope: Mapped[str] = mapped_column(String(20), nullable=False, default="")
    employment_type: Mapped[str] = mapped_column(String(100), nullable=False, default="")
    # internship | graduate | entry_level | junior | mid | senior | unknown
    experience_level: Mapped[str] = mapped_column(String(20), nullable=False, default="unknown")
    level_reason: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    years_required: Mapped[int | None] = mapped_column(Integer, nullable=True)

    salary_min: Mapped[int | None] = mapped_column(Integer, nullable=True)
    salary_max: Mapped[int | None] = mapped_column(Integer, nullable=True)
    salary_currency: Mapped[str] = mapped_column(String(10), nullable=False, default="")
    salary_period: Mapped[str] = mapped_column(String(20), nullable=False, default="")
    salary_text: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    salary_is_estimate: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    # True when the source only gives an extract (Adzuna, Reed search results).
    description_is_snippet: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    tags: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    # Sentence(s) from the listing that mention visas or sponsorship, quoted verbatim.
    visa_mentions: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)

    apply_url: Mapped[str] = mapped_column(String(1000), nullable=False, default="")
    source_url: Mapped[str] = mapped_column(String(1000), nullable=False, default="")

    posted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    source_updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    closing_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    last_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # active | closed | unknown
    status: Mapped[str] = mapped_column(String(10), nullable=False, default="active")
    status_note: Mapped[str] = mapped_column(String(300), nullable=False, default="")

    dedup_key: Mapped[str] = mapped_column(String(400), nullable=False, index=True)
    duplicate_of_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("jobs.id", ondelete="SET NULL"), nullable=True, index=True
    )
    # What the listing asks for (JobRequirements), and a hash of the description it was read from.
    requirements: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    requirements_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    # new | shortlisted | dismissed — set by the user
    user_state: Mapped[str] = mapped_column(String(15), nullable=False, default="new")


class JobSearchRun(Base):
    """One source's part of a search: what was asked, what came back, and any error."""

    __tablename__ = "job_search_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    run_id: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    source: Mapped[str] = mapped_column(String(30), nullable=False)
    # ok | partial | error | skipped | not_configured | disabled
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    message: Mapped[str] = mapped_column(String(500), nullable=False, default="")
    queries: Mapped[list[Any]] = mapped_column(JSON, nullable=False, default=list)
    notes: Mapped[list[Any]] = mapped_column(JSON, nullable=False, default=list)
    requests_made: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    fetched_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    kept_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    new_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    updated_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    closed_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class JobSourceRequest(Base):
    """Every HTTP request made to a job source, used to respect each source's rate limits."""

    __tablename__ = "job_source_requests"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    source: Mapped[str] = mapped_column(String(30), nullable=False, index=True)
    query_key: Mapped[str] = mapped_column(String(300), nullable=False, index=True)
    status_code: Mapped[int | None] = mapped_column(Integer, nullable=True)
    requested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
