from __future__ import annotations

import json
from datetime import date

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy.orm import Session

from app.api.deps import get_app_settings
from app.config import Settings
from app.database import get_db
from app.schemas.data import DataSummary, DeleteRequest, DeleteResult
from app.services import agent_service, data_service, prep_service

router = APIRouter(prefix="/api/data", tags=["your data"])


@router.get("/summary", response_model=DataSummary, summary="What's stored, and how much space it uses")
def data_summary(
    db: Session = Depends(get_db), settings: Settings = Depends(get_app_settings)
) -> DataSummary:
    return data_service.summary(db, settings)


@router.get("/export", summary="Download everything as JSON (no files, no API keys)")
def export_data(db: Session = Depends(get_db), settings: Settings = Depends(get_app_settings)) -> Response:
    body = json.dumps(data_service.export(db, settings), indent=2, ensure_ascii=False)
    filename = f"careerpilot-export-{date.today().isoformat()}.json"
    return Response(
        content=body,
        media_type="application/json",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "no-store",
        },
    )


@router.post("/delete", response_model=DeleteResult, summary="Delete stored data (cannot be undone)")
def delete_data(
    payload: DeleteRequest,
    request: Request,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> DeleteResult:
    # Not while applications are being prepared or the agent works: they would keep writing to what's
    # being deleted.
    agent_service.ensure_idle(request.app.state.agent_runner)
    with prep_service.no_run_in_progress(db, request.app.state.prep_runner):
        return data_service.delete_data(db, settings, payload.scope, payload.confirm)
