from __future__ import annotations

from fastapi import Request

from app.config import Settings
from app.services.llm_service import LLMService


def get_app_settings(request: Request) -> Settings:
    return request.app.state.settings


def get_llm_service(request: Request) -> LLMService:
    return request.app.state.llm_service
