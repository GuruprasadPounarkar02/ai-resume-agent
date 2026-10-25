from __future__ import annotations

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator

ApplicationStatus = Literal[
    "discovered",
    "shortlisted",
    "resume_generated",
    "ready_to_review",
    "applied",
    "assessment",
    "interview",
    "offer",
    "rejected",
    "withdrawn",
]
STATUSES: tuple[str, ...] = ApplicationStatus.__args__  # type: ignore[attr-defined]
STATUS_LABELS = {
    "discovered": "Discovered",
    "shortlisted": "Shortlisted",
    "resume_generated": "Resume generated",
    "ready_to_review": "Ready to review",
    "applied": "Applied",
    "assessment": "Assessment",
    "interview": "Interview",
    "offer": "Offer",
    "rejected": "Rejected",
    "withdrawn": "Withdrawn",
}
# Before you apply.
PREPARING = ("discovered", "shortlisted", "resume_generated", "ready_to_review")
# Saying one of these means you have applied, so it needs your confirmation.
SUBMITTED = ("applied", "assessment", "interview", "offer")
CLOSED = ("offer", "rejected", "withdrawn")

# "original": your uploaded master resume, unchanged. "tailored": the linked tailored resume, once approved.
ResumeChoice = Literal["original", "tailored"]

ApplicationSort = Literal[
    "updated", "created", "deadline", "follow_up", "applied", "interview", "company", "status"
]


def _clean_url(value: str) -> str:
    value = value.strip()
    if value and not value.lower().startswith(("https://", "http://")):
        raise ValueError("Use a full link starting with https://.")
    return value


class _Fields(BaseModel):
    applied_on: date | None = None
    deadline: date | None = None
    interview_at: datetime | None = None
    follow_up_on: date | None = None
    notes: str = Field(default="", max_length=10000)
    resume_version_id: int | None = None
    cover_letter_id: int | None = None

    @field_validator("interview_at")
    @classmethod
    def _local_time(cls, value: datetime | None) -> datetime | None:
        # Interview times are kept as the local time you entered.
        return value.replace(tzinfo=None, second=0, microsecond=0) if value else None


class ApplicationCreate(_Fields):
    """Track a job from your list (``job_id``), or one you found elsewhere (title and company)."""

    job_id: int | None = None
    job_title: str = Field(default="", max_length=300)
    company: str = Field(default="", max_length=200)
    location: str = Field(default="", max_length=300)
    apply_url: str = Field(default="", max_length=1000)
    status: ApplicationStatus = "shortlisted"
    # Required for applied / assessment / interview / offer: CareerPilot never assumes you applied.
    confirm_applied: bool = False
    # Link the latest approved tailored resume and cover letter for the job, when no ids are given.
    link_latest: bool = True
    # Default: "tailored" when a tailored resume ends up linked, otherwise "original".
    resume_choice: ResumeChoice | None = None

    _url = field_validator("apply_url")(_clean_url)


class ApplicationUpdate(BaseModel):
    """Only the fields you send are changed. Send ``null`` to clear a date or link."""

    status: ApplicationStatus | None = None
    confirm_applied: bool = False
    applied_on: date | None = None
    deadline: date | None = None
    interview_at: datetime | None = None
    follow_up_on: date | None = None
    notes: str | None = Field(default=None, max_length=10000)
    resume_version_id: int | None = None
    cover_letter_id: int | None = None
    resume_choice: ResumeChoice | None = None
    job_title: str | None = Field(default=None, max_length=300)
    company: str | None = Field(default=None, max_length=200)
    location: str | None = Field(default=None, max_length=300)
    apply_url: str | None = Field(default=None, max_length=1000)

    @field_validator("apply_url")
    @classmethod
    def _url(cls, value: str | None) -> str | None:
        return _clean_url(value) if value is not None else None

    @field_validator("interview_at")
    @classmethod
    def _local_time(cls, value: datetime | None) -> datetime | None:
        return value.replace(tzinfo=None, second=0, microsecond=0) if value else None


class DocumentRef(BaseModel):
    id: int
    version: int
    status: Literal["draft", "approved"]


class Readiness(BaseModel):
    """Whether everything you've chosen to send is approved, so the form can be filled."""

    # needs_review: something to approve or add; ready: can be opened and filled;
    # applied: you've applied; closed: rejected or withdrawn
    state: Literal["needs_review", "ready", "applied", "closed"]
    resume: Literal["ready", "draft", "missing"]
    letter: Literal["ready", "draft", "none"]
    todo: list[str]


class ApplicationSuggestion(BaseModel):
    """A status move CareerPilot thinks fits. Never applied without you choosing it."""

    status: ApplicationStatus
    reason: str


class ApplicationEventOut(BaseModel):
    id: int
    kind: Literal["created", "status", "details"]
    from_status: ApplicationStatus | None
    to_status: ApplicationStatus | None
    message: str
    created_at: datetime


class ApplicationOut(BaseModel):
    id: int
    job_id: int | None
    job_title: str
    company: str
    location: str
    apply_url: str
    status: ApplicationStatus
    status_label: str
    applied_on: date | None
    deadline: date | None
    interview_at: datetime | None
    follow_up_on: date | None
    notes: str
    resume_version: DocumentRef | None
    cover_letter: DocumentRef | None
    resume_choice: ResumeChoice
    readiness: Readiness
    prep_run_id: int | None
    # active | closed | unknown, from the job listing; None when not linked to a job in your list.
    job_status: str | None
    match_score: int | None
    follow_up_due: bool
    deadline_soon: bool
    deadline_passed: bool
    created_at: datetime
    updated_at: datetime


class ApplicationDetail(ApplicationOut):
    events: list[ApplicationEventOut]
    suggestion: ApplicationSuggestion | None
    # Tailored resumes and cover letters made for this job, to link.
    resume_versions: list[DocumentRef]
    cover_letters: list[DocumentRef]


class ApplicationList(BaseModel):
    items: list[ApplicationOut]
    total: int
    # Counts per status for everything you track (ignores the filters), for the filter chips.
    counts: dict[str, int]


class ApplicationRef(BaseModel):
    """Shown on a job: whether you're tracking it, and where it stands."""

    id: int
    status: ApplicationStatus
    status_label: str


# ----------------------------------------------------------------------------- dashboard


class DashboardJobs(BaseModel):
    total: int
    new_this_week: int
    shortlisted: int


class DashboardApplications(BaseModel):
    tracked: int
    by_status: dict[str, int]
    submitted: int
    interviews: int
    offers: int
    active: int


class UpcomingItem(BaseModel):
    application_id: int
    job_title: str
    company: str
    kind: Literal["deadline", "follow_up", "interview"]
    date: date
    time: str | None = None
    overdue: bool


class ActivityItem(BaseModel):
    kind: Literal["application", "search", "resume", "letter"]
    at: datetime
    text: str
    link: str | None = None


class DashboardQueue(BaseModel):
    needs_review: int
    ready: int
    # The latest "Prepare applications" run, if any.
    run_status: str | None = None
    run_done: int = 0
    run_total: int = 0


class DashboardOut(BaseModel):
    has_profile: bool
    jobs: DashboardJobs
    applications: DashboardApplications
    queue: DashboardQueue
    upcoming: list[UpcomingItem]
    activity: list[ActivityItem]
