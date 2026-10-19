from __future__ import annotations

import io

import pytest
from docx import Document
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.models import CandidateProfile, Job, Resume
from tests.conftest import make_llm
from tests.tailoring_fixtures import JOB_DESCRIPTION, RESUME_TEXT, profile, replies


@pytest.fixture
def make_client(tmp_path):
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


def create(client, **body):
    response = client.post("/api/jobs/1/optimise-resume", json=body or {"use_ai": True})
    assert response.status_code == 201, response.text
    return response.json()


def test_needs_a_profile(make_client):
    client = make_client(with_profile=False)
    response = client.post("/api/jobs/1/optimise-resume", json={})
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "no_profile"


def test_create_review_approve_and_download(make_client):
    client = make_client(chat_replies=replies())
    version = create(client)
    assert version["version"] == 1 and version["status"] == "draft"
    assert version["generation"] == "complete" and version["model"] == "test-model"
    assert version["job_title"] == "Graduate Python Developer"
    changes = {c["id"]: c for c in version["changes"]}
    blocked = [c for c in changes.values() if c["problems"]]
    assert len(blocked) == 3 and all(not c["accepted"] for c in blocked)
    assert version["changes_accepted"] == len(changes) - 3
    assert [o["item"] for o in version["omissions"]] == ["Kubernetes"]
    assert version["profile_changed_since"] is False

    # Tailored vs master documents
    tailored_text = str(version["document"])
    assert "Built REST services with Python and FastAPI for internal reporting" in tailored_text
    assert "Built REST services with Python and FastAPI" not in str(version["master_document"])

    # ATS report and keyword coverage
    ats = {c["key"]: c for c in version["ats"]["checks"]}
    assert ats["extraction"]["status"] == "pass"
    assert ats["contact"]["status"] == "pass"
    assert ats["dates"]["status"] == "pass"
    assert "no tool can guarantee" in version["ats"]["note"]
    keywords = version["ats"]["keywords"]
    assert "Python" in keywords["covered"] and "Kubernetes" in keywords["missing_other"]
    assert "SQL (as PostgreSQL)" in keywords["covered"]  # shown through a more specific skill

    # A blocked change can't be accepted.
    bad = client.patch(f"/api/resume-versions/{version['id']}", json={"decisions": {blocked[0]["id"]: True}})
    assert bad.status_code == 422 and bad.json()["error"]["code"] == "change_blocked"

    # Reject the summary: the original summary comes back.
    summary = next(c for c in changes.values() if c["kind"] == "summary")
    updated = client.patch(
        f"/api/resume-versions/{version['id']}", json={"decisions": {summary["id"]: False}}
    ).json()
    summary_section = next(s for s in updated["document"]["sections"] if s["key"] == "summary")
    assert summary_section["text"] == "Graduate software engineer focused on backend services."

    # Download needs approval first.
    assert client.get(f"/api/resume-versions/{version['id']}/download").status_code == 409
    approved = client.post(f"/api/resume-versions/{version['id']}/approve").json()
    assert approved["status"] == "approved" and approved["approved_at"]
    download = client.get(f"/api/resume-versions/{version['id']}/download")
    assert download.status_code == 200
    from urllib.parse import unquote

    assert "Alex Morgan - Graduate Python Developer - Harbour Analytics.docx" in unquote(
        download.headers["content-disposition"]
    )
    docx = Document(io.BytesIO(download.content))
    text = "\n".join(p.text for p in docx.paragraphs)
    assert "Built REST services with Python and FastAPI for internal reporting" in text
    assert "Wrote unit tests that cut regressions by 30%" in text  # blocked rewrite never used
    assert "45%" not in text and "Google" not in text and "Kubernetes" not in text
    assert "AI Engineering Intern, Northwind Analytics\tJun 2024 – Sep 2024" in text
    assert not docx.tables and not docx.inline_shapes
    stored = list((client.settings.data_dir / "generated").iterdir())
    assert len(stored) == 1 and oct(stored[0].stat().st_mode & 0o777) == "0o600"

    # Changing a decision after approval needs a new approval.
    again = client.patch(
        f"/api/resume-versions/{version['id']}", json={"decisions": {summary["id"]: True}}
    ).json()
    assert again["status"] == "draft" and again["approved_at"] is None


def test_versions_are_kept_and_master_is_never_changed(make_client):
    client = make_client(chat_replies=replies() + replies())
    first = create(client)
    second = create(client)
    assert (first["version"], second["version"]) == (1, 2)
    listing = client.get("/api/resume-versions", params={"job_id": 1}).json()
    assert [v["version"] for v in listing] == [2, 1]
    db = client.app.state.session_factory()
    assert db.query(Resume).one().extracted_text == RESUME_TEXT
    assert db.query(CandidateProfile).one().data == profile().model_dump(mode="json")
    db.close()

    client.post(f"/api/resume-versions/{first['id']}/approve")
    assert client.delete(f"/api/resume-versions/{first['id']}").status_code == 204
    assert list((client.settings.data_dir / "generated").iterdir()) == []
    assert client.get(f"/api/resume-versions/{first['id']}").status_code == 404
    assert [v["version"] for v in client.get("/api/resume-versions").json()] == [2]


def test_profile_change_is_flagged(make_client):
    client = make_client(chat_replies=replies())
    version = create(client)
    db = client.app.state.session_factory()
    row = db.query(CandidateProfile).one()
    data = dict(row.data)
    data["headline"] = "Backend developer"
    row.data = data
    db.commit()
    db.close()
    assert client.get(f"/api/resume-versions/{version['id']}").json()["profile_changed_since"] is True


def test_without_ollama_a_reordered_version_is_still_made(make_client):
    client = make_client(down=True)
    version = create(client)
    assert version["generation"] == "partial"
    assert "Could not connect to Ollama" in version["generation_note"]
    assert {c["kind"] for c in version["changes"]} <= {
        "skills_order",
        "projects_order",
        "bullet_order",
        "section_order",
    }


def test_without_ai_on_request(make_client):
    client = make_client(chat_replies=replies())
    version = create(client, use_ai=False)
    assert version["generation"] == "partial" and version["model"] is None


def test_unknown_change_and_version(make_client):
    client = make_client(chat_replies=replies())
    version = create(client)
    response = client.patch(f"/api/resume-versions/{version['id']}", json={"decisions": {"nope": True}})
    assert response.status_code == 422
    assert client.get("/api/resume-versions/999").status_code == 404
    assert client.post("/api/jobs/999/optimise-resume", json={}).status_code == 404
