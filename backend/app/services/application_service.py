"""Tracking applications: one record per job, statuses you set, dates, notes and links.

Rules:

* One application per job. A job that is a duplicate of another (same listing from another
  source) counts as the same job. Jobs found outside CareerPilot are matched on company, title
  and location.
* CareerPilot never decides you have applied. Moving to applied, assessment, interview or offer
  needs ``confirm_applied``, the first time.
* Searching for jobs never changes an application, and tracking a job never changes the job's
  new / shortlisted / dismissed state.
"""

from __future__ import annotations

import logging
from datetime import date, datetime, timedelta

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.errors import AppError
from app.models import Application, ApplicationEvent, CoverLetter, Job, Resume, ResumeVersion
from app.repositories import candidate_repository, resume_repository
from app.schemas.application import (
    PREPARING,
    STATUS_LABELS,
    STATUSES,
    SUBMITTED,
    ApplicationCreate,
    ApplicationDetail,
    ApplicationEventOut,
    ApplicationList,
    ApplicationOut,
    ApplicationRef,
    ApplicationSuggestion,
    ApplicationUpdate,
    DocumentRef,
    Readiness,
)
from app.services import match_service
from app.utils.security import safe_http_url
from app.utils.text_processing import normalise
from app.utils.timeutil import as_utc

logger = logging.getLogger("careerpilot.applications")

SOON_DAYS = 7


class ApplicationNotFound(AppError):
    status_code = 404
    code = "application_not_found"


def get_or_404(db: Session, application_id: int) -> Application:
    row = db.get(Application, application_id)
    if row is None:
        raise ApplicationNotFound("That application doesn't exist.")
    return row


def _day(d: date) -> str:
    return f"{d.day} {d:%b %Y}"


def _when(dt: datetime) -> str:
    return f"{dt.day} {dt:%b %Y}, {dt:%H:%M}"


def dedup_key(company: str, title: str, location: str) -> str:
    return "|".join(normalise(x) for x in (company, title, location))[:800]


# ----------------------------------------------------------------------------- links


def _resume_version(db: Session, version_id: int, job_id: int | None) -> ResumeVersion:
    row = db.get(ResumeVersion, version_id)
    if row is None:
        raise AppError(
            "That tailored resume doesn't exist.", code="resume_version_not_found", status_code=404
        )
    if job_id is None or row.job_id != job_id:
        raise AppError(
            "That tailored resume was made for a different job.", code="wrong_resume_version", status_code=422
        )
    return row


def _cover_letter(db: Session, letter_id: int, job_id: int | None) -> CoverLetter:
    row = db.get(CoverLetter, letter_id)
    if row is None:
        raise AppError("That cover letter doesn't exist.", code="cover_letter_not_found", status_code=404)
    if job_id is None or row.job_id != job_id:
        raise AppError(
            "That cover letter was written for a different job.", code="wrong_cover_letter", status_code=422
        )
    return row


def _latest_approved(db: Session, model, job_id: int):
    return db.scalars(
        select(model)
        .where(model.job_id == job_id, model.status == "approved")
        .order_by(model.approved_at.desc(), model.id.desc())
    ).first()


def _ref(row: ResumeVersion | CoverLetter | None) -> DocumentRef | None:
    if row is None:
        return None
    return DocumentRef(id=row.id, version=row.version, status=row.status)  # type: ignore[arg-type]


# ----------------------------------------------------------------------------- duplicates


def _job_group(db: Session, job: Job) -> set[int]:
    """The job, the job it duplicates, and every other copy of that listing."""
    root = job.duplicate_of_id or job.id
    ids = {job.id, root}
    ids.update(db.scalars(select(Job.id).where(Job.duplicate_of_id == root)))
    return ids


def _existing_for_job(db: Session, job: Job) -> Application | None:
    return db.scalars(select(Application).where(Application.job_id.in_(_job_group(db, job)))).first()


def _duplicate_error(existing: Application) -> AppError:
    return AppError(
        f"You're already tracking {existing.job_title}"
        f"{f' at {existing.company}' if existing.company else ''}.",
        hint="Open the existing application to update it.",
        code="application_exists",
        status_code=409,
        details=[{"field": "application_id", "message": str(existing.id)}],
    )


# ----------------------------------------------------------------------------- status rules


def _needs_confirmation(old: str | None, new: str, applied_on: date | None) -> bool:
    """Saying you've applied is your call. Only asked once: after that, applied_on is set."""
    return new in SUBMITTED and (old not in SUBMITTED) and applied_on is None


def _confirmation_error(new: str) -> AppError:
    return AppError(
        f"Confirm that you have applied before marking this as “{STATUS_LABELS[new]}”.",
        hint="CareerPilot never submits applications and never assumes you have applied.",
        code="confirm_applied_required",
        status_code=409,
    )


def _event(row: Application, kind: str, message: str, old: str | None = None, new: str | None = None) -> None:
    row.events.append(ApplicationEvent(kind=kind, from_status=old, to_status=new, message=message[:300]))


# ----------------------------------------------------------------------------- create


def create(db: Session, payload: ApplicationCreate, *, today: date | None = None) -> Application:
    today = today or date.today()
    job: Job | None = None
    if payload.job_id is not None:
        job = db.get(Job, payload.job_id)
        if job is None:
            raise AppError("That job isn't in your list.", code="job_not_found", status_code=404)
        existing = _existing_for_job(db, job)
        if existing is not None:
            raise _duplicate_error(existing)
        title = payload.job_title.strip() or job.title
        company = payload.company.strip() or job.company
        location = payload.location.strip() or job.location
        url = payload.apply_url or safe_http_url(job.apply_url) or safe_http_url(job.source_url)
    else:
        title, company, location = (
            payload.job_title.strip(),
            payload.company.strip(),
            payload.location.strip(),
        )
        url = payload.apply_url
        if not title or not company:
            raise AppError(
                "Give the job title and company for a job that isn't in your list.",
                code="validation_error",
                status_code=422,
            )
        key = dedup_key(company, title, location)
        existing = db.scalars(select(Application).where(Application.dedup_key == key)).first()
        if existing is not None:
            raise _duplicate_error(existing)

    # A date in the request isn't a confirmation: only confirm_applied is.
    if _needs_confirmation(None, payload.status, None) and not payload.confirm_applied:
        raise _confirmation_error(payload.status)

    job_id = job.id if job else None
    version = (
        _resume_version(db, payload.resume_version_id, job_id)
        if payload.resume_version_id is not None
        else (_latest_approved(db, ResumeVersion, job_id) if job_id and payload.link_latest else None)
    )
    letter = (
        _cover_letter(db, payload.cover_letter_id, job_id)
        if payload.cover_letter_id is not None
        else (_latest_approved(db, CoverLetter, job_id) if job_id and payload.link_latest else None)
    )
    applied_on = payload.applied_on
    if payload.status in SUBMITTED and applied_on is None:
        applied_on = today
    row = Application(
        job_id=job_id,
        job_title=title[:300],
        company=company[:200],
        location=location[:300],
        apply_url=url[:1000],
        dedup_key=dedup_key(company, title, location),
        status=payload.status,
        applied_on=applied_on,
        deadline=payload.deadline if payload.deadline is not None else (job.closing_date if job else None),
        interview_at=payload.interview_at,
        follow_up_on=payload.follow_up_on,
        notes=payload.notes.strip(),
        resume_version_id=version.id if version else None,
        cover_letter_id=letter.id if letter else None,
        resume_choice=payload.resume_choice or ("tailored" if version else "original"),
    )
    _event(row, "created", f"Started tracking as {STATUS_LABELS[payload.status]}", None, payload.status)
    db.add(row)
    db.commit()
    logger.info("application_created id=%s status=%s linked_job=%s", row.id, row.status, job_id is not None)
    return row


# ----------------------------------------------------------------------------- update


def update(
    db: Session, row: Application, payload: ApplicationUpdate, *, today: date | None = None
) -> Application:
    today = today or date.today()
    sent = payload.model_fields_set
    changes: list[str] = []

    new_status = payload.status if "status" in sent and payload.status else row.status
    applied_on = payload.applied_on if "applied_on" in sent else row.applied_on
    if new_status != row.status:
        if _needs_confirmation(row.status, new_status, row.applied_on) and not payload.confirm_applied:
            raise _confirmation_error(new_status)
        if new_status in SUBMITTED and applied_on is None:
            applied_on = today

    for name in ("job_title", "company"):
        if name in sent and not (getattr(payload, name) or "").strip():
            raise AppError(
                "The job title and company can't be empty.", code="validation_error", status_code=422
            )

    if "resume_version_id" in sent and payload.resume_version_id != row.resume_version_id:
        if payload.resume_version_id is None:
            changes.append("Tailored resume unlinked")
        else:
            v = _resume_version(db, payload.resume_version_id, row.job_id)
            changes.append(f"Tailored resume v{v.version} linked")
        row.resume_version_id = payload.resume_version_id
    if "resume_choice" in sent and payload.resume_choice and payload.resume_choice != row.resume_choice:
        row.resume_choice = payload.resume_choice
        changes.append(
            "Sending your original resume" if row.resume_choice == "original" else "Sending a tailored resume"
        )
    if "cover_letter_id" in sent and payload.cover_letter_id != row.cover_letter_id:
        if payload.cover_letter_id is None:
            changes.append("Cover letter unlinked")
        else:
            letter = _cover_letter(db, payload.cover_letter_id, row.job_id)
            changes.append(f"Cover letter v{letter.version} linked")
        row.cover_letter_id = payload.cover_letter_id

    def set_date(name: str, label: str, value) -> None:
        if value != getattr(row, name):
            setattr(row, name, value)
            if value is None:
                changes.append(f"{label} cleared")
            else:
                changes.append(
                    f"{label} set to {_when(value) if isinstance(value, datetime) else _day(value)}"
                )

    if "deadline" in sent:
        set_date("deadline", "Deadline", payload.deadline)
    if "interview_at" in sent:
        set_date("interview_at", "Interview", payload.interview_at)
    if "follow_up_on" in sent:
        set_date("follow_up_on", "Follow-up", payload.follow_up_on)
    applied_note = ""
    if applied_on != row.applied_on:
        if new_status != row.status and row.applied_on is None and applied_on is not None:
            # Part of the move to a submitted stage: noted on the status change, not separately.
            row.applied_on = applied_on
            applied_note = f" (applied {_day(applied_on)})"
        elif "applied_on" in sent:
            set_date("applied_on", "Application date", applied_on)

    if "notes" in sent and payload.notes is not None and payload.notes.strip() != row.notes:
        row.notes = payload.notes.strip()
        changes.append("Notes updated")

    details_changed = False
    for name in ("job_title", "company", "location", "apply_url"):
        value = getattr(payload, name)
        if name in sent and value is not None and value.strip() != getattr(row, name):
            setattr(row, name, value.strip())
            details_changed = True
    if details_changed:
        row.dedup_key = dedup_key(row.company, row.job_title, row.location)
        if row.job_id is None:
            clash = db.scalars(
                select(Application).where(Application.dedup_key == row.dedup_key, Application.id != row.id)
            ).first()
            if clash is not None:
                db.rollback()
                raise _duplicate_error(clash)
        changes.append("Job details edited")

    if new_status != row.status:
        old = row.status
        row.status = new_status
        message = f"{STATUS_LABELS[old]} → {STATUS_LABELS[new_status]}{applied_note}"
        _event(row, "status", message, old, new_status)
    if changes:
        _event(row, "details", "; ".join(changes))
    db.commit()
    return row


def delete(db: Session, row: Application) -> None:
    db.delete(row)
    db.commit()


# ----------------------------------------------------------------------------- read


def _suggestion(
    row: Application, version: ResumeVersion | None, letter: CoverLetter | None
) -> ApplicationSuggestion | None:
    if row.status in ("discovered", "shortlisted", "resume_generated") and (
        version is not None
        and version.status == "approved"
        and letter is not None
        and letter.status == "approved"
    ):
        return ApplicationSuggestion(
            status="ready_to_review",
            reason="Your tailored resume and cover letter for this job are both approved.",
        )
    if row.status in ("discovered", "shortlisted") and version is not None:
        return ApplicationSuggestion(
            status="resume_generated", reason="You have a tailored resume linked to this application."
        )
    return None


def _flags(row: Application, today: date) -> dict[str, bool]:
    preparing = row.status in PREPARING
    return {
        "follow_up_due": bool(
            row.follow_up_on and row.follow_up_on <= today and row.status not in ("rejected", "withdrawn")
        ),
        "deadline_soon": bool(
            preparing and row.deadline and today <= row.deadline <= today + timedelta(days=SOON_DAYS)
        ),
        "deadline_passed": bool(preparing and row.deadline and row.deadline < today),
    }


def readiness(
    row: Application, version: ResumeVersion | None, letter: CoverLetter | None, has_resume_file: bool
) -> Readiness:
    todo: list[str] = []
    if row.resume_choice == "original":
        resume = "ready" if has_resume_file else "missing"
        if not has_resume_file:
            todo.append("Upload your resume on the Resume profile page")
    elif version is None:
        resume = "missing"
        todo.append("Create a tailored resume, or choose your original resume")
    elif version.status != "approved":
        resume = "draft"
        todo.append("Review and approve the tailored resume")
    else:
        resume = "ready"
    if letter is None:
        letter_state = "none"
    elif letter.status != "approved":
        letter_state = "draft"
        todo.append("Review and approve the cover letter, or unlink it")
    else:
        letter_state = "ready"
    if row.status in SUBMITTED:
        state = "applied"
    elif row.status in ("rejected", "withdrawn"):
        state = "closed"
    else:
        state = "ready" if not todo else "needs_review"
    return Readiness(state=state, resume=resume, letter=letter_state, todo=todo)  # type: ignore[arg-type]


def _out(
    row: Application,
    today: date,
    *,
    jobs: dict[int, Job],
    versions: dict[int, ResumeVersion],
    letters: dict[int, CoverLetter],
    scores: dict[int, int],
    has_resume_file: bool,
) -> ApplicationOut:
    job = jobs.get(row.job_id) if row.job_id else None
    version = versions.get(row.resume_version_id) if row.resume_version_id else None
    letter = letters.get(row.cover_letter_id) if row.cover_letter_id else None
    return ApplicationOut(
        id=row.id,
        job_id=row.job_id,
        job_title=row.job_title,
        company=row.company,
        location=row.location,
        apply_url=row.apply_url,
        status=row.status,  # type: ignore[arg-type]
        status_label=STATUS_LABELS[row.status],
        applied_on=row.applied_on,
        deadline=row.deadline,
        interview_at=row.interview_at,
        follow_up_on=row.follow_up_on,
        notes=row.notes,
        resume_version=_ref(versions.get(row.resume_version_id)) if row.resume_version_id else None,
        cover_letter=_ref(letters.get(row.cover_letter_id)) if row.cover_letter_id else None,
        resume_choice=row.resume_choice,  # type: ignore[arg-type]
        readiness=readiness(row, version, letter, has_resume_file),
        prep_run_id=row.prep_run_id,
        job_status=job.status if job else None,
        match_score=scores.get(row.job_id) if row.job_id else None,
        created_at=as_utc(row.created_at),  # type: ignore[arg-type]
        updated_at=as_utc(row.updated_at),  # type: ignore[arg-type]
        **_flags(row, today),
    )


def _context(db: Session, rows: list[Application]):
    job_ids = [r.job_id for r in rows if r.job_id]
    version_ids = [r.resume_version_id for r in rows if r.resume_version_id]
    letter_ids = [r.cover_letter_id for r in rows if r.cover_letter_id]
    jobs = {j.id: j for j in db.scalars(select(Job).where(Job.id.in_(job_ids)))} if job_ids else {}
    versions = (
        {v.id: v for v in db.scalars(select(ResumeVersion).where(ResumeVersion.id.in_(version_ids)))}
        if version_ids
        else {}
    )
    letters = (
        {c.id: c for c in db.scalars(select(CoverLetter).where(CoverLetter.id.in_(letter_ids)))}
        if letter_ids
        else {}
    )
    scores = {k: v.overall_score for k, v in match_service.summaries(db, job_ids).items()}
    return {
        "jobs": jobs,
        "versions": versions,
        "letters": letters,
        "scores": scores,
        "has_resume_file": original_resume(db) is not None,
    }


def original_resume(db: Session) -> Resume | None:
    """The resume your profile was built from, or the master resume."""
    profile = candidate_repository.get_profile(db)
    resume = (
        resume_repository.get(db, profile.source_resume_id) if profile and profile.source_resume_id else None
    )
    return resume or resume_repository.get_master(db)


def detail(db: Session, row: Application, *, today: date | None = None) -> ApplicationDetail:
    today = today or date.today()
    ctx = _context(db, [row])
    base = _out(row, today, **ctx)
    version = ctx["versions"].get(row.resume_version_id) if row.resume_version_id else None
    letter = ctx["letters"].get(row.cover_letter_id) if row.cover_letter_id else None
    versions, letters = [], []
    if row.job_id:
        versions = [
            _ref(v)
            for v in db.scalars(
                select(ResumeVersion)
                .where(ResumeVersion.job_id == row.job_id)
                .order_by(ResumeVersion.version.desc())
            )
        ]
        letters = [
            _ref(c)
            for c in db.scalars(
                select(CoverLetter)
                .where(CoverLetter.job_id == row.job_id)
                .order_by(CoverLetter.version.desc())
            )
        ]
    return ApplicationDetail(
        **base.model_dump(),
        events=[
            ApplicationEventOut(
                id=e.id,
                kind=e.kind,  # type: ignore[arg-type]
                from_status=e.from_status,  # type: ignore[arg-type]
                to_status=e.to_status,  # type: ignore[arg-type]
                message=e.message,
                created_at=as_utc(e.created_at),  # type: ignore[arg-type]
            )
            for e in reversed(row.events)
        ],
        suggestion=_suggestion(row, version, letter),
        resume_versions=[v for v in versions if v],
        cover_letters=[c for c in letters if c],
    )


_FAR = date.max


def list_applications(
    db: Session,
    *,
    statuses: list[str] | None = None,
    q: str = "",
    attention: bool = False,
    sort: str = "updated",
    order: str | None = None,
    today: date | None = None,
) -> ApplicationList:
    today = today or date.today()
    all_rows = list(db.scalars(select(Application)))
    counts = {s: 0 for s in STATUSES}
    for r in all_rows:
        counts[r.status] += 1

    rows = all_rows
    if statuses:
        rows = [r for r in rows if r.status in statuses]
    if q.strip():
        needle = normalise(q)
        rows = [r for r in rows if needle in normalise(f"{r.job_title} {r.company} {r.location} {r.notes}")]

    ctx = _context(db, rows)
    items = [_out(r, today, **ctx) for r in rows]
    if attention:
        soon = today + timedelta(days=SOON_DAYS)
        items = [
            i
            for i in items
            if i.follow_up_due
            or i.deadline_soon
            or i.deadline_passed
            or (i.interview_at is not None and today <= i.interview_at.date() <= soon)
        ]

    def nulls_last(value, reverse: bool):
        # Keeps missing dates at the end whichever way the list is sorted.
        return (value is None, value if value is not None else (_FAR if not reverse else date.min))

    keys = {
        "updated": (lambda i: i.updated_at, "desc"),
        "created": (lambda i: i.created_at, "desc"),
        "deadline": (lambda i: i.deadline, "asc"),
        "follow_up": (lambda i: i.follow_up_on, "asc"),
        "applied": (lambda i: i.applied_on, "desc"),
        "interview": (lambda i: i.interview_at.date() if i.interview_at else None, "asc"),
        "company": (lambda i: (i.company.lower(), i.job_title.lower()), "asc"),
        "status": (lambda i: STATUSES.index(i.status), "asc"),
    }
    key, default = keys.get(sort, keys["updated"])
    direction = order if order in ("asc", "desc") else default
    reverse = direction == "desc"
    if sort in ("deadline", "follow_up", "applied", "interview"):
        present = sorted((i for i in items if key(i) is not None), key=key, reverse=reverse)
        items = present + [i for i in items if key(i) is None]
    else:
        items.sort(key=key, reverse=reverse)
    return ApplicationList(items=items, total=len(items), counts=counts)


def refs_for_jobs(db: Session, jobs: list[Job]) -> dict[int, ApplicationRef]:
    """Which of these jobs (or other copies of the same listing) you are tracking."""
    if not jobs:
        return {}
    roots = {j.duplicate_of_id or j.id for j in jobs}
    members = db.execute(
        select(Job.id, Job.duplicate_of_id).where(or_(Job.id.in_(roots), Job.duplicate_of_id.in_(roots)))
    ).all()
    root_of = {job_id: (duplicate_of or job_id) for job_id, duplicate_of in members}
    by_root = {
        root_of[a.job_id]: a
        for a in db.scalars(select(Application).where(Application.job_id.in_(list(root_of))))
        if a.job_id in root_of
    }
    out: dict[int, ApplicationRef] = {}
    for j in jobs:
        a = by_root.get(j.duplicate_of_id or j.id)
        if a is not None:
            out[j.id] = ApplicationRef(id=a.id, status=a.status, status_label=STATUS_LABELS[a.status])  # type: ignore[arg-type]
    return out


# Public names for other services (the batch preparation runner).
existing_for_job = _existing_for_job
add_event = _event
