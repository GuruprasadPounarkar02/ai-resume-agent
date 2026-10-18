from __future__ import annotations

import time
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field

from app import __version__
from app.api.deps import get_app_settings, get_llm_service
from app.config import Settings
from app.database import check_database
from app.services.llm_service import LLMService

router = APIRouter(prefix="/api/health", tags=["health"])


class HealthOut(BaseModel):
    status: str
    app: str
    version: str
    environment: str
    database_ok: bool
    time: datetime


class OllamaStatusOut(BaseModel):
    base_url: str
    reachable: bool
    ready: bool
    version: str | None
    configured_model: str | None
    model_available: bool
    available_models: list[str]
    message: str
    hint: str | None
    runs_locally: bool = Field(default=True, description="Inference always runs on this machine via Ollama.")


class TestReply(BaseModel):
    reply: str = Field(description="A short greeting")


class OllamaTestOut(BaseModel):
    model: str
    reply: str
    seconds: float


@router.get("", response_model=HealthOut, summary="Backend and database health")
def health(request: Request, settings: Settings = Depends(get_app_settings)) -> HealthOut:
    db_ok = check_database(request.app.state.engine)
    return HealthOut(
        status="ok" if db_ok else "degraded",
        app=settings.app_name,
        version=__version__,
        environment=settings.app_env,
        database_ok=db_ok,
        time=datetime.now(UTC),
    )


@router.get(
    "/ollama", response_model=OllamaStatusOut, summary="Is Ollama running and is the model installed?"
)
def ollama_status(llm: LLMService = Depends(get_llm_service)) -> OllamaStatusOut:
    # Always 200: the body describes the state so the UI can explain it.
    return OllamaStatusOut(**llm.check_status().to_dict())


@router.post("/ollama/test", response_model=OllamaTestOut, summary="Send a tiny prompt to the local model")
def ollama_test(llm: LLMService = Depends(get_llm_service)) -> OllamaTestOut:
    started = time.perf_counter()
    result = llm.generate_structured(
        system="You are a connectivity check for a local application.",
        user='Reply with a JSON object whose "reply" field is a greeting of at most eight words.',
        schema=TestReply,
    )
    return OllamaTestOut(
        model=llm.model or "",
        reply=result.reply.strip()[:200],
        seconds=round(time.perf_counter() - started, 2),
    )
