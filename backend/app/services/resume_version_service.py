"""Creating, reviewing, approving and downloading tailored resume versions."""

from __future__ import annotations

import contextlib
import hashlib
import logging
import re
import time
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import Settings
from app.errors import AppError
from app.models import Job, ResumeVersion
from app.repositories import candidate_repository, resume_repository
from app.schemas.candidate import CandidateProfileData
from app.schemas.match import MatchOut
from app.schemas.tailoring import (
    Change,
    Omission,
    ResumeDocument,
    ResumeVersionDetail,
    ResumeVersionSummary,
)
from app.services import ats_checker, match_service, tailoring
from app.services.llm_service import LLMService
from app.services.resume_docx import render_docx
from app.services.resume_parser import extract_text
from app.utils.security import new_stored_filename, resolve_inside, write_private_file
from app.utils.timeutil import as_utc

logger = logging.getLogger("careerpilot.tailoring")


class VersionNotFound(AppError):
    status_code = 404
    code = "resume_version_not_found"


def generated_dir(settings: Settings) -> Path:
    path = settings.data_dir / "generated"
    path.mkdir(parents=True, exist_ok=True)
    return path


def get_or_404(db: Session, version_id: int) -> ResumeVersion:
    row = db.get(ResumeVersion, version_id)
    if row is None:
        raise VersionNotFound("That tailored resume doesn't exist.")
    return row


# ----------------------------------------------------------------------------- create


def create_version(
    db: Session, llm: LLMService, settings: Settings, job: Job, *, use_ai: bool
) -> ResumeVersionDetail:
    ctx = match_service.require_context(db)
    match = match_service.match_for(db, ctx, job)
    started = time.monotonic()
    plan = tailoring.plan_changes(
        ctx.data,
        ctx.resume_text,
        match,
        job_title=job.title,
        company=job.company,
        job_level=job.experience_level,
        llm=llm if use_ai else None,
        timeout=settings.ollama_timeout_seconds,
    )
    resume = resume_repository.get(db, ctx.profile.source_resume_id) if ctx.profile.source_resume_id else None
    resume = resume or resume_repository.get_master(db)
    number = (
        db.scalar(select(func.max(ResumeVersion.version)).where(ResumeVersion.job_id == job.id)) or 0
    ) + 1
    row = ResumeVersion(
        job_id=job.id,
        resume_id=resume.id if resume else None,
        version=number,
        job_title=job.title[:300],
        company=job.company[:200],
        status="draft",
        generation=plan.generation,
        generation_note=" ".join(plan.notes)[:1000],
        model=plan.model,
        profile_snapshot=ctx.data.model_dump(mode="json"),
        profile_updated_at=as_utc(ctx.profile.updated_at),
        master_section_order=tailoring.master_section_order(ctx.data, ctx.resume_text),
        match_snapshot=match.model_dump(mode="json"),
        changes=[c.model_dump(mode="json") for c in plan.changes],
        omissions=[o.model_dump(mode="json") for o in plan.omissions],
    )
    db.add(row)
    db.commit()
    logger.info(
        "resume_version_created job=%s version=%s changes=%d blocked=%d generation=%s seconds=%.1f",
        job.id,
        number,
        len(plan.changes),
        sum(1 for c in plan.changes if c.problems),
        plan.generation,
        time.monotonic() - started,
    )
    return detail(db, row)


# ----------------------------------------------------------------------------- read


def _profile(row: ResumeVersion) -> CandidateProfileData:
    return CandidateProfileData.model_validate(row.profile_snapshot)


def _changes(row: ResumeVersion) -> list[Change]:
    return [Change.model_validate(c) for c in row.changes]


def _match(row: ResumeVersion) -> MatchOut | None:
    return MatchOut.model_validate(row.match_snapshot) if row.match_snapshot else None


def document(row: ResumeVersion, *, apply: bool = True) -> ResumeDocument:
    return tailoring.assemble(_profile(row), _changes(row), row.master_section_order, apply=apply)


def _coverage(row: ResumeVersion, doc: ResumeDocument) -> int:
    return ats_checker.keyword_coverage(doc, _match(row)).coverage_percent


def summary(row: ResumeVersion) -> ResumeVersionSummary:
    changes = _changes(row)
    doc = document(row)
    return ResumeVersionSummary(
        id=row.id,
        job_id=row.job_id,
        job_title=row.job_title,
        company=row.company,
        version=row.version,
        status=row.status,  # type: ignore[arg-type]
        generation=row.generation,  # type: ignore[arg-type]
        generation_note=row.generation_note,
        model=row.model,
        changes_total=len(changes),
        changes_accepted=len(tailoring.active_changes(changes)),
        keyword_coverage=_coverage(row, doc),
        created_at=as_utc(row.created_at),  # type: ignore[arg-type]
        approved_at=as_utc(row.approved_at),
    )


def detail(db: Session, row: ResumeVersion) -> ResumeVersionDetail:
    profile = _profile(row)
    doc = document(row)
    data = render_docx(doc, title=f"{doc.name} — {row.job_title}")
    readback = extract_text(data, "docx").text
    ats = ats_checker.check(doc, profile, _match(row), readback)
    current = candidate_repository.get_profile(db)
    changed = bool(current and current.data != row.profile_snapshot)
    return ResumeVersionDetail(
        **summary(row).model_dump(),
        changes=_changes(row),
        omissions=[Omission.model_validate(o) for o in row.omissions],
        document=doc,
        master_document=document(row, apply=False),
        ats=ats,
        profile_changed_since=changed,
        based_on_profile_at=as_utc(row.profile_updated_at),
    )


def list_versions(db: Session, job_id: int | None = None) -> list[ResumeVersionSummary]:
    stmt = select(ResumeVersion).order_by(ResumeVersion.created_at.desc(), ResumeVersion.id.desc())
    if job_id is not None:
        stmt = stmt.where(ResumeVersion.job_id == job_id)
    return [summary(r) for r in db.scalars(stmt)]


# ----------------------------------------------------------------------------- review


def set_decisions(db: Session, row: ResumeVersion, decisions: dict[str, bool]) -> ResumeVersion:
    changes = _changes(row)
    known = {c.id: c for c in changes}
    unknown = [k for k in decisions if k not in known]
    if unknown:
        raise AppError(
            "Some of those changes don't belong to this resume.", code="unknown_change", status_code=422
        )
    for change_id, accepted in decisions.items():
        change = known[change_id]
        if accepted and change.problems:
            raise AppError(
                "That change can't be accepted because it claims something your resume doesn't support.",
                hint=change.problems[0],
                code="change_blocked",
                status_code=422,
            )
        change.accepted = accepted
    row.changes = [c.model_dump(mode="json") for c in changes]
    if row.status == "approved":
        row.status, row.approved_at = "draft", None  # changed after approval: needs approving again
    db.commit()
    return row


def approve(db: Session, settings: Settings, row: ResumeVersion) -> ResumeVersion:
    row.status = "approved"
    row.approved_at = datetime.now(UTC)
    _write_docx(settings, row)
    db.commit()
    return row


def _write_docx(settings: Settings, row: ResumeVersion) -> Path:
    doc = document(row)
    data = render_docx(doc, title=f"{doc.name} — {row.job_title}")
    digest = hashlib.sha256(doc.model_dump_json().encode()).hexdigest()
    folder = generated_dir(settings)
    if row.docx_filename and row.docx_hash == digest:
        path = resolve_inside(folder, row.docx_filename)
        if path.exists():
            return path
    _remove_file(settings, row)
    name = new_stored_filename("docx")
    path = resolve_inside(folder, name)
    write_private_file(path, data)
    row.docx_filename, row.docx_hash = name, digest
    return path


def docx_for_download(db: Session, settings: Settings, row: ResumeVersion) -> tuple[Path, str]:
    if row.status != "approved":
        raise AppError(
            "Approve this tailored resume before downloading it.",
            hint="Review the changes, then choose “Approve”.",
            code="not_approved",
            status_code=409,
        )
    path = _write_docx(settings, row)
    db.commit()
    return path, download_name(row)


def download_name(row: ResumeVersion) -> str:
    name = _profile(row).full_name or "Resume"
    parts = [name, row.job_title, row.company]
    text = " - ".join(p for p in parts if p)
    text = re.sub(r"[^\w .,()&'-]+", " ", text)
    text = " ".join(text.split())[:120] or "Resume"
    return f"{text}.docx"


def _remove_file(settings: Settings, row: ResumeVersion) -> None:
    if row.docx_filename:
        with contextlib.suppress(AppError):
            resolve_inside(generated_dir(settings), row.docx_filename).unlink(missing_ok=True)
        row.docx_filename = row.docx_hash = None


def delete(db: Session, settings: Settings, row: ResumeVersion) -> None:
    _remove_file(settings, row)
    db.delete(row)
    db.commit()
