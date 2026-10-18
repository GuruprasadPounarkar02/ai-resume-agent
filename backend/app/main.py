"""FastAPI application entry point.

Run from the ``backend`` directory with::

    uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app import __version__
from app.api import health, profiles, resumes
from app.api import settings as settings_api
from app.config import Settings, get_settings
from app.database import build_engine, build_session_factory, run_migrations
from app.errors import register_error_handlers
from app.services.llm_service import LLMService

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("careerpilot")


def create_app(settings: Settings | None = None, llm_service: LLMService | None = None) -> FastAPI:
    settings = settings or get_settings()
    settings.ensure_data_dirs()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if settings.auto_migrate:
            run_migrations(settings)
        logger.info(
            "startup env=%s ollama=%s model=%s",
            settings.app_env,
            settings.ollama_base_url,
            settings.ollama_model or "(not set)",
        )
        yield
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

    app.add_middleware(
        CORSMiddleware,
        allow_origins=[settings.frontend_url],
        allow_credentials=False,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["Content-Type"],
    )
    register_error_handlers(app)

    app.include_router(health.router)
    app.include_router(settings_api.router)
    app.include_router(resumes.router)
    app.include_router(profiles.router)
    return app


app = create_app()
