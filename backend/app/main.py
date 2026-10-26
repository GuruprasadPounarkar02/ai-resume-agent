"""FastAPI application entry point.

Run from the ``backend`` directory with::

    uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app import __version__
from app.api import (
    agent,
    applications,
    cover_letters,
    data,
    health,
    jobs,
    prep_runs,
    profiles,
    resume_versions,
    resumes,
)
from app.api import settings as settings_api
from app.config import Settings, get_settings
from app.database import build_engine, build_session_factory, run_migrations
from app.errors import register_error_handlers
from app.middleware import install_security
from app.services import agent_service
from app.services.apply_service import clear_temp
from app.services.browser_assistant import BrowserAssistant
from app.services.job_search_service import make_client_factory
from app.services.job_sources import build_sources
from app.services.llm_service import LLMService
from app.services.prep_service import PrepRunner, recover

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
# httpx logs every request URL at INFO level. Job-source URLs can carry API keys
# (Adzuna's app_key), so keep httpx quiet: only warnings and errors.
logging.getLogger("httpx").setLevel(logging.WARNING)
logger = logging.getLogger("careerpilot")


def create_app(
    settings: Settings | None = None,
    llm_service: LLMService | None = None,
    job_transport: httpx.BaseTransport | None = None,
) -> FastAPI:
    """Build the app. Tests pass a fake LLM service and a fake HTTP transport for job
    sources so nothing leaves the machine."""
    settings = settings or get_settings()
    settings.ensure_data_dirs()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if settings.auto_migrate:
            run_migrations(settings)
        clear_temp(settings)
        with app.state.session_factory() as db:
            if recover(db, settings):
                logger.info("prep_runs_recovered")
            if agent_service.recover(db):
                logger.info("agent_runs_recovered")
        logger.info(
            "startup env=%s ollama=%s model=%s",
            settings.app_env,
            settings.ollama_base_url,
            settings.ollama_model or "(not set)",
        )
        yield
        app.state.prep_runner.request_stop()
        app.state.agent_runner.request_stop()
        app.state.prep_runner.wait(timeout=5)
        app.state.agent_runner.wait(timeout=5)
        app.state.browser_assistant.shutdown()
        app.state.engine.dispose()

    app = FastAPI(
        title="CareerPilot AI",
        version=__version__,
        description="Local-first AI job search and resume optimisation. "
        "All AI inference runs on your machine through Ollama.",
        lifespan=lifespan,
    )

    engine = build_engine(settings)
    app.state.settings = settings
    app.state.engine = engine
    app.state.session_factory = build_session_factory(engine)
    app.state.llm_service = llm_service or LLMService.from_settings(settings)
    app.state.job_sources = build_sources(settings)
    app.state.job_client_factory = make_client_factory(settings, job_transport)
    app.state.prep_runner = PrepRunner(app.state.session_factory, app.state.llm_service, settings)
    app.state.agent_runner = agent_service.AgentRunner(
        app.state.session_factory,
        app.state.llm_service,
        settings,
        app.state.job_sources,
        app.state.job_client_factory,
    )
    app.state.browser_assistant = BrowserAssistant(settings)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=[settings.frontend_url],
        allow_credentials=False,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["Content-Type"],
    )
    install_security(app, settings.allowed_hosts)
    register_error_handlers(app)

    app.include_router(health.router)
    app.include_router(settings_api.router)
    app.include_router(resumes.router)
    app.include_router(profiles.router)
    app.include_router(jobs.router)
    app.include_router(resume_versions.router)
    app.include_router(cover_letters.router)
    app.include_router(applications.router)
    app.include_router(data.router)
    app.include_router(prep_runs.router)
    app.include_router(agent.router)
    return app


app = create_app()
