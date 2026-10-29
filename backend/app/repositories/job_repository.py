from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date, datetime

from sqlalchemy import Select, and_, func, or_, select, update
from sqlalchemy.orm import Session

from app.models import Job, JobMatch, JobSearchRun, JobSourceRequest


@dataclass
class JobFilters:
    q: str = ""
    countries: list[str] = field(default_factory=list)
    levels: list[str] = field(default_factory=list)
    work_modes: list[str] = field(default_factory=list)
    sources: list[str] = field(default_factory=list)
    state: str = "active"  # active (new + shortlisted) | new | shortlisted | dismissed | all
    include_closed: bool = False
    posted_after: datetime | None = None
    found_after: datetime | None = None
    sort: str = "posted"  # posted | found | match
    min_score: int | None = None
    # Titles containing any of these words or phrases (used by the AI agent's find_jobs).
    title_any: list[str] = field(default_factory=list)
    company: str = ""
    location: str = ""


def _country_clause(countries: list[str]):
    clauses = []
    named = [c for c in countries if not c.lower().startswith("remote")]
    if named:
        clauses.append(Job.country.in_(named))
    for c in countries:
        lowered = c.lower()
        if lowered.startswith("remote"):
            if "europe" in lowered:
                clauses.append(and_(Job.work_mode == "remote", Job.remote_scope.in_(["europe", "worldwide"])))
            else:
                clauses.append(Job.work_mode == "remote")
    return or_(*clauses)


def _filtered(filters: JobFilters, today: date, *, skip: str = "") -> Select:
    stmt = select(Job).where(Job.duplicate_of_id.is_(None))
    if filters.q.strip():
        like = f"%{filters.q.strip()}%"
        stmt = stmt.where(or_(Job.title.ilike(like), Job.company.ilike(like), Job.location.ilike(like)))
    if filters.company.strip():
        stmt = stmt.where(Job.company.ilike(f"%{filters.company.strip()}%"))
    if filters.location.strip():
        stmt = stmt.where(Job.location.ilike(f"%{filters.location.strip()}%"))
    words = [w.strip() for w in filters.title_any if w.strip()]
    if words:
        stmt = stmt.where(or_(*(Job.title.ilike(f"%{w}%") for w in words)))
    if filters.countries and skip != "countries":
        stmt = stmt.where(_country_clause(filters.countries))
    if filters.levels and skip != "levels":
        stmt = stmt.where(Job.experience_level.in_(filters.levels))
    if filters.work_modes and skip != "work_modes":
        stmt = stmt.where(Job.work_mode.in_(filters.work_modes))
    if filters.sources and skip != "sources":
        stmt = stmt.where(Job.source.in_(filters.sources))
    if filters.state == "active":
        stmt = stmt.where(Job.user_state.in_(["new", "shortlisted"]))
    elif filters.state in ("new", "shortlisted", "dismissed"):
        stmt = stmt.where(Job.user_state == filters.state)
    if not filters.include_closed:
        stmt = stmt.where(Job.status != "closed").where(
            or_(Job.closing_date.is_(None), Job.closing_date >= today)
        )
    if filters.posted_after:
        stmt = stmt.where(
            or_(
                Job.posted_at >= filters.posted_after,
                and_(Job.posted_at.is_(None), Job.first_seen_at >= filters.posted_after),
            )
        )
    if filters.found_after:
        stmt = stmt.where(Job.first_seen_at >= filters.found_after)
    if filters.min_score is not None:
        stmt = stmt.where(
            Job.id.in_(select(JobMatch.job_id).where(JobMatch.overall_score >= filters.min_score))
        )
    return stmt


def list_jobs(
    db: Session, filters: JobFilters, today: date, limit: int, offset: int
) -> tuple[list[Job], int]:
    stmt = _filtered(filters, today)
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    if filters.sort == "found":
        order = (Job.first_seen_at.desc(), Job.id.desc())
    elif filters.sort == "match":
        stmt = stmt.outerjoin(JobMatch, JobMatch.job_id == Job.id)
        order = (
            func.coalesce(JobMatch.overall_score, -1).desc(),
            func.coalesce(Job.posted_at, Job.first_seen_at).desc(),
            Job.id.desc(),
        )
    else:
        order = (func.coalesce(Job.posted_at, Job.first_seen_at).desc(), Job.id.desc())
    rows = db.scalars(stmt.order_by(*order).limit(limit).offset(offset))
    return list(rows), total


def facets(db: Session, filters: JobFilters, today: date) -> dict[str, dict[str, int]]:
    """Counts for each filter, computed with every other filter applied."""
    out: dict[str, dict[str, int]] = {}
    for name, column in (
        ("countries", Job.country),
        ("sources", Job.source),
        ("levels", Job.experience_level),
        ("work_modes", Job.work_mode),
    ):
        sub = _filtered(filters, today, skip=name).subquery()
        col = sub.c[column.key]
        rows = db.execute(select(col, func.count()).group_by(col))
        out[name] = {str(value or ""): count for value, count in rows}
    return out


def get(db: Session, job_id: int) -> Job | None:
    return db.get(Job, job_id)


def get_by_source_id(db: Session, source: str, source_job_id: str) -> Job | None:
    return db.scalars(select(Job).where(Job.source == source, Job.source_job_id == source_job_id)).first()


def find_canonical(db: Session, dedup_key: str, exclude_source: str) -> Job | None:
    """An existing listing of the same job from a different source."""
    return db.scalars(
        select(Job)
        .where(Job.dedup_key == dedup_key, Job.source != exclude_source, Job.duplicate_of_id.is_(None))
        .order_by(Job.id)
    ).first()


def duplicates_of(db: Session, job_ids: Sequence[int]) -> list[Job]:
    if not job_ids:
        return []
    return list(db.scalars(select(Job).where(Job.duplicate_of_id.in_(job_ids)).order_by(Job.id)))


def open_jobs_on_board(db: Session, source: str, board: str) -> list[Job]:
    return list(
        db.scalars(select(Job).where(Job.source == source, Job.source_board == board, Job.status != "closed"))
    )


# ----------------------------------------------------------------------------- requests & runs


def record_request(db: Session, source: str, query_key: str, status_code: int | None, at: datetime) -> None:
    db.add(
        JobSourceRequest(source=source, query_key=query_key[:300], status_code=status_code, requested_at=at)
    )


def count_requests_since(db: Session, source: str, since: datetime) -> int:
    return (
        db.scalar(
            select(func.count()).where(
                JobSourceRequest.source == source, JobSourceRequest.requested_at >= since
            )
        )
        or 0
    )


def forget_saved_results(db: Session) -> int:
    """After saved jobs are deleted, stop reusing the requests that found them.

    A search within a site's minimum interval shows the jobs already saved instead of asking again.
    Once those jobs are deleted there's nothing to show, so the next search must ask again. The
    request rows are kept (with no status) so each site's daily limit still counts them."""
    return (
        db.execute(
            update(JobSourceRequest).where(JobSourceRequest.status_code == 200).values(status_code=None)
        ).rowcount
        or 0
    )


def last_request(db: Session, query_key: str) -> JobSourceRequest | None:
    return db.scalars(
        select(JobSourceRequest)
        .where(JobSourceRequest.query_key == query_key)
        .order_by(JobSourceRequest.requested_at.desc(), JobSourceRequest.id.desc())
    ).first()


def last_request_for_source(db: Session, source: str) -> JobSourceRequest | None:
    return db.scalars(
        select(JobSourceRequest)
        .where(JobSourceRequest.source == source)
        .order_by(JobSourceRequest.requested_at.desc(), JobSourceRequest.id.desc())
    ).first()


def latest_run_id(db: Session) -> str | None:
    return db.scalar(
        select(JobSearchRun.run_id).order_by(JobSearchRun.started_at.desc(), JobSearchRun.id.desc())
    )


def runs_for(db: Session, run_id: str) -> list[JobSearchRun]:
    return list(
        db.scalars(select(JobSearchRun).where(JobSearchRun.run_id == run_id).order_by(JobSearchRun.id))
    )
