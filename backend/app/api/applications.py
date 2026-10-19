from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.orm import Session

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
from app.services import application_service as service
from app.services import dashboard_service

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


@router.get("/api/dashboard", response_model=DashboardOut, summary="Dashboard numbers and lists")
def get_dashboard(db: Session = Depends(get_db)) -> DashboardOut:
    return dashboard_service.dashboard(db)
