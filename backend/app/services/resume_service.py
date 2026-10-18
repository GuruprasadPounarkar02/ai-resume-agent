"""Resume storage, parsing and the candidate profile that is built from them.

Rules this module enforces:
- An uploaded file is written once under a random name and never modified.
- Every upload is a separate record; uploading a new resume never replaces an old one.
- A confirmed (user-reviewed) profile is never overwritten automatically.
"""

from __future__ import annotations

import hashlib
import logging
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy.orm import Session

from app.config import Settings
from app.errors import AppError
from app.models import CandidateProfile, Resume
from app.repositories import candidate_repository, resume_repository
from app.schemas.candidate import CandidateProfileData, NewerReading, ProfileOut
from app.schemas.resume import ParseResult, ResumeDetail, ResumeSummary
from app.services import profile_extractor
from app.services.llm_service import LLMService
from app.services.resume_parser import extract_text
from app.utils.security import (
    UploadRejected,
    detect_file_type,
    new_stored_filename,
    resolve_inside,
    safe_display_filename,
    write_private_file,
)
from app.utils.timeutil import as_utc

logger = logging.getLogger("careerpilot.resume")


class NotFound(AppError):
    status_code = 404
    code = "not_found"


# --------------------------------------------------------------------------- serialisation


def to_summary(resume: Resume) -> ResumeSummary:
    return ResumeSummary(
        id=resume.id,
        original_filename=resume.original_filename,
        file_type=resume.file_type,
        size_bytes=resume.size_bytes,
        page_count=resume.page_count,
        text_length=len(resume.extracted_text),
        parse_status=resume.parse_status,  # type: ignore[arg-type]
        parse_error=resume.parse_error,
        parsed_model=resume.parsed_model,
        parsed_at=resume.parsed_at,
        is_master=resume.is_master,
        created_at=resume.created_at,
    )


def to_detail(resume: Resume) -> ResumeDetail:
    parsed = CandidateProfileData.model_validate(resume.parsed_profile) if resume.parsed_profile else None
    return ResumeDetail(
        **to_summary(resume).model_dump(), extracted_text=resume.extracted_text, parsed_profile=parsed
    )


def get_resume_or_404(db: Session, resume_id: int) -> Resume:
    resume = resume_repository.get(db, resume_id)
    if resume is None:
        raise NotFound("That resume doesn't exist. It may have been deleted.")
    return resume


def file_path(settings: Settings, resume: Resume) -> Path:
    return resolve_inside(settings.uploads_dir, resume.stored_filename)


# --------------------------------------------------------------------------- upload


def store_upload(db: Session, settings: Settings, filename: str | None, data: bytes) -> Resume:
    if len(data) > settings.max_upload_bytes:
        raise UploadRejected(
            f"The file is larger than {settings.max_upload_size_mb} MB.",
            code="file_too_large",
            status_code=413,
            hint="Resumes are usually well under 1 MB. Remove large images and try again.",
        )
    display_name = safe_display_filename(filename)
    file_type = detect_file_type(data, display_name)

    sha256 = hashlib.sha256(data).hexdigest()
    existing = resume_repository.get_by_sha256(db, sha256)
    if existing is not None:
        raise AppError(
            f"You've already uploaded this file (as “{existing.original_filename}”).",
            code="duplicate_resume",
            status_code=409,
            hint="Pick it from your resume list instead.",
        )

    document = extract_text(data, file_type)

    stored = new_stored_filename(file_type)
    settings.uploads_dir.mkdir(parents=True, exist_ok=True)
    path = resolve_inside(settings.uploads_dir, stored)
    write_private_file(path, data)

    resume = Resume(
        original_filename=display_name,
        stored_filename=stored,
        file_type=file_type,
        size_bytes=len(data),
        sha256=sha256,
        page_count=document.page_count,
        extracted_text=document.text,
        parse_status="not_started",
        is_master=resume_repository.get_master(db) is None,
    )
    db.add(resume)
    try:
        db.commit()
    except Exception:
        db.rollback()
        path.unlink(missing_ok=True)
        raise
    db.refresh(resume)
    logger.info("resume_stored id=%s type=%s bytes=%d", resume.id, file_type, len(data))
    return resume


# --------------------------------------------------------------------------- parse


def parse_resume(db: Session, settings: Settings, llm: LLMService, resume: Resume) -> ParseResult:
    result = profile_extractor.extract_profile(
        llm,
        resume.extracted_text,
        max_chars=settings.max_resume_chars_for_llm,
        timeout=settings.ollama_extraction_timeout_seconds,
    )
    annotated = profile_extractor.annotate(result.profile, resume.extracted_text)
    error = " ".join(result.errors) if result.errors else None

    resume.parsed_profile = annotated.model_dump(mode="json")
    resume.parse_status = "parsed" if result.model_used and not result.errors else "partial"
    resume.parse_error = error[:500] if error else None
    resume.parsed_model = llm.model if result.model_used else None
    resume.parsed_at = datetime.now(UTC)

    profile_updated, note = False, None
    if resume.is_master:
        profile = candidate_repository.get_profile(db)
        if profile is None:
            db.add(CandidateProfile(source_resume_id=resume.id, status="draft", data=resume.parsed_profile))
            profile_updated = True
        elif profile.status == "draft":
            profile.data = resume.parsed_profile
            profile.source_resume_id = resume.id
            profile_updated = True
        else:
            note = (
                "Your confirmed profile was not changed. Use “Replace profile with this resume” "
                "if you want to start again from this extraction."
            )
    db.commit()
    db.refresh(resume)
    return ParseResult(resume=to_detail(resume), profile_updated=profile_updated, profile_note=note)


# --------------------------------------------------------------------------- master + delete


def make_master(db: Session, resume: Resume) -> Resume:
    resume_repository.set_master(db, resume)
    db.commit()
    db.refresh(resume)
    return resume


def delete_resume(db: Session, settings: Settings, resume: Resume) -> None:
    path = file_path(settings, resume)
    db.delete(resume)
    db.commit()
    path.unlink(missing_ok=True)
    logger.info("resume_deleted id=%s", resume.id)


# --------------------------------------------------------------------------- profile


def profile_out(db: Session) -> ProfileOut:
    profile = candidate_repository.get_profile(db)
    if profile is None:
        return ProfileOut(
            exists=False,
            status="none",
            source_resume_id=None,
            source_resume_filename=None,
            data=CandidateProfileData(),
            updated_at=None,
        )
    data = CandidateProfileData.model_validate(profile.data)
    source = resume_repository.get(db, profile.source_resume_id) if profile.source_resume_id else None
    master = resume_repository.get_master(db)
    newer: NewerReading | None = None
    if (
        master is not None
        and master.parsed_profile
        and master.parsed_at
        and master.parsed_profile != profile.data
    ):
        parsed_at = as_utc(master.parsed_at)
        updated_at = as_utc(profile.updated_at)
        if source is None or source.id != master.id:
            reason = "different_master"
        elif parsed_at and updated_at and parsed_at > updated_at:
            reason = "reread"
        else:
            reason = None
        if reason:
            newer = NewerReading(
                resume_id=master.id,
                resume_filename=master.original_filename,
                parsed_at=parsed_at,  # type: ignore[arg-type]
                reason=reason,  # type: ignore[arg-type]
            )
    return ProfileOut(
        exists=True,
        status=profile.status,  # type: ignore[arg-type]
        source_resume_id=source.id if source else None,
        source_resume_filename=source.original_filename if source else None,
        data=data,
        updated_at=profile.updated_at,
        unverified_skill_count=sum(1 for s in data.skills if not s.verified and not s.user_confirmed),
        newer_reading=newer,
    )


def save_profile(db: Session, data: CandidateProfileData) -> ProfileOut:
    """Save the user's reviewed profile. Evidence is recomputed against the source
    resume (or the master resume) so client-supplied evidence is never trusted."""
    profile = candidate_repository.get_profile(db)
    source = None
    if profile and profile.source_resume_id:
        source = resume_repository.get(db, profile.source_resume_id)
    source = source or resume_repository.get_master(db)
    annotated = profile_extractor.annotate(data, source.extracted_text if source else None)
    payload = annotated.model_dump(mode="json")
    if profile is None:
        profile = CandidateProfile(
            source_resume_id=source.id if source else None, status="confirmed", data=payload
        )
        db.add(profile)
    else:
        profile.data = payload
        profile.status = "confirmed"
        if source and not profile.source_resume_id:
            profile.source_resume_id = source.id
    db.commit()
    return profile_out(db)


def replace_profile_from_resume(db: Session, resume: Resume) -> ProfileOut:
    if not resume.parsed_profile:
        raise AppError(
            "This resume hasn't been read yet.",
            code="not_parsed",
            status_code=409,
            hint="Click “Read with AI” on the resume first.",
        )
    profile = candidate_repository.get_profile(db)
    if profile is None:
        db.add(CandidateProfile(source_resume_id=resume.id, status="draft", data=resume.parsed_profile))
    else:
        profile.data = resume.parsed_profile
        profile.source_resume_id = resume.id
        profile.status = "draft"
    db.commit()
    return profile_out(db)
