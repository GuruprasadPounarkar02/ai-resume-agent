from __future__ import annotations

import json
from collections.abc import Callable, Iterator
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.services.llm_service import LLMService

OllamaHandler = Callable[[httpx.Request], httpx.Response]


def fake_ollama(
    *,
    models: list[str] | None = None,
    chat_replies: list[str] | None = None,
    chat_status: int = 200,
    down: bool = False,
    seen: list[dict] | None = None,
    by_schema: dict | None = None,
) -> httpx.MockTransport:
    """A stand-in for Ollama's HTTP API so tests never need a real model.

    ``chat_replies`` are returned in order. With ``by_schema`` the reply is built from
    that dict, keeping only the keys the requested JSON schema asks for — handy when
    the app reads a resume one section at a time.
    """
    replies = list(chat_replies or [])

    def handler(request: httpx.Request) -> httpx.Response:
        if down:
            raise httpx.ConnectError("connection refused", request=request)
        path = request.url.path
        if path == "/api/version":
            return httpx.Response(200, json={"version": "0.0-test"})
        if path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": m} for m in (models or [])]})
        if path == "/api/chat":
            body = json.loads(request.content)
            if seen is not None:
                seen.append(body)
            if chat_status != 200:
                return httpx.Response(chat_status, json={"error": "boom"})
            if by_schema is not None:
                keys = body.get("format", {}).get("properties", {})
                content = json.dumps({k: v for k, v in by_schema.items() if k in keys})
            else:
                content = replies.pop(0) if replies else ""
            return httpx.Response(
                200, json={"message": {"role": "assistant", "content": content}, "done": True}
            )
        return httpx.Response(404)

    return httpx.MockTransport(handler)


def make_llm(model: str | None = "test-model", **kwargs) -> LLMService:
    return LLMService(
        "http://ollama.test", model, timeout=5, health_timeout=1, transport=fake_ollama(**kwargs)
    )


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(
        _env_file=None,
        data_dir=tmp_path / "data",
        ollama_base_url="http://ollama.test",
        ollama_model="test-model",
    )


@pytest.fixture
def client_factory(settings: Settings) -> Iterator[Callable[[LLMService], TestClient]]:
    clients: list[TestClient] = []

    def factory(llm: LLMService | None = None) -> TestClient:
        app = create_app(settings, llm_service=llm or make_llm(models=["test-model:latest"]))
        client = TestClient(app)
        client.__enter__()  # runs lifespan → migrations
        clients.append(client)
        return client

    yield factory
    for c in clients:
        c.__exit__(None, None, None)


@pytest.fixture
def client(client_factory) -> TestClient:
    return client_factory()


@pytest.fixture
def make_client(tmp_path):
    """A client with one job (Harbour Analytics) and, by default, the fictional candidate's profile."""
    from app.models import CandidateProfile, Job, Resume
    from tests.tailoring_fixtures import JOB_DESCRIPTION, RESUME_TEXT, profile

    clients: list[TestClient] = []

    def factory(*, with_profile=True, **llm_kwargs) -> TestClient:
        settings = Settings(_env_file=None, data_dir=tmp_path / "data", ollama_model="test-model")
        llm = make_llm(models=["test-model"], **llm_kwargs)
        client = TestClient(create_app(settings, llm_service=llm))
        client.__enter__()
        clients.append(client)
        db = client.app.state.session_factory()
        db.add(
            Job(
                source="greenhouse",
                source_job_id="1",
                title="Graduate Python Developer",
                company="Harbour Analytics",
                location="London, United Kingdom",
                country="United Kingdom",
                work_mode="hybrid",
                experience_level="graduate",
                description=JOB_DESCRIPTION,
                dedup_key="k1",
                tags=[],
                visa_mentions=[],
            )
        )
        if with_profile:
            resume = Resume(
                original_filename="cv.pdf",
                stored_filename="x.pdf",
                file_type="pdf",
                size_bytes=1,
                sha256="a",
                extracted_text=RESUME_TEXT,
                is_master=True,
                parse_status="parsed",
            )
            db.add(resume)
            db.flush()
            db.add(
                CandidateProfile(
                    source_resume_id=resume.id, status="confirmed", data=profile().model_dump(mode="json")
                )
            )
        db.commit()
        db.close()
        client.settings = settings  # type: ignore[attr-defined]
        return client

    yield factory
    for c in clients:
        c.__exit__(None, None, None)
