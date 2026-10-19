from __future__ import annotations

from datetime import timedelta
from typing import Literal

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session

from app.api.deps import get_app_settings, get_llm_service
from app.config import Settings
from app.database import get_db
from app.repositories.job_repository import JobFilters
from app.schemas.job import (
    JobCheckOut,
    JobDetail,
    JobListOut,
    JobSearchRequest,
    JobSourceSettings,
    JobSourcesOut,
    JobStateUpdate,
    SearchResultOut,
)
from app.schemas.match import MatchOut, MatchRequest
from app.services import job_search_service as service
from app.services import match_service
from app.services.job_search_service import ClientFactory
from app.services.job_sources import JobSource
from app.services.llm_service import LLMService
from app.services.preferences import load_job_preferences
from app.utils.timeutil import utcnow

router = APIRouter(prefix="/api/jobs", tags=["jobs"])


def get_sources(request: Request) -> dict[str, JobSource]:
    return request.app.state.job_sources


def get_client_factory(request: Request) -> ClientFactory:
    return request.app.state.job_client_factory


@router.get("", response_model=JobListOut, summary="Stored jobs, filtered and sorted")
def list_jobs(
    q: str = Query("", max_length=200),
    country: list[str] = Query(default_factory=list),
    level: list[str] = Query(default_factory=list),
    work_mode: list[str] = Query(default_factory=list),
    source: list[str] = Query(default_factory=list),
    state: Literal["active", "new", "shortlisted", "dismissed", "all"] = "active",
    include_closed: bool = False,
    posted_within_days: int | None = Query(None, ge=1, le=365),
    found_since_run: str | None = Query(None, max_length=40),
    sort: Literal["posted", "found", "match"] = "posted",
    min_score: int | None = Query(None, ge=0, le=100),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
    sources: dict[str, JobSource] = Depends(get_sources),
) -> JobListOut:
    found_after = None
    if found_since_run:
        from app.repositories import job_repository

        runs = job_repository.runs_for(db, found_since_run)
        found_after = min((r.started_at for r in runs), default=None)
    filters = JobFilters(
        q=q,
        countries=country,
        levels=level,
        work_modes=work_mode,
        sources=source,
        state=state,
        include_closed=include_closed,
        posted_after=utcnow() - timedelta(days=posted_within_days) if posted_within_days else None,
        found_after=found_after,
        sort=sort,
        min_score=min_score,
    )
    return service.list_jobs(db, sources, filters, limit, offset)


@router.post("/search", response_model=SearchResultOut, summary="Search the enabled job sources now")
def search_jobs(
    payload: JobSearchRequest | None = None,
    db: Session = Depends(get_db),
    sources: dict[str, JobSource] = Depends(get_sources),
    client_factory: ClientFactory = Depends(get_client_factory),
) -> SearchResultOut:
    result = service.run_search(
        db, sources, client_factory, load_job_preferences(db), payload or JobSearchRequest()
    )
    match_service.ensure_scores(db)
    return result


@router.get("/searches/latest", response_model=SearchResultOut | None, summary="Summary of the last search")
def latest_search(
    db: Session = Depends(get_db), sources: dict[str, JobSource] = Depends(get_sources)
) -> SearchResultOut | None:
    return service.latest_search(db, sources)


@router.get("/sources", response_model=JobSourcesOut, summary="Job sources and their status")
def get_sources_endpoint(
    db: Session = Depends(get_db), sources: dict[str, JobSource] = Depends(get_sources)
) -> JobSourcesOut:
    return service.sources_out(db, sources)


@router.put("/sources", response_model=JobSourcesOut, summary="Turn sources on/off and choose company boards")
def update_sources(
    payload: JobSourceSettings,
    db: Session = Depends(get_db),
    sources: dict[str, JobSource] = Depends(get_sources),
) -> JobSourcesOut:
    service.save_source_settings(db, payload)
    return service.sources_out(db, sources)


@router.get("/{job_id}", response_model=JobDetail, summary="One job with its full description")
def get_job(
    job_id: int, db: Session = Depends(get_db), sources: dict[str, JobSource] = Depends(get_sources)
) -> JobDetail:
    job = service.get_job_or_404(db, job_id)
    return service.to_detail(job, sources, db, utcnow().date())


@router.patch("/{job_id}", response_model=JobDetail, summary="Shortlist or dismiss a job")
def update_job(
    job_id: int,
    payload: JobStateUpdate,
    db: Session = Depends(get_db),
    sources: dict[str, JobSource] = Depends(get_sources),
) -> JobDetail:
    job = service.get_job_or_404(db, job_id)
    service.set_user_state(db, job, payload.user_state)
    return service.to_detail(job, sources, db, utcnow().date())


@router.post("/{job_id}/check", response_model=JobCheckOut, summary="Ask the source if the job is still open")
def check_job(
    job_id: int,
    db: Session = Depends(get_db),
    sources: dict[str, JobSource] = Depends(get_sources),
    client_factory: ClientFactory = Depends(get_client_factory),
) -> JobCheckOut:
    job = service.get_job_or_404(db, job_id)
    return service.check_job(db, sources, client_factory, job)


@router.get("/{job_id}/match", response_model=MatchOut, summary="How well your profile matches this job")
def get_match(job_id: int, db: Session = Depends(get_db)) -> MatchOut:
    job = service.get_job_or_404(db, job_id)
    return match_service.match_for(db, match_service.require_context(db), job)


@router.post(
    "/{job_id}/match",
    response_model=MatchOut,
    summary="Recompute the match; with use_ai the listing's requirements are read by your local model first",
)
def recompute_match(
    job_id: int,
    payload: MatchRequest | None = None,
    db: Session = Depends(get_db),
    llm: LLMService = Depends(get_llm_service),
    settings: Settings = Depends(get_app_settings),
) -> MatchOut:
    job = service.get_job_or_404(db, job_id)
    if payload and payload.use_ai:
        return match_service.analyse_with_ai(db, llm, settings, job)
    return match_service.match_for(db, match_service.require_context(db), job)
