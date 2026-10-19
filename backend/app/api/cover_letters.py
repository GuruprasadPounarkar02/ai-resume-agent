from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Response, status
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.api.deps import get_app_settings, get_llm_service
from app.config import Settings
from app.database import get_db
from app.schemas.cover_letter import (
    CoverLetterApprove,
    CoverLetterCreate,
    CoverLetterDetail,
    CoverLetterSummary,
    CoverLetterUpdate,
)
from app.services import cover_letter_service as service
from app.services import job_search_service
from app.services.llm_service import LLMService

router = APIRouter(tags=["cover letters"])

DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


@router.post(
    "/api/jobs/{job_id}/cover-letter",
    response_model=CoverLetterDetail,
    status_code=status.HTTP_201_CREATED,
    summary="Draft a new cover letter for this job",
)
def create_cover_letter(
    job_id: int,
    payload: CoverLetterCreate | None = None,
    db: Session = Depends(get_db),
    llm: LLMService = Depends(get_llm_service),
    settings: Settings = Depends(get_app_settings),
) -> CoverLetterDetail:
    job = job_search_service.get_job_or_404(db, job_id)
    payload = payload or CoverLetterCreate()
    return service.create_letter(
        db, llm, settings, job, use_ai=payload.use_ai, resume_version_id=payload.resume_version_id
    )


@router.get("/api/cover-letters", response_model=list[CoverLetterSummary], summary="Cover letters")
def list_cover_letters(
    job_id: int | None = Query(None), db: Session = Depends(get_db)
) -> list[CoverLetterSummary]:
    return service.list_letters(db, job_id)


@router.get("/api/cover-letters/{letter_id}", response_model=CoverLetterDetail, summary="One cover letter")
def get_cover_letter(letter_id: int, db: Session = Depends(get_db)) -> CoverLetterDetail:
    return service.detail(service.get_or_404(db, letter_id))


@router.patch(
    "/api/cover-letters/{letter_id}",
    response_model=CoverLetterDetail,
    summary="Save your edits (puts an approved letter back to draft)",
)
def update_cover_letter(
    letter_id: int, payload: CoverLetterUpdate, db: Session = Depends(get_db)
) -> CoverLetterDetail:
    return service.detail(service.update_text(db, service.get_or_404(db, letter_id), payload))


@router.post(
    "/api/cover-letters/{letter_id}/approve",
    response_model=CoverLetterDetail,
    summary="Approve the cover letter (creates the DOCX)",
)
def approve_cover_letter(
    letter_id: int,
    payload: CoverLetterApprove | None = None,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> CoverLetterDetail:
    confirm = payload.confirm_unsupported if payload else False
    row = service.approve(db, settings, service.get_or_404(db, letter_id), confirm_unsupported=confirm)
    return service.detail(row)


@router.get("/api/cover-letters/{letter_id}/download", summary="Download the approved DOCX")
def download_cover_letter(
    letter_id: int, db: Session = Depends(get_db), settings: Settings = Depends(get_app_settings)
) -> FileResponse:
    path, filename = service.docx_for_download(db, settings, service.get_or_404(db, letter_id))
    return FileResponse(
        path,
        media_type=DOCX,
        filename=filename,
        headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"},
    )


@router.delete(
    "/api/cover-letters/{letter_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a cover letter",
)
def delete_cover_letter(
    letter_id: int, db: Session = Depends(get_db), settings: Settings = Depends(get_app_settings)
) -> Response:
    service.delete(db, settings, service.get_or_404(db, letter_id))
    return Response(status_code=status.HTTP_204_NO_CONTENT)
