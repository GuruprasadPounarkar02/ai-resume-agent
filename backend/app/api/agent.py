from __future__ import annotations

from fastapi import APIRouter, Depends, Request, status
from sqlalchemy.orm import Session

from app.api.deps import get_llm_service
from app.database import get_db
from app.schemas.agent import AgentInfo, AgentRequest, AgentRunOut, AgentRunSummary
from app.services import agent_service as service
from app.services.llm_service import LLMService

router = APIRouter(prefix="/api/agent", tags=["AI agent"])


def get_runner(request: Request) -> service.AgentRunner:
    return request.app.state.agent_runner


@router.get("", response_model=AgentInfo, summary="What the agent can do: its tools and limits")
def agent_info(llm: LLMService = Depends(get_llm_service)) -> AgentInfo:
    return service.info(llm)


@router.post(
    "/runs",
    response_model=AgentRunOut,
    status_code=status.HTTP_201_CREATED,
    summary="Give the agent a goal; it works in the background (never approves or submits anything)",
)
def start(
    payload: AgentRequest,
    request: Request,
    db: Session = Depends(get_db),
    llm: LLMService = Depends(get_llm_service),
    runner: service.AgentRunner = Depends(get_runner),
) -> AgentRunOut:
    run = service.start(
        db,
        llm,
        runner,
        payload.goal,
        prep_busy=request.app.state.prep_runner.busy,
        previous_run_id=payload.previous_run_id,
        confirm_changes=payload.confirm_changes,
    )
    return service.run_out(db, run)


@router.post(
    "/runs/{run_id}/confirm",
    response_model=AgentRunOut,
    summary="Go ahead with a request that was waiting for you to check what it understood",
)
def confirm(
    run_id: int,
    request: Request,
    db: Session = Depends(get_db),
    llm: LLMService = Depends(get_llm_service),
    runner: service.AgentRunner = Depends(get_runner),
) -> AgentRunOut:
    run = service.confirm(
        db, llm, runner, service.get_or_404(db, run_id), prep_busy=request.app.state.prep_runner.busy
    )
    return service.run_out(db, run)


@router.get("/runs/current", response_model=AgentRunOut | None, summary="The latest run, with its steps")
def current(db: Session = Depends(get_db)) -> AgentRunOut | None:
    run = service.latest(db)
    return service.run_out(db, run) if run else None


@router.get("/runs", response_model=list[AgentRunSummary], summary="Recent runs")
def recent(db: Session = Depends(get_db)) -> list[AgentRunSummary]:
    return [service.summary_out(db, r) for r in service.recent(db)]


@router.get("/runs/{run_id}", response_model=AgentRunOut, summary="One run, with every step")
def get_run(run_id: int, db: Session = Depends(get_db)) -> AgentRunOut:
    return service.run_out(db, service.get_or_404(db, run_id))


@router.post("/runs/{run_id}/stop", response_model=AgentRunOut, summary="Stop before the next step")
def stop(
    run_id: int, db: Session = Depends(get_db), runner: service.AgentRunner = Depends(get_runner)
) -> AgentRunOut:
    return service.run_out(db, service.stop(db, runner, service.get_or_404(db, run_id)))
