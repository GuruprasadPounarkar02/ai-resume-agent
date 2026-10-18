"""Shared types for job source adapters.

An adapter knows how to ask one job site for listings and how to turn its response into
``SourceJob`` objects. Adapters never touch the database and never invent data: every
field comes from the site's response, and anything the site doesn't say is left empty.
The search service handles planning, rate limits, storage and de-duplication.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any, ClassVar

import httpx

from app import __version__
from app.config import Settings

logger = logging.getLogger("careerpilot.jobs")

USER_AGENT = f"CareerPilot/{__version__} (local personal job search; single user)"


class SourceError(Exception):
    """A failure talking to a source, with a message that is safe to show the user."""

    def __init__(self, message: str, *, status_code: int | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


class JobGone(Exception):
    """The source says this job no longer exists (for example HTTP 404)."""


class CheckNotSupported(Exception):
    """The source has no way to look up a single job."""


@dataclass
class SourceJob:
    """One listing as reported by a source, before local normalisation."""

    source: str
    source_job_id: str
    title: str
    company: str = ""
    location: str = ""
    source_board: str = ""
    country_hint: str = ""  # ISO code or country name from the source, if it gives one
    work_mode_hint: str = ""  # the source's own remote/hybrid/onsite field, if any
    employment_type: str = ""
    salary_min: float | None = None
    salary_max: float | None = None
    salary_currency: str = ""
    salary_period: str = ""
    salary_text: str = ""
    salary_is_estimate: bool = False
    description: str = ""  # plain text
    description_is_snippet: bool = False
    tags: list[str] = field(default_factory=list)
    apply_url: str = ""
    source_url: str = ""
    posted_at: datetime | None = None
    source_updated_at: datetime | None = None
    closing_date: date | None = None


@dataclass
class SourceQuery:
    """One request the adapter will make."""

    key: str  # stable identifier for rate limiting, e.g. "adzuna:gb:python developer"
    label: str  # shown to the user, e.g. "“Python Developer” in United Kingdom"
    params: dict[str, Any] = field(default_factory=dict)
    # True when the response is the complete list for this board, so jobs missing from it
    # can be marked closed.
    complete_listing: bool = False
    board: str = ""


@dataclass
class QueryOutcome:
    query: SourceQuery
    jobs: list[SourceJob] = field(default_factory=list)
    status_code: int | None = None
    error: str | None = None


@dataclass
class PlanContext:
    countries: list[str]
    roles: list[str]
    keywords: list[str]
    exclude_senior: bool
    greenhouse_boards: list[str]
    lever_sites: list[str]


@dataclass
class Plan:
    queries: list[SourceQuery]
    notes: list[str] = field(default_factory=list)


ClientFactory = Callable[[], httpx.Client]


class JobSource:
    """Base class for adapters. Subclasses set the class attributes and implement
    ``plan`` and ``fetch`` (and ``fetch_one`` when the site can look up one job)."""

    id: ClassVar[str]
    name: ClassVar[str]
    description: ClassVar[str]
    homepage: ClassVar[str]
    terms_url: ClassVar[str] = ""
    attribution: ClassVar[str] = ""
    key_env_vars: ClassVar[tuple[str, ...]] = ()
    coverage: ClassVar[str] = ""
    # Rate limiting: wait at least this long before repeating the same query, and never
    # make more than ``daily_cap`` requests in 24 hours.
    min_interval: ClassVar[timedelta] = timedelta(hours=1)
    daily_cap: ClassVar[int] = 100
    max_queries_per_search: ClassVar[int] = 10
    can_check_single_job: ClassVar[bool] = False

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    # -- configuration
    @property
    def requires_key(self) -> bool:
        return bool(self.key_env_vars)

    def is_configured(self) -> bool:
        return True

    # -- work
    def plan(self, ctx: PlanContext) -> Plan:  # pragma: no cover - abstract
        raise NotImplementedError

    def fetch(self, client: httpx.Client, query: SourceQuery) -> list[SourceJob]:  # pragma: no cover
        raise NotImplementedError

    def fetch_one(self, client: httpx.Client, source_job_id: str, board: str) -> SourceJob:
        raise CheckNotSupported

    # -- helpers
    def get_json(self, client: httpx.Client, url: str, **kwargs: Any) -> Any:
        """GET a JSON document, turning every failure into a SourceError with a plain message."""
        try:
            response = client.get(url, **kwargs)
        except httpx.TimeoutException as exc:
            raise SourceError(f"{self.name} did not answer in time.") from exc
        except httpx.HTTPError as exc:
            raise SourceError(f"Could not reach {self.name}. Check your internet connection.") from exc
        if response.status_code == 404:
            raise JobGone()
        if response.status_code in (401, 403):
            hint = f" Check {' and '.join(self.key_env_vars)} in backend/.env." if self.key_env_vars else ""
            raise SourceError(
                f"{self.name} refused the request (HTTP {response.status_code}).{hint}",
                status_code=response.status_code,
            )
        if response.status_code == 429:
            raise SourceError(
                f"{self.name} says too many requests were made. Try again later.",
                status_code=429,
            )
        if response.status_code >= 400:
            raise SourceError(
                f"{self.name} returned an error (HTTP {response.status_code}).",
                status_code=response.status_code,
            )
        try:
            return response.json()
        except ValueError as exc:
            raise SourceError(f"{self.name} sent a response that isn't valid JSON.") from exc


def text_or_empty(value: Any) -> str:
    return " ".join(str(value).split()) if value not in (None, "") else ""


def number_or_none(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if number > 0 else None
