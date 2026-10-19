from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Response, status
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.api.deps import get_app_settings, get_llm_service
from app.config import Settings
from app.database import get_db
from app.schemas.tailoring import DecisionsUpdate, OptimiseRequest, ResumeVersionDetail, ResumeVersionSummary
from app.services import job_search_service
from app.services import resume_version_service as service
from app.services.llm_service import LLMService

router = APIRouter(tags=["tailored resumes"])

DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


@router.post(
    "/api/jobs/{job_id}/optimise-resume",
    response_model=ResumeVersionDetail,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new tailored resume version for this job",
)
def optimise_resume(
    job_id: int,
    payload: OptimiseRequest | None = None,
    db: Session = Depends(get_db),
    llm: LLMService = Depends(get_llm_service),
    settings: Settings = Depends(get_app_settings),
) -> ResumeVersionDetail:
    job = job_search_service.get_job_or_404(db, job_id)
    use_ai = payload.use_ai if payload else True
    return service.create_version(db, llm, settings, job, use_ai=use_ai)


@router.get("/api/resume-versions", response_model=list[ResumeVersionSummary], summary="Tailored resumes")
def list_versions(
    job_id: int | None = Query(None), db: Session = Depends(get_db)
) -> list[ResumeVersionSummary]:
    return service.list_versions(db, job_id)


@router.get(
    "/api/resume-versions/{version_id}", response_model=ResumeVersionDetail, summary="One tailored resume"
)
def get_version(version_id: int, db: Session = Depends(get_db)) -> ResumeVersionDetail:
    return service.detail(db, service.get_or_404(db, version_id))


@router.patch(
    "/api/resume-versions/{version_id}",
    response_model=ResumeVersionDetail,
    summary="Accept or reject individual changes",
)
def update_version(
    version_id: int, payload: DecisionsUpdate, db: Session = Depends(get_db)
) -> ResumeVersionDetail:
    row = service.set_decisions(db, service.get_or_404(db, version_id), payload.decisions)
    return service.detail(db, row)


@router.post(
    "/api/resume-versions/{version_id}/approve",
    response_model=ResumeVersionDetail,
    summary="Approve the tailored resume (creates the DOCX)",
)
def approve_version(
    version_id: int, db: Session = Depends(get_db), settings: Settings = Depends(get_app_settings)
) -> ResumeVersionDetail:
    row = service.approve(db, settings, service.get_or_404(db, version_id))
    return service.detail(db, row)


@router.get("/api/resume-versions/{version_id}/download", summary="Download the approved DOCX")
def download_version(
    version_id: int, db: Session = Depends(get_db), settings: Settings = Depends(get_app_settings)
) -> FileResponse:
    path, filename = service.docx_for_download(db, settings, service.get_or_404(db, version_id))
    return FileResponse(
        path,
        media_type=DOCX,
        filename=filename,
        headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"},
    )


@router.delete(
    "/api/resume-versions/{version_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a tailored resume",
)
def delete_version(
    version_id: int, db: Session = Depends(get_db), settings: Settings = Depends(get_app_settings)
) -> Response:
    service.delete(db, settings, service.get_or_404(db, version_id))
    return Response(status_code=status.HTTP_204_NO_CONTENT)
