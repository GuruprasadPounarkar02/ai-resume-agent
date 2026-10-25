from __future__ import annotations

import re
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.schemas.application import ApplicationRef
from app.schemas.match import MatchSummary

UserState = Literal["new", "shortlisted", "dismissed"]
ExperienceLevel = Literal["internship", "graduate", "entry_level", "junior", "mid", "senior", "unknown"]
RunStatus = Literal["ok", "partial", "error", "skipped", "not_configured", "disabled"]

_TOKEN = re.compile(r"^[a-z0-9][a-z0-9._-]{0,99}$")
_BOARD_URL = re.compile(
    r"^(?:https?://)?(?:boards|job-boards)(?:\.eu)?\.greenhouse\.io/(?:embed/job_board\?for=)?([^/?#]+)",
    re.IGNORECASE,
)
_LEVER_URL = re.compile(r"^(?:https?://)?jobs(?:\.eu)?\.lever\.co/([^/?#]+)", re.IGNORECASE)


def _board_names(values: list[str], url_pattern: re.Pattern[str], kind: str) -> list[str]:
    """Accept board names or careers-page links and keep just the board name."""
    names: list[str] = []
    for raw in values:
        value = raw.strip()
        if not value:
            continue
        match = url_pattern.match(value)
        name = (match.group(1) if match else value).strip().lower()
        if not _TOKEN.match(name):
            raise ValueError(
                f"“{value[:60]}” isn't a valid {kind} name. Use the part of the careers page "
                "address after the domain, such as “acme”."
            )
        if name not in names:
            names.append(name)
    return names


class JobSourceSettings(BaseModel):
    """User-editable job source settings (stored in app_settings; no secrets)."""

    enabled: dict[str, bool] = Field(default_factory=dict)
    greenhouse_boards: list[str] = Field(default_factory=list, max_length=30)
    lever_sites: list[str] = Field(default_factory=list, max_length=30)

    @field_validator("greenhouse_boards")
    @classmethod
    def _greenhouse(cls, value: list[str]) -> list[str]:
        return _board_names(value, _BOARD_URL, "Greenhouse board")

    @field_validator("lever_sites")
    @classmethod
    def _lever(cls, value: list[str]) -> list[str]:
        return _board_names(value, _LEVER_URL, "Lever site")


class JobSourceOut(BaseModel):
    id: str
    name: str
    description: str
    homepage: str
    terms_url: str
    attribution: str
    coverage: str
    requires_key: bool
    key_env_vars: list[str]
    key_configured: bool
    enabled: bool
    can_check_single_job: bool
    daily_cap: int
    min_interval_minutes: int
    requests_last_24h: int
    last_request_at: datetime | None


class JobSourcesOut(BaseModel):
    sources: list[JobSourceOut]
    greenhouse_boards: list[str]
    lever_sites: list[str]


class DuplicateListing(BaseModel):
    id: int
    source: str
    source_name: str
    source_url: str
    # Where this copy is advertised; differs from the main job when one advert is posted for several towns.
    location: str = ""


class JobOut(BaseModel):
    id: int
    source: str
    source_name: str
    attribution: str
    title: str
    company: str
    location: str
    country: str
    work_mode: str
    remote_scope: str
    employment_type: str
    experience_level: ExperienceLevel
    level_reason: str
    years_required: int | None
    salary_text: str
    posted_at: datetime | None
    first_seen_at: datetime
    last_seen_at: datetime
    last_checked_at: datetime | None
    closing_date: date | None
    status: Literal["active", "closed", "unknown"]
    status_note: str
    apply_url: str
    source_url: str
    user_state: UserState
    description_preview: str
    has_visa_mention: bool
    also_listed_on: list[DuplicateListing] = Field(default_factory=list)
    # None when there's no profile to match against yet.
    match: MatchSummary | None = None
    # Set when you're tracking an application for this job (kept separate from user_state).
    application: ApplicationRef | None = None


class JobDetail(JobOut):
    description: str
    description_is_snippet: bool
    tags: list[str]
    visa_mentions: list[str]
    salary_min: int | None
    salary_max: int | None
    salary_currency: str
    salary_is_estimate: bool
    source_updated_at: datetime | None
    source_board: str
    can_check: bool
    duplicate_of_id: int | None


class JobFacets(BaseModel):
    countries: dict[str, int]
    sources: dict[str, int]
    levels: dict[str, int]
    work_modes: dict[str, int]


class JobListOut(BaseModel):
    items: list[JobOut]
    # False until a profile exists; the UI then explains that scores need a profile.
    has_profile: bool = False
    total: int
    limit: int
    offset: int
    facets: JobFacets


class JobSearchRequest(BaseModel):
    """Optional overrides; anything left out comes from your saved job preferences."""

    sources: list[str] | None = None
    roles: list[str] | None = Field(default=None, max_length=30)
    countries: list[str] | None = Field(default=None, max_length=30)
    keywords: list[str] | None = Field(default=None, max_length=50)
    exclude_senior: bool = True
    title_filter: bool = True


class SourceRunOut(BaseModel):
    source: str
    source_name: str
    status: RunStatus
    message: str
    notes: list[str]
    queries: list[str]
    requests_made: int
    fetched_count: int
    kept_count: int
    new_count: int
    updated_count: int
    closed_count: int


class SearchResultOut(BaseModel):
    run_id: str
    started_at: datetime
    finished_at: datetime
    roles: list[str]
    countries: list[str]
    sources: list[SourceRunOut]
    total_new: int
    total_kept: int


class JobStateUpdate(BaseModel):
    user_state: UserState


class JobCheckOut(BaseModel):
    result: Literal["open", "closed", "not_supported", "error"]
    message: str
    job: JobDetail
