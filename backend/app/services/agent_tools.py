"""The tools the AI agent may call, and nothing else.

Each tool is a thin wrapper around a feature CareerPilot already has, so the agent gets the same
checks as the buttons in the app: tailored resumes and cover letters go through the claim checks
and are saved as drafts, match scores come from the deterministic scorer, and job searches respect
each site's limits.

What the agent can NOT do is decided here, by what is missing: there is no tool to approve a
document, mark a job as applied, open or submit a form, delete anything or change settings.

Arguments arrive from the model, so every tool validates them with a Pydantic model before running.
Results sent back to the model are compact JSON with short, truncated fields; job titles and
company names come from listings and are treated as data.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.config import Settings
from app.errors import AppError
from app.models import Job
from app.repositories.job_repository import JobFilters
from app.schemas.application import STATUS_LABELS, ApplicationCreate, ApplicationStatus
from app.schemas.job import ExperienceLevel, JobSearchRequest
from app.schemas.settings import COUNTRY_SUGGESTIONS
from app.services import (
    application_service,
    cover_letter_service,
    job_search_service,
    match_service,
    resume_version_service,
)
from app.services.job_search_service import ClientFactory
from app.services.job_sources import JobSource
from app.services.preferences import load_job_preferences


def _short(text: str | None, limit: int = 120) -> str:
    text = " ".join((text or "").split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


# ----------------------------------------------------------------------------- plumbing


@dataclass
class ToolContext:
    db: Session
    llm: Any  # LLMService, wrapped so a stop request is noticed before each model call
    settings: Settings
    sources: dict[str, JobSource]
    client_factory: ClientFactory
    # Successful calls per tool in this run, for the per-run limits.
    used: Counter[str] = field(default_factory=Counter)
    # What this run made, by job id, so a letter can use the resume made for the same job.
    versions: dict[int, int] = field(default_factory=dict)
    letters: dict[int, int] = field(default_factory=dict)


@dataclass
class ToolResult:
    data: dict[str, Any]  # sent back to the model
    summary: str  # shown to you, written here rather than by the model
    links: list[dict[str, Any]] = field(default_factory=list)


class _Args(BaseModel):
    # Small models sometimes add fields of their own; ignore them rather than fail.
    model_config = ConfigDict(extra="ignore")


@dataclass(frozen=True)
class Tool:
    name: str
    label: str
    description: str
    args: type[_Args]
    run: Callable[[ToolContext, Any], ToolResult]
    # Most successful calls allowed in one run (None: only the overall limit applies).
    limit: int | None = None


def _job(ctx: ToolContext, job_id: int) -> Job:
    job = ctx.db.get(Job, job_id)
    if job is None:
        raise AppError(
            f"There is no job with id {job_id}. Use a job_id from find_jobs.", code="job_not_found"
        )
    if job.duplicate_of_id is not None:
        job = ctx.db.get(Job, job.duplicate_of_id) or job
    return job


def _job_label(job: Job) -> str:
    return f"{_short(job.title, 80)} at {_short(job.company, 60)}" if job.company else _short(job.title, 80)


# ----------------------------------------------------------------------------- the tools


class NoArgs(_Args):
    pass


def get_profile(ctx: ToolContext, _args: NoArgs) -> ToolResult:
    profile = match_service.require_context(ctx.db)
    data = profile.data
    prefs = profile.prefs
    skills = [s.name for s in data.skills if s.verified or s.user_confirmed][:30]
    roles = [f"{_short(e.job_title, 60)} at {_short(e.employer, 60)}" for e in data.experience][:6]
    education = [
        _short(" ".join(p for p in (e.qualification, e.field_of_study) if p), 80) for e in data.education
    ][:4]
    return ToolResult(
        data={
            "headline": _short(data.headline, 120),
            "skills": skills,
            "experience": roles,
            "education": [e for e in education if e],
            "target_roles": prefs.role_categories,
            "target_countries": prefs.countries,
            "target_levels": prefs.role_levels,
            "min_match_score": prefs.min_match_score,
        },
        summary=f"Read your profile: {len(skills)} skills; target roles "
        + (", ".join(prefs.role_categories[:4]) or "not set")
        + ".",
    )


class SearchArgs(_Args):
    roles: list[str] | None = Field(
        default=None, max_length=10, description="Job titles to search for. Leave out to use the saved roles."
    )
    countries: list[str] | None = Field(
        default=None, max_length=10, description="Countries to search in. Leave out to use the saved ones."
    )


# Short names and cities models often use, mapped to the country names job sources understand.
_COUNTRY_ALIASES = {
    "uk": "United Kingdom",
    "u.k.": "United Kingdom",
    "gb": "United Kingdom",
    "great britain": "United Kingdom",
    "britain": "United Kingdom",
    "england": "United Kingdom",
    "scotland": "United Kingdom",
    "wales": "United Kingdom",
    "london": "United Kingdom",
    "manchester": "United Kingdom",
    "birmingham": "United Kingdom",
    "leeds": "United Kingdom",
    "bristol": "United Kingdom",
    "edinburgh": "United Kingdom",
    "glasgow": "United Kingdom",
    "cardiff": "United Kingdom",
    "swansea": "United Kingdom",
    "bangalore": "India",
    "bengaluru": "India",
    "mumbai": "India",
    "delhi": "India",
    "hyderabad": "India",
    "pune": "India",
    "chennai": "India",
    "dublin": "Ireland",
    "berlin": "Germany",
    "munich": "Germany",
    "amsterdam": "Netherlands",
    "paris": "France",
    "remote": "Remote (Europe)",
}


def _countries(values: list[str]) -> list[str] | None:
    known = {c.casefold(): c for c in COUNTRY_SUGGESTIONS}
    out: list[str] = []
    for value in values:
        key = " ".join(value.split()).casefold()
        name = known.get(key) or _COUNTRY_ALIASES.get(key) or _short(value, 60)
        if name and name not in out:
            out.append(name)
    return out or None


def search_jobs(ctx: ToolContext, args: SearchArgs) -> ToolResult:
    # An empty list means "use my saved ones", not "search for nothing".
    roles = [_short(r, 80) for r in (args.roles or []) if r.strip()]
    request = JobSearchRequest(
        roles=roles or None,
        countries=_countries(args.countries or []),
    )
    result = job_search_service.run_search(
        ctx.db, ctx.sources, ctx.client_factory, load_job_preferences(ctx.db), request
    )
    match_service.ensure_scores(ctx.db)
    ran = [s for s in result.sources if s.status != "disabled"]
    return ToolResult(
        data={
            "new_jobs": result.total_new,
            "jobs_kept": result.total_kept,
            "roles": result.roles,
            "countries": result.countries,
            "sources": [{"source": s.source_name, "status": s.status, "new": s.new_count} for s in ran],
        },
        summary=f"Searched {len(ran)} job site{'s' if len(ran) != 1 else ''}: "
        f"{result.total_new} new job{'s' if result.total_new != 1 else ''}, "
        f"{result.total_kept} matching your roles.",
    )


class FindArgs(_Args):
    query: str = Field(
        default="", max_length=100, description="Words to look for in the title, company or place."
    )
    min_score: int | None = Field(default=None, ge=0, le=100, description="Only jobs scoring at least this.")
    levels: list[ExperienceLevel] = Field(
        default_factory=list, max_length=7, description="Experience levels."
    )
    include_tracked: bool = Field(default=False, description="Also list jobs already in the tracker.")
    limit: int = Field(default=8, ge=1, le=20)


def find_jobs(ctx: ToolContext, args: FindArgs) -> ToolResult:
    filters = JobFilters(
        q=args.query.strip(), levels=list(args.levels), sort="match", min_score=args.min_score
    )
    out = job_search_service.list_jobs(
        ctx.db, ctx.sources, filters, args.limit if args.include_tracked else args.limit * 3, 0
    )
    rows = [j for j in out.items if args.include_tracked or j.application is None][: args.limit]
    jobs = [
        {
            "job_id": j.id,
            "title": _short(j.title, 100),
            "company": _short(j.company, 60),
            "location": _short(j.location, 60),
            "level": j.experience_level,
            "match_score": j.match.overall_score if j.match else None,
            "confidence": j.match.confidence if j.match else None,
            "tracked": j.application.status_label if j.application else None,
        }
        for j in rows
    ]
    if rows:
        best = rows[0]
        score = f" ({best.match.overall_score})" if best.match else ""
        summary = f"Found {len(rows)} job{'s' if len(rows) != 1 else ''}; best: {_short(best.title, 60)}"
        summary += f" at {_short(best.company, 40)}{score}." if best.company else f"{score}."
    else:
        summary = "No saved jobs match that."
    return ToolResult(
        data={
            "jobs": jobs,
            "total_matching": out.total,
            "scored": out.has_profile,
            "next": "To act on a job, call get_match, tailor_resume, draft_cover_letter or track_job "
            "with its job_id. Listing jobs changes nothing.",
        },
        summary=summary,
        links=[{"kind": "job", "id": j.id, "label": _short(j.title, 60)} for j in rows],
    )


class JobArgs(_Args):
    job_id: int = Field(description="A job_id exactly as find_jobs returned it.")


def get_match(ctx: ToolContext, args: JobArgs) -> ToolResult:
    job = _job(ctx, args.job_id)
    match = match_service.match_for(ctx.db, match_service.require_context(ctx.db), job)
    by_status: dict[str, list[str]] = {"confirmed": [], "partial": [], "no_evidence": []}
    for s in match.skills:
        by_status[s.status].append(s.name)
    checks = [
        f"{_short(c.requirement, 80)}: {c.status}"
        for c in match.eligibility
        if c.status in ("unmet", "unknown", "check", "partial")
    ][:6]
    return ToolResult(
        data={
            "job_id": job.id,
            "job": _job_label(job),
            "match_score": match.overall_score,
            "confidence": match.confidence,
            "skills_shown": by_status["confirmed"][:12],
            "skills_partly_shown": by_status["partial"][:8],
            "skills_without_evidence": by_status["no_evidence"][:10],
            "checks_for_the_user": checks,
            "reasons": [_short(r, 160) for r in match.reasons[:4]],
        },
        summary=f"{_job_label(job)}: {match.overall_score} ({match.confidence} confidence), "
        f"{match.counts.confirmed} of {match.counts.skills_total} skills shown in your resume.",
        links=[{"kind": "job", "id": job.id, "label": _short(job.title, 60)}],
    )


def tailor_resume(ctx: ToolContext, args: JobArgs) -> ToolResult:
    job = _job(ctx, args.job_id)
    if job.id in ctx.versions:
        raise AppError(
            f"A tailored resume for job {job.id} was already made in this run "
            f"(tailored_resume_id {ctx.versions[job.id]}).",
            code="already_made",
        )
    detail = resume_version_service.create_version(ctx.db, ctx.llm, ctx.settings, job, use_ai=True)
    ctx.versions[job.id] = detail.id
    blocked = sum(1 for c in detail.changes if c.problems)
    return ToolResult(
        data={
            "tailored_resume_id": detail.id,
            "job_id": job.id,
            "version": detail.version,
            "changes_used": detail.changes_accepted,
            "changes_total": detail.changes_total,
            "claims_blocked": blocked,
            "keyword_coverage_percent": detail.keyword_coverage,
            "status": "draft: the user must review and approve it",
        },
        summary=f"Made a tailored resume (v{detail.version}) for {_job_label(job)}: "
        f"{detail.changes_accepted} changes, {blocked} blocked by the claim check, "
        f"{detail.keyword_coverage}% keyword coverage. Waiting for your review.",
        links=[
            {
                "kind": "resume",
                "id": detail.id,
                "label": f"Tailored resume v{detail.version} · {_short(job.title, 50)}",
            }
        ],
    )


def draft_cover_letter(ctx: ToolContext, args: JobArgs) -> ToolResult:
    job = _job(ctx, args.job_id)
    if job.id in ctx.letters:
        raise AppError(
            f"A cover letter for job {job.id} was already drafted in this run "
            f"(letter_id {ctx.letters[job.id]}).",
            code="already_made",
        )
    detail = cover_letter_service.create_letter(
        ctx.db, ctx.llm, ctx.settings, job, use_ai=True, resume_version_id=ctx.versions.get(job.id)
    )
    ctx.letters[job.id] = detail.id
    return ToolResult(
        data={
            "letter_id": detail.id,
            "job_id": job.id,
            "version": detail.version,
            "word_count": detail.word_count,
            "unsupported_sentences_removed": len(detail.removed),
            "status": "draft: the user must review and approve it",
        },
        summary=f"Drafted a cover letter (v{detail.version}) for {_job_label(job)}: "
        f"{detail.word_count} words, "
        f"{len(detail.removed)} unsupported sentence{'s' if len(detail.removed) != 1 else ''} removed. "
        "Waiting for your review.",
        links=[
            {
                "kind": "letter",
                "id": detail.id,
                "label": f"Cover letter v{detail.version} · {_short(job.title, 50)}",
            }
        ],
    )


def track_job(ctx: ToolContext, args: JobArgs) -> ToolResult:
    job = _job(ctx, args.job_id)
    existing = application_service.existing_for_job(ctx.db, job)
    if existing is not None:
        return ToolResult(
            data={
                "application_id": existing.id,
                "already_tracked": True,
                "status": STATUS_LABELS[existing.status],
            },
            summary=f"{_job_label(job)} is already in your tracker ({STATUS_LABELS[existing.status]}).",
            links=[{"kind": "application", "id": existing.id, "label": _short(job.title, 60)}],
        )
    version_id, letter_id = ctx.versions.get(job.id), ctx.letters.get(job.id)
    app = application_service.create(
        ctx.db,
        ApplicationCreate(
            job_id=job.id,
            status="shortlisted",
            link_latest=False,
            resume_choice="tailored" if version_id else None,
        ),
    )
    app.resume_version_id, app.cover_letter_id = version_id, letter_id
    if version_id or letter_id:
        app.status = "resume_generated"
        application_service.add_event(
            app,
            "status",
            f"{STATUS_LABELS['shortlisted']} → {STATUS_LABELS['resume_generated']} "
            "(prepared by the AI agent)",
            "shortlisted",
            "resume_generated",
        )
    else:
        application_service.add_event(app, "details", "Added by the AI agent")
    ctx.db.commit()
    linked = [w for w, i in (("tailored resume", version_id), ("cover letter", letter_id)) if i]
    return ToolResult(
        data={
            "application_id": app.id,
            "status": STATUS_LABELS[app.status],
            "linked": linked,
            "note": "Tracked only. The user reviews, applies and marks it as applied themselves.",
        },
        summary=f"Added {_job_label(job)} to your tracker"
        + (f" with the {' and '.join(linked)}." if linked else "."),
        links=[{"kind": "application", "id": app.id, "label": _short(job.title, 60)}],
    )


class TrackedArgs(_Args):
    status: ApplicationStatus | None = Field(default=None, description="Only applications at this stage.")
    limit: int = Field(default=10, ge=1, le=20)


def list_tracked(ctx: ToolContext, args: TrackedArgs) -> ToolResult:
    out = application_service.list_applications(ctx.db, statuses=[args.status] if args.status else None)
    rows = out.items[: args.limit]
    return ToolResult(
        data={
            "total": out.total,
            "applications": [
                {
                    "application_id": a.id,
                    "job_id": a.job_id,
                    "title": _short(a.job_title, 100),
                    "company": _short(a.company, 60),
                    "status": a.status_label,
                    "match_score": a.match_score,
                    "readiness": a.readiness.state,
                    "to_do": [_short(t, 100) for t in a.readiness.todo[:3]],
                }
                for a in rows
            ],
        },
        summary=f"Checked your tracker: {out.total} application{'s' if out.total != 1 else ''}"
        + (f" at {STATUS_LABELS[args.status]}" if args.status else "")
        + ".",
        links=[{"kind": "application", "id": a.id, "label": _short(a.job_title, 60)} for a in rows],
    )


TOOLS: dict[str, Tool] = {
    t.name: t
    for t in (
        Tool(
            "get_profile",
            "Read your profile",
            "The user's saved profile and job preferences: skills, experience, target roles, "
            "countries and levels.",
            NoArgs,
            get_profile,
        ),
        Tool(
            "search_jobs",
            "Searched job sites",
            "Search the enabled job sites for new listings and save them. Slow and limited to once per "
            "request; use it only when the user asks for new jobs or too few saved jobs fit.",
            SearchArgs,
            search_jobs,
            limit=1,
        ),
        Tool(
            "find_jobs",
            "Looked through your jobs",
            "List saved jobs, best match first, with job_id, match score and whether they're tracked. "
            "Jobs already in the tracker are left out unless include_tracked is true.",
            FindArgs,
            find_jobs,
        ),
        Tool(
            "get_match",
            "Checked a match",
            "Explain how well the user matches one job: the score, skills shown and not shown in their "
            "resume, and requirements they should check themselves.",
            JobArgs,
            get_match,
        ),
        Tool(
            "tailor_resume",
            "Tailored a resume",
            "Make a DRAFT tailored resume for one job. Claims the resume doesn't support are blocked "
            "automatically. Takes a few minutes. The user must review and approve it.",
            JobArgs,
            tailor_resume,
            limit=5,
        ),
        Tool(
            "draft_cover_letter",
            "Drafted a cover letter",
            "Write a DRAFT cover letter for one job, using the tailored resume made for it in this request "
            "if there is one. Unsupported sentences are removed automatically. The user must approve it.",
            JobArgs,
            draft_cover_letter,
            limit=5,
        ),
        Tool(
            "track_job",
            "Added to your tracker",
            "Add a job to the user's application tracker, linking the drafts made for it in this request. "
            "It does not apply: the user applies and marks it as applied themselves.",
            JobArgs,
            track_job,
            limit=10,
        ),
        Tool(
            "list_tracked",
            "Checked your tracker",
            "List applications in the tracker with their stage and what still needs doing.",
            TrackedArgs,
            list_tracked,
        ),
    )
}


def _clean_schema(node: Any) -> Any:
    """Pydantic's JSON schema made plainer for small models: no titles, no null defaults, and
    "X or null" written as just X (the field is optional anyway, as it isn't in "required")."""
    if isinstance(node, dict):
        node = dict(node)
        options = node.get("anyOf")
        if isinstance(options, list):
            real = [o for o in options if o != {"type": "null"}]
            if len(real) == 1 and len(real) < len(options):
                node.pop("anyOf")
                node = {**real[0], **node}
        if node.get("default", 0) is None:
            node.pop("default")
        return {k: _clean_schema(v) for k, v in node.items() if k != "title"}
    if isinstance(node, list):
        return [_clean_schema(v) for v in node]
    return node


def specs() -> list[dict[str, Any]]:
    """The tool definitions sent to the model, in Ollama's function-calling format."""
    out = []
    for tool in TOOLS.values():
        schema = _clean_schema(tool.args.model_json_schema())
        schema.setdefault("properties", {})
        schema.setdefault("type", "object")
        out.append(
            {
                "type": "function",
                "function": {"name": tool.name, "description": tool.description, "parameters": schema},
            }
        )
    return out


def label(name: str) -> str:
    tool = TOOLS.get(name)
    return tool.label if tool else name
