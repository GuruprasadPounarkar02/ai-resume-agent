"""Your data: what's stored, exporting it, and deleting it.

Everything lives in ``DATA_DIR`` (``backend/data`` by default): the SQLite database, uploaded
resumes and generated DOCX files. Deleting here removes rows and files for good; on SQLite the
database file is then compacted (VACUUM) so deleted text doesn't linger in free pages.

Requests already made to job sites (``job_source_requests``) are kept even when deleting
everything, so CareerPilot keeps respecting each site's daily limits.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import delete, func, select, text
from sqlalchemy.orm import Session

from app import __version__
from app.config import Settings
from app.errors import AppError
from app.models import (
    AgentRun,
    Application,
    ApplicationEvent,
    AppSetting,
    CandidateProfile,
    CoverLetter,
    Job,
    JobMatch,
    JobSearchRun,
    PrepRun,
    Resume,
    ResumeVersion,
)
from app.repositories import job_repository
from app.schemas.data import DataSummary, DeleteResult, DeleteScope, FolderUsage
from app.services import resume_version_service
from app.services.preferences import load_job_preferences, load_match_weights
from app.utils.timeutil import as_utc

logger = logging.getLogger("careerpilot.data")

CONFIRM_WORD = "DELETE"


def _folder(path: Path) -> FolderUsage:
    files = [p for p in path.iterdir() if p.is_file()] if path.exists() else []
    return FolderUsage(files=len(files), bytes=sum(p.stat().st_size for p in files))


def _database_bytes(settings: Settings) -> int | None:
    if not settings.is_sqlite:
        return None
    path = settings.data_dir / "careerpilot.db"
    url = settings.resolved_database_url
    if url.startswith("sqlite:///"):
        path = Path(url.removeprefix("sqlite:///"))
    return path.stat().st_size if path.exists() else None


def summary(db: Session, settings: Settings) -> DataSummary:
    def count(model) -> int:
        return db.scalar(select(func.count()).select_from(model)) or 0

    untracked = _untracked_jobs(db)
    return DataSummary(
        data_folder=str(settings.data_dir),
        resumes=count(Resume),
        has_profile=count(CandidateProfile) > 0,
        jobs=count(Job),
        jobs_untracked=db.scalar(select(func.count()).select_from(untracked.subquery())) or 0,
        tailored_resumes=count(ResumeVersion),
        cover_letters=count(CoverLetter),
        applications=count(Application),
        uploads=_folder(settings.uploads_dir),
        generated=_folder(resume_version_service.generated_dir(settings)),
        database_bytes=_database_bytes(settings),
    )


# ----------------------------------------------------------------------------- export


def _iso(value: datetime | None) -> str | None:
    value = as_utc(value)
    return value.isoformat() if value else None


def export(db: Session, settings: Settings) -> dict[str, Any]:
    """Everything you've entered or CareerPilot has produced for you, as plain JSON.

    Uploaded files and generated DOCX files aren't included (they're in the data folder);
    the text read from each resume is. API keys are never included.
    """
    profile = db.scalars(select(CandidateProfile)).first()
    jobs_by_id = {j.id: j for j in db.scalars(select(Job))}
    referenced = {
        *(a.job_id for a in db.scalars(select(Application)) if a.job_id),
        *(v.job_id for v in db.scalars(select(ResumeVersion)) if v.job_id),
        *(c.job_id for c in db.scalars(select(CoverLetter)) if c.job_id),
    }
    return {
        "format": "careerpilot-export",
        "format_version": 1,
        "app_version": __version__,
        "exported_at": datetime.now(UTC).isoformat(),
        "notes": [
            "Uploaded resume files and generated DOCX files are not included; they are in the data folder.",
            "API keys are never included.",
        ],
        "settings": {
            "job_preferences": load_job_preferences(db).model_dump(mode="json"),
            "match_weights": load_match_weights(db).model_dump(mode="json"),
        },
        "profile": (
            {
                "status": profile.status,
                "updated_at": _iso(profile.updated_at),
                "data": profile.data,
            }
            if profile
            else None
        ),
        "resumes": [
            {
                "id": r.id,
                "original_filename": r.original_filename,
                "file_type": r.file_type,
                "size_bytes": r.size_bytes,
                "is_master": r.is_master,
                "uploaded_at": _iso(r.created_at),
                "extracted_text": r.extracted_text,
            }
            for r in db.scalars(select(Resume).order_by(Resume.id))
        ],
        "applications": [
            {
                "id": a.id,
                "job_id": a.job_id,
                "job_title": a.job_title,
                "company": a.company,
                "location": a.location,
                "apply_url": a.apply_url,
                "status": a.status,
                "applied_on": a.applied_on.isoformat() if a.applied_on else None,
                "deadline": a.deadline.isoformat() if a.deadline else None,
                "interview_at": a.interview_at.isoformat() if a.interview_at else None,
                "follow_up_on": a.follow_up_on.isoformat() if a.follow_up_on else None,
                "notes": a.notes,
                "resume_choice": a.resume_choice,
                "resume_version_id": a.resume_version_id,
                "cover_letter_id": a.cover_letter_id,
                "created_at": _iso(a.created_at),
                "history": [
                    {
                        "at": _iso(e.created_at),
                        "kind": e.kind,
                        "from_status": e.from_status,
                        "to_status": e.to_status,
                        "message": e.message,
                    }
                    for e in a.events
                ],
            }
            for a in db.scalars(select(Application).order_by(Application.id))
        ],
        "tailored_resumes": [
            {
                "id": v.id,
                "job_id": v.job_id,
                "job_title": v.job_title,
                "company": v.company,
                "version": v.version,
                "status": v.status,
                "created_at": _iso(v.created_at),
                "approved_at": _iso(v.approved_at),
                "text": resume_version_service.document(v).plain_text(),
            }
            for v in db.scalars(select(ResumeVersion).order_by(ResumeVersion.id))
        ],
        "cover_letters": [
            {
                "id": c.id,
                "job_id": c.job_id,
                "job_title": c.job_title,
                "company": c.company,
                "version": c.version,
                "status": c.status,
                "created_at": _iso(c.created_at),
                "approved_at": _iso(c.approved_at),
                "greeting": c.greeting,
                "body": c.body,
                "closing": c.closing,
                "signature": c.signature,
            }
            for c in db.scalars(select(CoverLetter).order_by(CoverLetter.id))
        ],
        "agent_runs": [
            {
                "id": r.id,
                "goal": r.goal,
                "status": r.status,
                "understood": r.intent,
                "answer": r.answer,
                "created_at": _iso(r.created_at),
                "steps": [
                    {"kind": s.kind, "tool": s.tool, "status": s.status, "summary": s.summary}
                    for s in r.steps
                ],
            }
            for r in db.scalars(select(AgentRun).order_by(AgentRun.id))
        ],
        # Only the jobs you've acted on; the full job list can be searched again.
        "jobs": [
            {
                "id": j.id,
                "title": j.title,
                "company": j.company,
                "location": j.location,
                "source": j.source,
                "apply_url": j.apply_url,
                "source_url": j.source_url,
                "state": j.user_state,
                "first_seen_at": _iso(j.first_seen_at),
            }
            for j in sorted(jobs_by_id.values(), key=lambda j: j.id)
            if j.id in referenced or j.user_state != "new"
        ],
    }


# ----------------------------------------------------------------------------- delete


def _untracked_jobs(db: Session):
    """Jobs with no application, tailored resume or cover letter, that you haven't shortlisted."""
    return select(Job.id).where(
        Job.user_state != "shortlisted",
        ~select(Application.id).where(Application.job_id == Job.id).exists(),
        ~select(ResumeVersion.id).where(ResumeVersion.job_id == Job.id).exists(),
        ~select(CoverLetter.id).where(CoverLetter.job_id == Job.id).exists(),
    )


def _clear_folder(path: Path) -> int:
    removed = 0
    if path.exists():
        for p in path.iterdir():
            if p.is_file():
                p.unlink(missing_ok=True)
                removed += 1
    return removed


def _vacuum(db: Session, settings: Settings) -> None:
    if settings.is_sqlite:
        db.commit()
        with db.get_bind().connect() as conn:  # type: ignore[union-attr]
            conn.execution_options(isolation_level="AUTOCOMMIT").execute(text("VACUUM"))


def delete_data(db: Session, settings: Settings, scope: DeleteScope, confirm: str) -> DeleteResult:
    if confirm != CONFIRM_WORD:
        raise AppError(f"Type {CONFIRM_WORD} to confirm.", code="confirmation_required", status_code=422)
    generated = resume_version_service.generated_dir(settings)
    rows: dict[str, int] = {}
    files = 0

    def run(label: str, stmt) -> None:
        rows[label] = rows.get(label, 0) + (db.execute(stmt).rowcount or 0)

    if scope == "generated_files":
        files = _clear_folder(generated)
        db.execute(ResumeVersion.__table__.update().values(docx_filename=None, docx_hash=None))
        db.execute(CoverLetter.__table__.update().values(docx_filename=None, docx_hash=None))
    elif scope == "untracked_jobs":
        ids = list(db.scalars(_untracked_jobs(db)))
        # Copies of a kept job point at it; unlink them first so nothing dangles.
        db.execute(Job.__table__.update().where(Job.duplicate_of_id.in_(ids)).values(duplicate_of_id=None))
        run("job_matches", delete(JobMatch).where(JobMatch.job_id.in_(ids)))
        run("jobs", delete(Job).where(Job.id.in_(ids)))
        job_repository.forget_saved_results(db)
    elif scope == "applications":
        run("application_events", delete(ApplicationEvent))
        run("applications", delete(Application))
    elif scope == "documents":
        db.execute(Application.__table__.update().values(resume_version_id=None, cover_letter_id=None))
        run("cover_letters", delete(CoverLetter))
        run("tailored_resumes", delete(ResumeVersion))
        files = _clear_folder(generated)
    elif scope == "everything":
        run("agent_runs", delete(AgentRun))
        run("prep_runs", delete(PrepRun))
        run("application_events", delete(ApplicationEvent))
        run("applications", delete(Application))
        run("cover_letters", delete(CoverLetter))
        run("tailored_resumes", delete(ResumeVersion))
        run("job_matches", delete(JobMatch))
        db.execute(Job.__table__.update().values(duplicate_of_id=None))
        run("jobs", delete(Job))
        run("search_runs", delete(JobSearchRun))
        job_repository.forget_saved_results(db)
        run("profiles", delete(CandidateProfile))
        run("resumes", delete(Resume))
        run("settings", delete(AppSetting))
        files = _clear_folder(settings.uploads_dir) + _clear_folder(generated)
    db.commit()
    _vacuum(db, settings)
    logger.info("data_deleted scope=%s rows=%d files=%d", scope, sum(rows.values()), files)
    return DeleteResult(scope=scope, rows=rows, files=files)
