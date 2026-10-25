from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request, Response, status
from sqlalchemy.orm import Session

from app.api.deps import get_app_settings
from app.config import Settings
from app.database import get_db
from app.schemas.application import (
    ApplicationCreate,
    ApplicationDetail,
    ApplicationList,
    ApplicationSort,
    ApplicationStatus,
    ApplicationUpdate,
    DashboardOut,
)
from app.schemas.apply import ApplyPackOut, FillReport
from app.services import application_service as service
from app.services import apply_service, dashboard_service
from app.services.browser_assistant import BrowserAssistant

router = APIRouter(tags=["applications"])


@router.get("/api/applications", response_model=ApplicationList, summary="Applications you are tracking")
def list_applications(
    status_: list[ApplicationStatus] = Query(default=[], alias="status"),
    q: str = Query("", max_length=200),
    attention: bool = Query(
        False, description="Only follow-ups due, deadlines close or passed, interviews soon"
    ),
    sort: ApplicationSort = "updated",
    order: str | None = Query(None, pattern="^(asc|desc)$"),
    db: Session = Depends(get_db),
) -> ApplicationList:
    return service.list_applications(
        db, statuses=list(status_), q=q, attention=attention, sort=sort, order=order
    )


@router.post(
    "/api/applications",
    response_model=ApplicationDetail,
    status_code=status.HTTP_201_CREATED,
    summary="Start tracking a job (never submits anything)",
)
def create_application(payload: ApplicationCreate, db: Session = Depends(get_db)) -> ApplicationDetail:
    return service.detail(db, service.create(db, payload))


@router.get("/api/applications/{application_id}", response_model=ApplicationDetail, summary="One application")
def get_application(application_id: int, db: Session = Depends(get_db)) -> ApplicationDetail:
    return service.detail(db, service.get_or_404(db, application_id))


@router.patch(
    "/api/applications/{application_id}",
    response_model=ApplicationDetail,
    summary="Update status, dates, notes or links",
)
def update_application(
    application_id: int, payload: ApplicationUpdate, db: Session = Depends(get_db)
) -> ApplicationDetail:
    row = service.update(db, service.get_or_404(db, application_id), payload)
    return service.detail(db, row)


@router.delete(
    "/api/applications/{application_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Stop tracking (the job, resumes and letters are kept)",
)
def delete_application(application_id: int, db: Session = Depends(get_db)) -> Response:
    service.delete(db, service.get_or_404(db, application_id))
    return Response(status_code=status.HTTP_204_NO_CONTENT)


def get_assistant(request: Request) -> BrowserAssistant:
    return request.app.state.browser_assistant


@router.get(
    "/api/applications/{application_id}/apply-pack",
    response_model=ApplyPackOut,
    summary="What the browser assistant would use for this application",
)
def apply_pack(
    application_id: int, db: Session = Depends(get_db), assistant: BrowserAssistant = Depends(get_assistant)
) -> ApplyPackOut:
    return apply_service.pack_summary(db, assistant, service.get_or_404(db, application_id))


@router.post(
    "/api/applications/{application_id}/fill",
    response_model=FillReport,
    summary="Open the application page in the assistant's browser and fill it (never submits)",
)
def fill_application(
    application_id: int,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
    assistant: BrowserAssistant = Depends(get_assistant),
) -> FillReport:
    return apply_service.fill(db, settings, assistant, service.get_or_404(db, application_id))


@router.get("/api/dashboard", response_model=DashboardOut, summary="Dashboard numbers and lists")
def get_dashboard(db: Session = Depends(get_db)) -> DashboardOut:
    return dashboard_service.dashboard(db)
