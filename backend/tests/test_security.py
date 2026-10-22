"""Local-API protections, safe links, and what ends up in the logs."""

from __future__ import annotations

import json
import logging

import pytest

from app.models import Job
from app.utils.security import safe_http_url
from tests.conftest import make_llm
from tests.resume_fixtures import llm_reply, make_pdf
from tests.tailoring_fixtures import replies

EVIL = "http://evil.example"


# ----------------------------------------------------------------------------- host check


@pytest.mark.parametrize(
    "host", ["127.0.0.1:8000", "localhost:5173", "localhost", "[::1]:8000", "testserver"]
)
def test_local_hosts_are_served(client, host):
    response = client.get("/api/health", headers={"Host": host})
    assert response.status_code == 200


@pytest.mark.parametrize("host", ["evil.example", "evil.example:8000", "192.168.1.20:8000", ""])
def test_other_hosts_are_refused(client, host):
    """A site that points its own domain at 127.0.0.1 (DNS rebinding) sends its own name."""
    response = client.get("/api/health", headers={"Host": host})
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "invalid_host"


# ----------------------------------------------------------------------------- origin check


def test_changes_from_another_website_are_refused(make_client, settings):
    client = make_client()
    for origin in (EVIL, "null", "https://127.0.0.1.evil.example"):
        response = client.post("/api/applications", json={"job_id": 1}, headers={"Origin": origin})
        assert response.status_code == 403, origin
        assert response.json()["error"]["code"] == "forbidden_origin"
    assert client.get("/api/applications").json()["total"] == 0

    # A plain form post (no CORS preflight) can't upload a file either.
    response = client.post(
        "/api/resumes/upload",
        files={"file": ("cv.pdf", make_pdf(), "application/pdf")},
        headers={"Origin": EVIL},
    )
    assert response.status_code == 403
    assert [r["original_filename"] for r in client.get("/api/resumes").json()] == [
        "cv.pdf"
    ]  # only the seeded one
    assert list((settings.data_dir / "uploads").iterdir()) == []
    assert client.delete("/api/jobs/1", headers={"Origin": EVIL}).status_code == 403


def test_changes_from_careerpilot_are_allowed(make_client):
    client = make_client()
    for origin in ("http://127.0.0.1:5173", "http://localhost:5173", "http://127.0.0.1:8000"):
        response = client.post(
            "/api/applications",
            json={"job_title": f"Role {origin}", "company": "Acme"},
            headers={"Origin": origin},
        )
        assert response.status_code == 201, origin
    # No Origin header (curl, scripts, the tests) is fine too.
    assert client.post("/api/applications", json={"job_id": 1}).status_code == 201


def test_reading_from_another_website_gets_no_cors_permission(client):
    response = client.get("/api/health", headers={"Origin": EVIL})
    assert response.status_code == 200
    assert "access-control-allow-origin" not in response.headers


# ----------------------------------------------------------------------------- headers


def test_api_responses_are_not_cached_or_embeddable(client):
    response = client.get("/api/health")
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"
    assert response.headers["referrer-policy"] == "no-referrer"
    assert response.headers["cross-origin-resource-policy"] == "same-origin"
    assert "default-src 'none'" in response.headers["content-security-policy"]
    # Errors get them too.
    assert client.get("/api/nope").headers["cache-control"] == "no-store"


def test_api_docs_still_load(client):
    response = client.get("/docs")
    assert response.status_code == 200
    assert "content-security-policy" not in response.headers


# ----------------------------------------------------------------------------- links


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("https://boards.greenhouse.io/acme/jobs/1", "https://boards.greenhouse.io/acme/jobs/1"),
        ("http://example.com/apply?id=2", "http://example.com/apply?id=2"),
        ("  https://example.com  ", "https://example.com"),
        ("javascript:alert(1)", ""),
        ("JavaScript:alert(1)", ""),
        ("data:text/html,<script>alert(1)</script>", ""),
        ("//example.com/apply", ""),
        ("/jobs/1", ""),
        ("https://user:pass@example.com", ""),
        ("https://exa mple.com", ""),
        ("https://example.com/\napply", ""),
        ("", ""),
        (None, ""),
    ],
)
def test_safe_http_url(value, expected):
    assert safe_http_url(value) == expected


def test_unsafe_job_links_are_never_sent_to_the_browser(make_client):
    client = make_client()
    db = client.app.state.session_factory()
    job = db.get(Job, 1)
    job.apply_url = "javascript:alert(document.cookie)"
    job.source_url = "data:text/html,hi"
    db.commit()
    db.close()
    detail = client.get("/api/jobs/1").json()
    assert detail["apply_url"] == "" and detail["source_url"] == ""
    assert client.get("/api/jobs").json()["items"][0]["apply_url"] == ""
    tracked = client.post("/api/applications", json={"job_id": 1}).json()
    assert tracked["apply_url"] == ""


# ----------------------------------------------------------------------------- logs


PRIVATE = [
    "Northwind",
    "alex.morgan@example.com",
    "7700 900123",
    "alex-morgan-dev",
    "Distinction",
    "retrieval-augmented",
    "Reduced manual tagging",
    "Recruiter is Sam Patel",
]


def test_logs_never_contain_resume_text_or_notes(client_factory, make_client, caplog):
    caplog.set_level(logging.DEBUG)

    # Upload and read a resume with the (fake) local model, then build the profile.
    client = client_factory(make_llm(models=["test-model"], by_schema=json.loads(llm_reply())))
    resume = client.post(
        "/api/resumes/upload", files={"file": ("cv.pdf", make_pdf(), "application/pdf")}
    ).json()
    assert client.post(f"/api/resumes/{resume['id']}/parse").status_code == 200
    client.post(f"/api/profile/from-resume/{resume['id']}")
    client.delete(f"/api/resumes/{resume['id']}")

    # Tailor, write a letter and track an application with notes.
    other = make_client(chat_replies=replies())
    version = other.post("/api/jobs/1/optimise-resume", json={"use_ai": True}).json()
    other.post(f"/api/resume-versions/{version['id']}/approve")
    other.get(f"/api/resume-versions/{version['id']}/download")
    other.post("/api/jobs/1/cover-letter", json={"use_ai": False})
    app = other.post("/api/applications", json={"job_id": 1, "notes": "Recruiter is Sam Patel"}).json()
    other.patch(f"/api/applications/{app['id']}", json={"notes": "Recruiter is Sam Patel, call Friday"})
    other.get("/api/dashboard")

    assert caplog.records, "expected the app to log something"
    text = "\n".join(r.getMessage() for r in caplog.records)
    leaked = [p for p in PRIVATE if p.lower() in text.lower()]
    assert leaked == [], leaked
