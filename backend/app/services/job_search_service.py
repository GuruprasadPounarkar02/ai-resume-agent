"""Job discovery: plan queries from preferences, ask each source, store real results.

Flow for one search:

1. Build a plan per source from your preferences (roles × countries, company boards).
2. Respect rate limits: a query repeated within the source's minimum interval reuses the
   stored results, and no source gets more than its daily request cap.
3. Fetch from all sources in parallel. A failing source never stops the others; its error
   is reported in the search summary.
4. Normalise every listing (country, work mode, level, salary, visa mentions), keep the ones
   whose title matches your target roles, and store them. The same job from a second source
   is linked to the first one as a duplicate instead of being shown twice.
5. For company boards (Greenhouse, Lever) the response is the full list of open jobs, so
   previously seen jobs that are missing from it are marked closed.

Nothing is invented: every stored field comes from a source response.
"""

from __future__ import annotations

import logging
import time
import uuid
from collections import defaultdict
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

import httpx
from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from app.config import Settings
from app.errors import AppError
from app.models import Application, CoverLetter, Job, JobMatch, JobSearchRun, ResumeVersion
from app.repositories import job_repository, settings_repository
from app.repositories.job_repository import JobFilters
from app.schemas.job import (
    DuplicateListing,
    JobCheckOut,
    JobDetail,
    JobFacets,
    JobListOut,
    JobOut,
    JobSearchRequest,
    JobSourceOut,
    JobSourceSettings,
    JobSourcesOut,
    SearchResultOut,
    SourceRunOut,
)
from app.schemas.settings import JobPreferences
from app.services import application_service, match_service
from app.services import job_normalizer as norm
from app.services.job_sources import (
    SOURCE_IDS,
    CheckNotSupported,
    JobGone,
    JobSource,
    PlanContext,
    SourceError,
    SourceJob,
    SourceQuery,
)
from app.services.job_sources.base import USER_AGENT
from app.utils.security import safe_http_url
from app.utils.timeutil import as_utc, utcnow

logger = logging.getLogger("careerpilot.jobs")

SOURCES_KEY = "job_sources"
MAX_WORKERS = 6

ClientFactory = Callable[[], httpx.Client]


def make_client_factory(settings: Settings, transport: httpx.BaseTransport | None = None) -> ClientFactory:
    def factory() -> httpx.Client:
        return httpx.Client(
            timeout=settings.job_http_timeout_seconds,
            headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
            follow_redirects=True,
            transport=transport,
        )

    return factory


# ----------------------------------------------------------------------------- source settings


def load_source_settings(db: Session) -> JobSourceSettings:
    stored = settings_repository.get_value(db, SOURCES_KEY)
    return JobSourceSettings.model_validate(stored) if stored else JobSourceSettings()


def save_source_settings(db: Session, value: JobSourceSettings) -> None:
    unknown = set(value.enabled) - set(SOURCE_IDS)
    if unknown:
        raise AppError(
            f"Unknown job source: {', '.join(sorted(unknown))}.", code="unknown_source", status_code=422
        )
    settings_repository.set_value(db, SOURCES_KEY, value.model_dump())


def is_enabled(source_settings: JobSourceSettings, source_id: str) -> bool:
    return source_settings.enabled.get(source_id, True)


def sources_out(db: Session, sources: dict[str, JobSource]) -> JobSourcesOut:
    source_settings = load_source_settings(db)
    since = utcnow() - timedelta(hours=24)
    items: list[JobSourceOut] = []
    for source_id in SOURCE_IDS:
        source = sources[source_id]
        last = job_repository.last_request_for_source(db, source_id)
        items.append(
            JobSourceOut(
                id=source.id,
                name=source.name,
                description=source.description,
                homepage=source.homepage,
                terms_url=source.terms_url,
                attribution=source.attribution,
                coverage=source.coverage,
                requires_key=source.requires_key,
                key_env_vars=list(source.key_env_vars),
                key_configured=source.is_configured(),
                enabled=is_enabled(source_settings, source_id),
                can_check_single_job=source.can_check_single_job,
                daily_cap=source.daily_cap,
                min_interval_minutes=int(source.min_interval.total_seconds() // 60),
                requests_last_24h=job_repository.count_requests_since(db, source_id, since),
                last_request_at=as_utc(last.requested_at) if last else None,
            )
        )
    return JobSourcesOut(
        sources=items,
        greenhouse_boards=source_settings.greenhouse_boards,
        lever_sites=source_settings.lever_sites,
    )


# ----------------------------------------------------------------------------- normalisation


def normalised_fields(job: SourceJob) -> dict:
    """Columns for a Job row, computed deterministically from what the source said."""
    title = norm.clean_title(job.title)[:300] or job.title[:300]
    description = job.description
    country = norm.detect_country(job.location, job.country_hint)
    work_mode = norm.detect_work_mode(job.work_mode_hint, title, job.location, description)
    level, reason, years = norm.detect_level(title, description)
    salary = job.salary_text or norm.salary_text(
        job.salary_min, job.salary_max, job.salary_currency, job.salary_period, job.salary_is_estimate
    )
    return {
        "source": job.source,
        "source_job_id": job.source_job_id[:200],
        "source_board": job.source_board[:100],
        "title": title,
        "company": job.company[:200],
        "location": job.location[:300],
        "country": country,
        "work_mode": work_mode,
        "remote_scope": norm.remote_scope(job.location, country) if work_mode == "remote" else "",
        "employment_type": job.employment_type[:100],
        "experience_level": level,
        "level_reason": reason[:200],
        "years_required": years,
        "salary_min": int(job.salary_min) if job.salary_min else None,
        "salary_max": int(job.salary_max) if job.salary_max else None,
        "salary_currency": job.salary_currency[:10],
        "salary_period": job.salary_period[:20],
        "salary_text": salary[:200],
        "salary_is_estimate": job.salary_is_estimate,
        "description": description,
        "description_is_snippet": job.description_is_snippet,
        "tags": job.tags[:20],
        "visa_mentions": norm.visa_mentions(description),
        # Only http(s) links are kept, so a source can never inject a javascript: link.
        "apply_url": safe_http_url(job.apply_url),
        "source_url": safe_http_url(job.source_url),
        "posted_at": job.posted_at,
        "source_updated_at": job.source_updated_at,
        "closing_date": job.closing_date,
        "dedup_key": norm.dedup_key(job.company, title, job.location or country),
    }


def _apply(existing: Job, fields: dict) -> None:
    for key, value in fields.items():
        if key in ("description", "description_is_snippet", "visa_mentions") and (
            fields["description_is_snippet"] and not existing.description_is_snippet and existing.description
        ):
            continue  # keep the full description we already have over a search-result extract
        if key == "posted_at" and value is None:
            continue
        setattr(existing, key, value)


def upsert(db: Session, job: SourceJob, now: datetime) -> tuple[Job, bool]:
    """Insert or update one listing. Returns (row, created)."""
    fields = normalised_fields(job)
    existing = job_repository.get_by_source_id(db, job.source, fields["source_job_id"])
    if existing is not None:
        _apply(existing, fields)
        existing.last_seen_at = now
        if existing.status == "closed":
            existing.status = "active"
            existing.status_note = "Listed again by the source."
        return existing, False
    row = Job(
        **fields, first_seen_at=now, last_seen_at=now, status="active", status_note="", user_state="new"
    )
    canonical = job_repository.find_canonical(db, fields["dedup_key"], exclude_source=job.source)
    if canonical is not None:
        row.duplicate_of_id = canonical.id
        row.user_state = canonical.user_state
    db.add(row)
    db.flush()
    return row, True


def group_repeated_adverts(db: Session) -> int:
    """Show one advert posted several times on the same site as one job.

    Some employers and recruiters post the same advert separately for many towns, so a site
    returns it as many jobs with different ids. Listings from one source with the same company,
    the same title and the same description are grouped under the first one; the others are
    listed with it as "also advertised in … other locations". A copy you've already acted on
    (shortlisted, dismissed, tracked, or made a resume or letter for) is left as its own job.
    Returns how many copies were grouped."""
    groups: dict[tuple[str, str, str], list[Job]] = defaultdict(list)
    for job in db.scalars(select(Job).where(Job.duplicate_of_id.is_(None)).order_by(Job.id)):
        fingerprint = norm.advert_fingerprint(job.description)
        if fingerprint:
            company_and_title = job.dedup_key.rsplit("|", 1)[0]
            groups[(job.source, company_and_title, fingerprint)].append(job)
    repeated = [members for members in groups.values() if len(members) > 1]
    if not repeated:
        return 0
    acted_on = (
        set(db.scalars(select(Application.job_id).where(Application.job_id.is_not(None))))
        | set(db.scalars(select(ResumeVersion.job_id).where(ResumeVersion.job_id.is_not(None))))
        | set(db.scalars(select(CoverLetter.job_id).where(CoverLetter.job_id.is_not(None))))
    )

    def kept_apart(job: Job) -> bool:
        return job.user_state != "new" or job.id in acted_on

    grouped = 0
    for members in repeated:
        main = next((m for m in members if kept_apart(m)), members[0])
        for copy in members:
            if copy is main or kept_apart(copy):
                continue
            copy.duplicate_of_id = main.id
            # Listings from other sites that pointed at this copy now point at the main job.
            db.execute(
                update(Job)
                .where(Job.duplicate_of_id == copy.id)
                .values(duplicate_of_id=main.id)
                .execution_options(synchronize_session=False)
            )
            db.execute(delete(JobMatch).where(JobMatch.job_id == copy.id))
            grouped += 1
    if grouped:
        logger.info("job_adverts_grouped copies=%d", grouped)
    return grouped


# ----------------------------------------------------------------------------- search


@dataclass
class _SourcePlan:
    source: JobSource
    status: str = "ok"
    message: str = ""
    notes: list[str] = field(default_factory=list)
    to_run: list[SourceQuery] = field(default_factory=list)
    reused: list[tuple[SourceQuery, datetime]] = field(default_factory=list)
    capped: list[SourceQuery] = field(default_factory=list)


@dataclass
class _Outcome:
    query: SourceQuery
    jobs: list[SourceJob] = field(default_factory=list)
    status_code: int | None = None
    error: str | None = None
    at: datetime = field(default_factory=utcnow)


def _fetch(source: JobSource, query: SourceQuery, client_factory: ClientFactory) -> _Outcome:
    started = time.monotonic()
    outcome = _Outcome(query=query)
    try:
        with client_factory() as client:
            outcome.jobs = source.fetch(client, query)
        outcome.status_code = 200
    except SourceError as exc:
        outcome.error, outcome.status_code = exc.message, exc.status_code
    except JobGone:
        outcome.error, outcome.status_code = f"{source.name} couldn't find {query.label}.", 404
    except Exception:  # noqa: BLE001 - one bad response must not break the search
        logger.exception("job_source_failed source=%s", source.id)
        outcome.error = f"Something unexpected went wrong reading {source.name} results."
    logger.info(
        "job_source_fetch source=%s status=%s jobs=%d seconds=%.2f",
        source.id,
        outcome.status_code,
        len(outcome.jobs),
        time.monotonic() - started,
    )
    return outcome


def _plan_source(
    db: Session, source: JobSource, ctx: PlanContext, enabled: bool, now: datetime
) -> _SourcePlan:
    plan = _SourcePlan(source=source)
    if not enabled:
        plan.status = "disabled"
        plan.message = "Turned off in Settings → Job sources."
        return plan
    if not source.is_configured():
        plan.status = "not_configured"
        keys = " and ".join(source.key_env_vars)
        plan.message = f"Add {keys} to backend/.env and restart the backend to use {source.name}."
        return plan
    planned = source.plan(ctx)
    plan.notes = list(planned.notes)
    used = job_repository.count_requests_since(db, source.id, now - timedelta(hours=24))
    for query in planned.queries:
        last = job_repository.last_request(db, query.key)
        last_at = as_utc(last.requested_at) if last else None
        if last and last.status_code == 200 and last_at and now - last_at < source.min_interval:
            plan.reused.append((query, last_at))
            continue
        if used >= source.daily_cap:
            plan.capped.append(query)
            continue
        used += 1
        plan.to_run.append(query)
    if not planned.queries:
        plan.status = "skipped"
        plan.message = planned.notes[0] if planned.notes else "Nothing to search with your current settings."
        plan.notes = planned.notes[1:]
    return plan


def _cap_message(source: JobSource) -> str:
    return f"Reached today's limit of {source.daily_cap} requests to {source.name}. Try again tomorrow."


def _describe_reuse(plan: _SourcePlan) -> str:
    oldest = min(at for _, at in plan.reused)
    minutes = int(plan.source.min_interval.total_seconds() // 60)
    wait = f"{minutes // 60} hours" if minutes >= 120 else f"{minutes} minutes"
    return (
        f"Showing results fetched at {oldest:%H:%M} UTC. {plan.source.name} is asked again at most "
        f"every {wait} to respect its usage limits."
    )


def run_search(
    db: Session,
    sources: dict[str, JobSource],
    client_factory: ClientFactory,
    prefs: JobPreferences,
    request: JobSearchRequest,
) -> SearchResultOut:
    source_settings = load_source_settings(db)
    roles = request.roles if request.roles is not None else prefs.role_categories
    countries = request.countries if request.countries is not None else prefs.countries
    keywords = request.keywords if request.keywords is not None else prefs.keywords
    if request.sources is not None:
        unknown = set(request.sources) - set(SOURCE_IDS)
        if unknown:
            raise AppError(
                f"Unknown job source: {', '.join(sorted(unknown))}.", code="unknown_source", status_code=422
            )
    selected = [s for s in SOURCE_IDS if request.sources is None or s in request.sources]
    ctx = PlanContext(
        countries=countries,
        roles=roles,
        keywords=keywords,
        exclude_senior=request.exclude_senior,
        greenhouse_boards=source_settings.greenhouse_boards,
        lever_sites=source_settings.lever_sites,
    )
    matcher = norm.RoleMatcher.from_preferences(roles, keywords) if request.title_filter else None
    started = utcnow()
    run_id = uuid.uuid4().hex

    plans = [
        _plan_source(db, sources[sid], ctx, is_enabled(source_settings, sid), started) for sid in selected
    ]

    jobs_to_fetch = [(plan, query) for plan in plans for query in plan.to_run]
    outcomes: dict[str, list[_Outcome]] = {plan.source.id: [] for plan in plans}
    if jobs_to_fetch:
        with ThreadPoolExecutor(max_workers=min(MAX_WORKERS, len(jobs_to_fetch))) as pool:
            futures = [
                (plan.source.id, pool.submit(_fetch, plan.source, query, client_factory))
                for plan, query in jobs_to_fetch
            ]
            for source_id, future in futures:
                outcomes[source_id].append(future.result())

    results: list[SourceRunOut] = []
    now = utcnow()
    for plan in plans:
        result = _store_source(
            db, plan, outcomes[plan.source.id], matcher, request.exclude_senior, now, run_id
        )
        results.append(result)
    group_repeated_adverts(db)
    db.commit()
    finished = utcnow()
    logger.info(
        "job_search run=%s new=%d kept=%d",
        run_id,
        sum(r.new_count for r in results),
        sum(r.kept_count for r in results),
    )
    return SearchResultOut(
        run_id=run_id,
        started_at=started,
        finished_at=finished,
        roles=roles,
        countries=countries,
        sources=results,
        total_new=sum(r.new_count for r in results),
        total_kept=sum(r.kept_count for r in results),
    )


def _store_source(
    db: Session,
    plan: _SourcePlan,
    outcomes: list[_Outcome],
    matcher: norm.RoleMatcher | None,
    exclude_senior: bool,
    now: datetime,
    run_id: str,
) -> SourceRunOut:
    source = plan.source
    fetched = kept = new = updated = closed = 0
    seen: set[str] = set()
    errors: list[str] = []
    for outcome in outcomes:
        job_repository.record_request(db, source.id, outcome.query.key, outcome.status_code, outcome.at)
        if outcome.error:
            errors.append(outcome.error)
            continue
        fetched += len(outcome.jobs)
        for job in outcome.jobs:
            if job.source_job_id in seen:
                continue
            seen.add(job.source_job_id)
            if matcher is not None and not matcher.matches(job.title):
                continue
            level, _, _ = norm.detect_level(norm.clean_title(job.title), job.description)
            if exclude_senior and level in norm.SENIOR_LEVELS:
                continue
            _row, created = upsert(db, job, now)
            kept += 1
            if created:
                new += 1
            else:
                updated += 1
        if outcome.query.complete_listing:
            returned = {j.source_job_id for j in outcome.jobs}
            for row in job_repository.open_jobs_on_board(db, source.id, outcome.query.board):
                if row.source_job_id not in returned:
                    row.status = "closed"
                    row.status_note = f"No longer on the company's careers page (checked {now:%d %b %Y})."
                    closed += 1

    status, message = plan.status, plan.message
    if status == "ok":
        ran = len(plan.to_run)
        failed = len(errors)
        if ran and failed == ran:
            status = "error"
            message = errors[0]
        elif failed:
            status = "partial"
            message = f"{failed} of {ran} requests failed: {errors[0]}"
        elif not ran and plan.reused:
            status = "skipped"
            message = _describe_reuse(plan)
        elif not ran and plan.capped:
            status = "skipped"
            message = (
                f"Reached today's limit of {source.daily_cap} requests to {source.name}. Try again tomorrow."
            )
        else:
            message = (
                f"Found {fetched} listing{'s' if fetched != 1 else ''}, kept {kept} matching your roles."
            )
        notes = list(plan.notes)
        if ran and plan.reused:
            notes.append(_describe_reuse(plan))
        if plan.capped and ran:
            notes.append(
                f"Skipped {len(plan.capped)} queries: daily limit of {source.daily_cap} requests reached."
            )
    else:
        notes = list(plan.notes)

    queries = [q.label for q in plan.to_run] + [q.label for q, _ in plan.reused]
    db.add(
        JobSearchRun(
            run_id=run_id,
            source=source.id,
            status=status,
            message=message[:500],
            queries=queries,
            notes=notes,
            requests_made=len(outcomes),
            fetched_count=fetched,
            kept_count=kept,
            new_count=new,
            updated_count=updated,
            closed_count=closed,
            started_at=now,
            finished_at=utcnow(),
        )
    )
    return SourceRunOut(
        source=source.id,
        source_name=source.name,
        status=status,  # type: ignore[arg-type]
        message=message,
        notes=notes,
        queries=queries,
        requests_made=len(outcomes),
        fetched_count=fetched,
        kept_count=kept,
        new_count=new,
        updated_count=updated,
        closed_count=closed,
    )


def latest_search(db: Session, sources: dict[str, JobSource]) -> SearchResultOut | None:
    run_id = job_repository.latest_run_id(db)
    if not run_id:
        return None
    runs = job_repository.runs_for(db, run_id)
    items = [
        SourceRunOut(
            source=r.source,
            source_name=sources[r.source].name if r.source in sources else r.source,
            status=r.status,  # type: ignore[arg-type]
            message=r.message,
            notes=list(r.notes or []),
            queries=list(r.queries or []),
            requests_made=r.requests_made,
            fetched_count=r.fetched_count,
            kept_count=r.kept_count,
            new_count=r.new_count,
            updated_count=r.updated_count,
            closed_count=r.closed_count,
        )
        for r in runs
    ]
    return SearchResultOut(
        run_id=run_id,
        started_at=as_utc(runs[0].started_at),  # type: ignore[arg-type]
        finished_at=as_utc(max((r.finished_at or r.started_at) for r in runs)),  # type: ignore[arg-type]
        roles=[],
        countries=[],
        sources=items,
        total_new=sum(i.new_count for i in items),
        total_kept=sum(i.kept_count for i in items),
    )


# ----------------------------------------------------------------------------- reading jobs


def _effective_status(job: Job, today: date) -> tuple[str, str]:
    if job.status != "closed" and job.closing_date and job.closing_date < today:
        return "closed", f"The closing date ({job.closing_date:%d %b %Y}) has passed."
    return job.status, job.status_note


def to_out(job: Job, sources: dict[str, JobSource], duplicates: list[Job], today: date) -> JobOut:
    source = sources.get(job.source)
    status, note = _effective_status(job, today)
    return JobOut(
        id=job.id,
        source=job.source,
        source_name=source.name if source else job.source,
        attribution=source.attribution if source else job.source,
        title=job.title,
        company=job.company,
        location=job.location,
        country=job.country,
        work_mode=job.work_mode,
        remote_scope=job.remote_scope,
        employment_type=job.employment_type,
        experience_level=job.experience_level,  # type: ignore[arg-type]
        level_reason=job.level_reason,
        years_required=job.years_required,
        salary_text=job.salary_text,
        posted_at=as_utc(job.posted_at),
        first_seen_at=as_utc(job.first_seen_at),  # type: ignore[arg-type]
        last_seen_at=as_utc(job.last_seen_at),  # type: ignore[arg-type]
        last_checked_at=as_utc(job.last_checked_at),
        closing_date=job.closing_date,
        status=status,  # type: ignore[arg-type]
        status_note=note,
        apply_url=safe_http_url(job.apply_url),
        source_url=safe_http_url(job.source_url),
        user_state=job.user_state,  # type: ignore[arg-type]
        description_preview=norm.short(job.description.replace("•", " "), 280),
        has_visa_mention=bool(job.visa_mentions),
        also_listed_on=[
            DuplicateListing(
                id=d.id,
                source=d.source,
                source_name=sources[d.source].name if d.source in sources else d.source,
                source_url=safe_http_url(d.source_url),
                location=d.location,
            )
            for d in duplicates
        ],
    )


def to_detail(job: Job, sources: dict[str, JobSource], db: Session, today: date) -> JobDetail:
    duplicates = job_repository.duplicates_of(db, [job.id])
    base = to_out(job, sources, duplicates, today)
    base.application = application_service.refs_for_jobs(db, [job]).get(job.id)
    source = sources.get(job.source)
    return JobDetail(
        **base.model_dump(),
        description=job.description,
        description_is_snippet=job.description_is_snippet,
        tags=list(job.tags or []),
        visa_mentions=list(job.visa_mentions or []),
        salary_min=job.salary_min,
        salary_max=job.salary_max,
        salary_currency=job.salary_currency,
        salary_is_estimate=job.salary_is_estimate,
        source_updated_at=as_utc(job.source_updated_at),
        source_board=job.source_board,
        can_check=bool(source and source.can_check_single_job),
        duplicate_of_id=job.duplicate_of_id,
    )


def list_jobs(
    db: Session, sources: dict[str, JobSource], filters: JobFilters, limit: int, offset: int
) -> JobListOut:
    today = utcnow().date()
    has_profile = match_service.context(db) is not None
    if has_profile:
        match_service.ensure_scores(db)
    else:
        filters.min_score = None
        if filters.sort == "match":
            filters.sort = "posted"
    rows, total = job_repository.list_jobs(db, filters, today, limit, offset)
    dupes: dict[int, list[Job]] = {}
    for d in job_repository.duplicates_of(db, [r.id for r in rows]):
        dupes.setdefault(d.duplicate_of_id or 0, []).append(d)
    scores = match_service.summaries(db, [r.id for r in rows]) if has_profile else {}
    tracked = application_service.refs_for_jobs(db, rows)
    items = []
    for r in rows:
        item = to_out(r, sources, dupes.get(r.id, []), today)
        item.match = scores.get(r.id)
        item.application = tracked.get(r.id)
        items.append(item)
    return JobListOut(
        has_profile=has_profile,
        items=items,
        total=total,
        limit=limit,
        offset=offset,
        facets=JobFacets(**job_repository.facets(db, filters, today)),
    )


def get_job_or_404(db: Session, job_id: int) -> Job:
    job = job_repository.get(db, job_id)
    if job is None:
        raise AppError("That job isn't in your list.", code="job_not_found", status_code=404)
    return job


def set_user_state(db: Session, job: Job, state: str) -> None:
    job.user_state = state
    for duplicate in job_repository.duplicates_of(db, [job.id]):
        duplicate.user_state = state
    db.commit()


def check_job(
    db: Session, sources: dict[str, JobSource], client_factory: ClientFactory, job: Job
) -> JobCheckOut:
    """Ask the source whether a job is still open (only sources with a single-job endpoint)."""
    source = sources.get(job.source)
    today = utcnow().date()
    if source is None or not source.can_check_single_job:
        name = source.name if source else job.source
        return JobCheckOut(
            result="not_supported",
            message=f"{name} can't confirm a single job. Open the listing to check it is still open.",
            job=to_detail(job, sources, db, today),
        )
    if not source.is_configured():
        return JobCheckOut(
            result="error",
            message=f"Add {' and '.join(source.key_env_vars)} to backend/.env to check {source.name} jobs.",
            job=to_detail(job, sources, db, today),
        )
    now = utcnow()
    key = f"{source.id}:job:{job.source_job_id}"
    if job_repository.count_requests_since(db, source.id, now - timedelta(hours=24)) >= source.daily_cap:
        return JobCheckOut(
            result="error",
            message=_cap_message(source),
            job=to_detail(job, sources, db, today),
        )
    status_code: int | None = None
    try:
        with client_factory() as client:
            fresh = source.fetch_one(client, job.source_job_id, job.source_board)
        status_code = 200
        _apply(job, normalised_fields(fresh))
        job.status, job.status_note = "active", ""
        job.last_seen_at = now
        job.last_checked_at = now
        result, message = "open", f"{source.name} still lists this job."
    except JobGone:
        status_code = 404
        job.status = "closed"
        job.status_note = f"{source.name} no longer lists this job (checked {now:%d %b %Y})."
        job.last_checked_at = now
        result, message = "closed", job.status_note
    except CheckNotSupported:
        result, message = "not_supported", f"{source.name} can't confirm a single job."
    except SourceError as exc:
        status_code = exc.status_code
        result, message = "error", exc.message
    job_repository.record_request(db, source.id, key, status_code, now)
    db.commit()
    return JobCheckOut(result=result, message=message, job=to_detail(job, sources, db, today))  # type: ignore[arg-type]
