from __future__ import annotations

from fastapi import APIRouter, Depends, Request, status
from sqlalchemy.orm import Session

from app.api.deps import get_llm_service
from app.database import get_db
from app.schemas.prep import PrepCriteria, PrepPreview, PrepRunOut
from app.services import agent_service
from app.services import prep_service as service
from app.services.llm_service import LLMService

router = APIRouter(prefix="/api/prep-runs", tags=["prepare applications"])


def get_runner(request: Request) -> service.PrepRunner:
    return request.app.state.prep_runner


@router.post(
    "/preview", response_model=PrepPreview, summary="Which jobs a run with these settings would prepare"
)
def preview(criteria: PrepCriteria, db: Session = Depends(get_db)) -> PrepPreview:
    return service.preview(db, criteria)


@router.post(
    "",
    response_model=PrepRunOut,
    status_code=status.HTTP_201_CREATED,
    summary="Start preparing applications in the background (never submits anything)",
)
def start(
    criteria: PrepCriteria,
    request: Request,
    db: Session = Depends(get_db),
    llm: LLMService = Depends(get_llm_service),
    runner: service.PrepRunner = Depends(get_runner),
) -> PrepRunOut:
    agent_service.ensure_idle(request.app.state.agent_runner)
    return service.run_out(service.start(db, llm, runner, criteria))


@router.get("/current", response_model=PrepRunOut | None, summary="The latest run, if any")
def current(db: Session = Depends(get_db)) -> PrepRunOut | None:
    run = service.latest(db)
    return service.run_out(run) if run else None


@router.get("", response_model=list[PrepRunOut], summary="Recent runs")
def recent(db: Session = Depends(get_db)) -> list[PrepRunOut]:
    return [service.run_out(r) for r in service.recent(db)]


@router.get("/{run_id}", response_model=PrepRunOut, summary="One run")
def get_run(run_id: int, db: Session = Depends(get_db)) -> PrepRunOut:
    return service.run_out(service.get_or_404(db, run_id))


@router.post("/{run_id}/stop", response_model=PrepRunOut, summary="Stop before the next step")
def stop(
    run_id: int, db: Session = Depends(get_db), runner: service.PrepRunner = Depends(get_runner)
) -> PrepRunOut:
    return service.run_out(service.stop(db, runner, service.get_or_404(db, run_id)))


@router.post(
    "/{run_id}/continue", response_model=PrepRunOut, summary="Prepare the jobs a stopped run didn't reach"
)
def continue_run(
    run_id: int,
    request: Request,
    db: Session = Depends(get_db),
    llm: LLMService = Depends(get_llm_service),
    runner: service.PrepRunner = Depends(get_runner),
) -> PrepRunOut:
    agent_service.ensure_idle(request.app.state.agent_runner)
    return service.run_out(service.resume(db, llm, runner, service.get_or_404(db, run_id)))
