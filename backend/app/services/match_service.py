"""Storing and refreshing match results.

Scores are cached in ``job_matches`` with a key built from everything they depend on, so
they are recomputed automatically whenever the profile, preferences, weights or a job's
requirements change, and never shown out of date.
"""

from __future__ import annotations

import hashlib
import json
import logging
import threading
import time
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.errors import AppError
from app.models import CandidateProfile, Job, JobMatch
from app.repositories import candidate_repository, resume_repository
from app.schemas.candidate import CandidateProfileData
from app.schemas.match import JobRequirements, MatchOut, MatchSummary, MatchWeights
from app.schemas.settings import JobPreferences
from app.services import job_requirements as jr
from app.services.llm_service import LLMService
from app.services.matching import SCORING_VERSION, Candidate, JobFacts, compute_match
from app.services.preferences import load_job_preferences, load_match_weights
from app.utils.timeutil import as_utc

logger = logging.getLogger("careerpilot.matching")

# Scores are stored one row per job. Requests and the background preparation run can all compute
# missing scores; doing that one at a time stops two of them inserting the same row at once.
# CareerPilot runs as a single process, so a process-wide lock is enough.
_SCORING = threading.RLock()


def _sha(*parts: object) -> str:
    return hashlib.sha256(json.dumps(parts, sort_keys=True, default=str).encode()).hexdigest()


@dataclass
class MatchContext:
    profile: CandidateProfile
    data: CandidateProfileData
    resume_text: str | None
    prefs: JobPreferences
    weights: MatchWeights
    key: str


def context(db: Session) -> MatchContext | None:
    """Everything a score depends on apart from the job. None when there is no profile."""
    profile = candidate_repository.get_profile(db)
    if profile is None:
        return None
    data = CandidateProfileData.model_validate(profile.data)
    resume = resume_repository.get(db, profile.source_resume_id) if profile.source_resume_id else None
    resume = resume or resume_repository.get_master(db)
    text = resume.extracted_text if resume else None
    prefs = load_job_preferences(db)
    weights = load_match_weights(db)
    key = _sha(
        SCORING_VERSION,
        profile.id,
        profile.status,
        profile.data,
        _sha(text or ""),
        prefs.model_dump(),
        weights.model_dump(),
    )
    return MatchContext(profile=profile, data=data, resume_text=text, prefs=prefs, weights=weights, key=key)


def require_context(db: Session) -> MatchContext:
    ctx = context(db)
    if ctx is None:
        raise AppError(
            "There's no profile to match jobs against yet.",
            hint="Upload your resume on the Resume profile page, review the draft and save it.",
            code="no_profile",
            status_code=409,
        )
    return ctx


def _description_hash(job: Job) -> str:
    return _sha(jr.RULES_VERSION, job.description)


def requirements_for(job: Job) -> JobRequirements:
    """The job's requirements, read with rules now if they haven't been read for this description."""
    current = _description_hash(job)
    if job.requirements and job.requirements_hash == current:
        return JobRequirements.model_validate(job.requirements)
    reqs = jr.extract_rules(job.description)
    job.requirements = reqs.model_dump(mode="json")
    job.requirements_hash = current
    return reqs


def _facts(job: Job) -> JobFacts:
    return JobFacts(
        id=job.id,
        title=job.title,
        description=job.description,
        experience_level=job.experience_level,
        country=job.country,
        work_mode=job.work_mode,
        remote_scope=job.remote_scope,
        description_is_snippet=job.description_is_snippet,
    )


def _job_key(ctx: MatchContext, job: Job) -> str:
    return _sha(
        ctx.key,
        job.requirements_hash,
        (job.requirements or {}).get("extracted_at"),
        job.title,
        job.experience_level,
        job.country,
        job.work_mode,
        job.remote_scope,
        job.description_is_snippet,
    )


def _store(db: Session, job: Job, key: str, result: MatchOut, existing: JobMatch | None) -> None:
    payload = result.model_dump(mode="json")
    if existing is None:
        db.add(JobMatch(job_id=job.id, inputs_key=key, overall_score=result.overall_score, result=payload))
    else:
        existing.inputs_key = key
        existing.overall_score = result.overall_score
        existing.result = payload
        existing.computed_at = result.computed_at


def match_for(db: Session, ctx: MatchContext, job: Job) -> MatchOut:
    """The current match for one job, computed if missing or out of date."""
    with _SCORING:
        return _match_for(db, ctx, job)


def _match_for(db: Session, ctx: MatchContext, job: Job) -> MatchOut:
    reqs = requirements_for(job)
    key = _job_key(ctx, job)
    existing = db.scalars(select(JobMatch).where(JobMatch.job_id == job.id)).first()
    if existing is not None and existing.inputs_key == key:
        return MatchOut.model_validate(existing.result)
    result = compute_match(
        _facts(job),
        reqs,
        ctx.data,
        ctx.resume_text,
        ctx.prefs,
        ctx.weights,
        profile_updated_at=as_utc(ctx.profile.updated_at),
    )
    _store(db, job, key, result, existing)
    db.commit()
    return result


def ensure_scores(db: Session) -> int:
    """Compute missing or out-of-date scores for every listed (non-duplicate) job.
    Returns how many were (re)computed. Does nothing without a profile."""
    with _SCORING:
        return _ensure_scores(db)


def _ensure_scores(db: Session) -> int:
    ctx = context(db)
    if ctx is None:
        return 0
    started = time.monotonic()
    existing = {m.job_id: m for m in db.scalars(select(JobMatch))}
    candidate = Candidate.build(ctx.data, ctx.resume_text)
    jobs = list(db.scalars(select(Job).where(Job.duplicate_of_id.is_(None))))
    updated = 0
    for job in jobs:
        fresh_reqs = None
        if not job.requirements or job.requirements_hash != _description_hash(job):
            fresh_reqs = requirements_for(job)
        key = _job_key(ctx, job)
        current = existing.get(job.id)
        if current is not None and current.inputs_key == key:
            continue
        reqs = fresh_reqs or JobRequirements.model_validate(job.requirements)
        result = compute_match(
            _facts(job),
            reqs,
            ctx.data,
            ctx.resume_text,
            ctx.prefs,
            ctx.weights,
            profile_updated_at=as_utc(ctx.profile.updated_at),
            candidate=candidate,
        )
        _store(db, job, key, result, current)
        updated += 1
    if updated or db.dirty:
        db.commit()
    if updated:
        logger.info(
            "match_scores updated=%d jobs=%d seconds=%.2f", updated, len(jobs), time.monotonic() - started
        )
    return updated


def summaries(db: Session, job_ids: list[int]) -> dict[int, MatchSummary]:
    if not job_ids:
        return {}
    out: dict[int, MatchSummary] = {}
    for m in db.scalars(select(JobMatch).where(JobMatch.job_id.in_(job_ids))):
        r = m.result
        counts = r.get("counts", {})
        out[m.job_id] = MatchSummary(
            overall_score=m.overall_score,
            confirmed=counts.get("confirmed", 0),
            skills_total=counts.get("skills_total", 0),
            required_total=counts.get("required_total", 0),
            required_confirmed=counts.get("required_confirmed", 0),
            has_unmet=r.get("has_unmet", False),
            needs_check=r.get("needs_check", False),
            confidence=r.get("confidence", "medium"),
        )
    return out


def analyse_with_ai(db: Session, llm: LLMService, settings: Settings, job: Job) -> MatchOut:
    """Read the listing with the local model, keep only what can be found in it, and rescore."""
    ctx = require_context(db)
    if not job.description.strip():
        raise AppError(
            "This listing has no description to read.",
            hint="Open the original listing instead.",
            code="no_description",
            status_code=422,
        )
    started = time.monotonic()
    rules = jr.extract_rules(job.description)
    suggestions = jr.extract_with_ai(
        llm,
        job.title,
        job.description,
        max_chars=settings.max_resume_chars_for_llm,
        timeout=settings.ollama_extraction_timeout_seconds,
    )
    merged = jr.merge_ai(rules, suggestions, job.description, llm.model)
    job.requirements = merged.model_dump(mode="json")
    job.requirements_hash = _description_hash(job)
    db.commit()
    logger.info(
        "job_requirements_ai job=%s skills=%d discarded=%d seconds=%.1f",
        job.id,
        len(merged.skills),
        merged.ai_discarded,
        time.monotonic() - started,
    )
    return match_for(db, ctx, job)
