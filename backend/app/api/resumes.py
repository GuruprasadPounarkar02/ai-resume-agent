from __future__ import annotations

from fastapi import APIRouter, Depends, File, Response, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.api.deps import get_app_settings, get_llm_service
from app.config import Settings
from app.database import get_db
from app.repositories import resume_repository
from app.schemas.resume import ParseResult, ResumeDetail, ResumeSummary
from app.services import resume_service
from app.services.llm_service import LLMService
from app.utils.security import UploadRejected

router = APIRouter(prefix="/api/resumes", tags=["resumes"])

MEDIA_TYPES = {
    "pdf": "application/pdf",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}


@router.post(
    "/upload",
    response_model=ResumeDetail,
    status_code=status.HTTP_201_CREATED,
    summary="Upload a PDF or DOCX resume and extract its text",
)
async def upload_resume(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> ResumeDetail:
    # Read at most one byte more than the limit so oversized files are rejected
    # without loading them fully into memory.
    data = await file.read(settings.max_upload_bytes + 1)
    if len(data) > settings.max_upload_bytes:
        raise UploadRejected(
            f"The file is larger than {settings.max_upload_size_mb} MB.",
            code="file_too_large",
            status_code=413,
        )
    resume = resume_service.store_upload(db, settings, file.filename, data)
    return resume_service.to_detail(resume)


@router.get("", response_model=list[ResumeSummary], summary="List uploaded resumes, newest first")
def list_resumes(db: Session = Depends(get_db)) -> list[ResumeSummary]:
    return [resume_service.to_summary(r) for r in resume_repository.list_resumes(db)]


@router.get("/{resume_id}", response_model=ResumeDetail, summary="A resume with its extracted text")
def get_resume(resume_id: int, db: Session = Depends(get_db)) -> ResumeDetail:
    return resume_service.to_detail(resume_service.get_resume_or_404(db, resume_id))


@router.post(
    "/{resume_id}/parse",
    response_model=ParseResult,
    summary="Read the resume with the local model and build a profile draft",
)
def parse_resume(
    resume_id: int,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
    llm: LLMService = Depends(get_llm_service),
) -> ParseResult:
    resume = resume_service.get_resume_or_404(db, resume_id)
    return resume_service.parse_resume(db, settings, llm, resume)


@router.post("/{resume_id}/make-master", response_model=ResumeSummary, summary="Use as the master resume")
def make_master(resume_id: int, db: Session = Depends(get_db)) -> ResumeSummary:
    resume = resume_service.get_resume_or_404(db, resume_id)
    return resume_service.to_summary(resume_service.make_master(db, resume))


@router.get("/{resume_id}/file", summary="Download the original uploaded file")
def download_file(
    resume_id: int, db: Session = Depends(get_db), settings: Settings = Depends(get_app_settings)
) -> FileResponse:
    resume = resume_service.get_resume_or_404(db, resume_id)
    path = resume_service.file_path(settings, resume)
    if not path.exists():
        raise resume_service.NotFound("The original file is missing from the data folder.")
    return FileResponse(
        path,
        media_type=MEDIA_TYPES[resume.file_type],
        filename=resume.original_filename,
        headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"},
    )


@router.delete("/{resume_id}", status_code=status.HTTP_204_NO_CONTENT, summary="Delete a resume and its file")
def delete_resume(
    resume_id: int, db: Session = Depends(get_db), settings: Settings = Depends(get_app_settings)
) -> Response:
    resume = resume_service.get_resume_or_404(db, resume_id)
    resume_service.delete_resume(db, settings, resume)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
