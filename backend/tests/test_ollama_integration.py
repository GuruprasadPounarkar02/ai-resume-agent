"""Optional checks against a real local Ollama.

Skipped unless RUN_OLLAMA_TESTS=1. Uses OLLAMA_BASE_URL / OLLAMA_MODEL from
backend/.env, so run ``pytest -m ollama`` after configuring them.
"""

from __future__ import annotations

import os

import pytest
from pydantic import BaseModel

from app.config import Settings
from app.services.llm_service import LLMService

pytestmark = [
    pytest.mark.ollama,
    pytest.mark.skipif(os.getenv("RUN_OLLAMA_TESTS") != "1", reason="set RUN_OLLAMA_TESTS=1 to run"),
]


class Answer(BaseModel):
    capital: str


def test_real_ollama_status_and_structured_prompt():
    llm = LLMService.from_settings(Settings())
    status = llm.check_status()
    assert status.reachable, status.message
    assert status.model_available, status.message
    result = llm.generate_structured(
        system="Answer geography questions.", user="What is the capital of France?", schema=Answer
    )
    assert "paris" in result.capital.lower()
