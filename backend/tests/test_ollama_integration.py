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


def test_real_ollama_can_call_a_tool():
    """The AI agent needs a model with tool calling (for example qwen2.5:7b or llama3.1:8b)."""
    llm = LLMService.from_settings(Settings())
    tools = [
        {
            "type": "function",
            "function": {
                "name": "find_jobs",
                "description": "List saved jobs, best match first.",
                "parameters": {
                    "type": "object",
                    "properties": {"min_score": {"type": "integer", "description": "Lowest match score."}},
                },
            },
        }
    ]
    reply = llm.chat_with_tools(
        [
            {"role": "system", "content": "Use the tools to answer."},
            {"role": "user", "content": "List my saved jobs that score at least 70."},
        ],
        tools,
    )
    assert [c.name for c in reply.tool_calls] == ["find_jobs"], reply.content
