from __future__ import annotations

import io
import json
import os
import stat
from urllib.parse import unquote

from docx import Document

from tests.tailoring_fixtures import replies

GOOD = [
    "I am applying for the Graduate Python Developer role at Harbour Analytics.",
    "During my internship at Northwind Analytics I built REST services in Python and FastAPI for "
    "internal reporting.",
    "I also wrote unit tests that cut regressions by 30%.",
    "In my Inventory tracker project I stored stock levels in PostgreSQL and built dashboards.",
    "I am keen to learn Kubernetes as part of your team.",
    "Thank you for considering my application.",
]
BAD = {
    "I have deployed services on Kubernetes clusters.": "Kubernetes",
    "I led the platform work at Northwind Analytics.": "leadership",
    "I improved report speed by 70% using caching.": "70",
    "I also built a data pipeline for Contoso.": "Contoso",
    "As described in [project name], I care about quality.": "placeholder",
}
LETTER_REPLY = {
    "greeting": "Dear Harbour Analytics team,",
    "paragraphs": [
        f"{GOOD[0]} Harbour Analytics builds reporting tools, which is the kind of work I enjoy.",
        f"{GOOD[1]} {GOOD[2]} {list(BAD)[0]} {list(BAD)[1]}",
        f"{GOOD[3]} {list(BAD)[2]} {list(BAD)[3]} {list(BAD)[4]}",
        f"{GOOD[4]} {GOOD[5]}",
    ],
    "closing": "Kind regards,",
}


def letter_reply(**changes) -> list[str]:
    return [json.dumps({**LETTER_REPLY, **changes})]


def create(client, **body):
    response = client.post("/api/jobs/1/cover-letter", json=body or {"use_ai": True})
    assert response.status_code == 201, response.text
    return response.json()


def test_needs_a_profile(make_client):
    client = make_client(with_profile=False)
    response = client.post("/api/jobs/1/cover-letter", json={})
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "no_profile"


def test_unknown_job(make_client):
    assert make_client().post("/api/jobs/99/cover-letter", json={}).status_code == 404


def test_unsupported_sentences_are_removed(make_client):
    seen: list[dict] = []
    client = make_client(chat_replies=letter_reply(), seen=seen)
    letter = create(client)

    assert letter["method"] == "ai" and letter["model"] == "test-model"
    assert letter["status"] == "draft" and letter["version"] == 1
    assert letter["greeting"] == "Dear Harbour Analytics team,"
    assert letter["closing"] == "Kind regards,"
    assert letter["signature"] == "Alex Morgan"
    assert "Swansea, UK" in letter["contact"] and "alex.morgan@example.com" in letter["contact"]
    for sentence in GOOD:
        assert sentence in letter["body"]
    assert len(letter["body"].split("\n\n")) == 4

    removed = {r["sentence"]: " ".join(r["reasons"]) for r in letter["removed"]}
    assert set(removed) == set(BAD)
    for sentence, why in BAD.items():
        assert sentence not in letter["body"]
        assert why.lower() in removed[sentence].lower(), (sentence, removed[sentence])
    # What's left passes the checks.
    assert not [i for i in letter["issues"] if i["kind"] != "style"]
    assert letter["edited"] is False
    assert "job listing" in letter["employer_note"]

    # The listing is passed as untrusted data and the model is told what not to claim.
    prompt = seen[-1]["messages"][1]["content"]
    assert "<job_listing>" in prompt or "job_listing" in prompt
    assert "Built REST services for internal reporting" in prompt
    gaps = prompt.split("never claim them): ")[1]
    assert "Kubernetes" in gaps and "Python" not in gaps
    assert seen[-1]["format"]["properties"]["paragraphs"]


def test_coverage_lists_required_skills(make_client):
    client = make_client(chat_replies=letter_reply())
    letter = create(client)
    cov = letter["coverage"]
    assert {"Python", "FastAPI"} <= set(cov["mentioned"])
    assert "Docker" in cov["not_mentioned"]
    assert "Kubernetes" not in cov["mentioned"] + cov["not_mentioned"]


def test_bad_greeting_falls_back(make_client):
    client = make_client(chat_replies=letter_reply(greeting="Dear Ms Jane Pemberton,", closing=""))
    letter = create(client)
    assert letter["greeting"] == "Dear Hiring Manager,"
    assert letter["closing"] == "Kind regards,"


def test_ollama_unavailable(make_client):
    client = make_client(down=True)
    response = client.post("/api/jobs/1/cover-letter", json={"use_ai": True})
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "ollama_unavailable"
    assert client.get("/api/cover-letters").json() == []


def test_template_has_placeholders_that_block_approval(make_client):
    client = make_client()
    letter = create(client, use_ai=False)
    assert letter["method"] == "template" and letter["model"] is None
    assert "[" in letter["body"]
    assert "Northwind Analytics" in letter["body"]
    assert "built REST services" in letter["body"]
    assert any(i["kind"] == "placeholder" for i in letter["issues"])
    assert not [i for i in letter["issues"] if i["kind"] == "unsupported"], letter["issues"]

    response = client.post(f"/api/cover-letters/{letter['id']}/approve", json={})
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "letter_placeholders"
    assert client.get(f"/api/cover-letters/{letter['id']}/download").status_code == 409


def _save(client, letter, body):
    response = client.patch(
        f"/api/cover-letters/{letter['id']}",
        json={
            "greeting": letter["greeting"],
            "body": body,
            "closing": letter["closing"],
            "signature": letter["signature"],
        },
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_edit_is_rechecked_and_unsupported_needs_confirmation(make_client):
    client = make_client(chat_replies=letter_reply())
    letter = create(client)
    body = letter["body"] + "\n\n  I have five years of Kubernetes experience.  \r\n"
    edited = _save(client, letter, body)
    assert edited["edited"] is True
    assert edited["body"].endswith("I have five years of Kubernetes experience.")
    problems = [i for i in edited["issues"] if i["kind"] == "unsupported"]
    assert problems and all("Kubernetes" in i["sentence"] for i in problems)

    response = client.post(f"/api/cover-letters/{letter['id']}/approve", json={})
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "letter_unsupported_claims"

    response = client.post(f"/api/cover-letters/{letter['id']}/approve", json={"confirm_unsupported": True})
    assert response.status_code == 200
    assert response.json()["status"] == "approved"

    # Editing again puts it back to draft.
    again = _save(client, edited, letter["body"])
    assert again["status"] == "draft" and again["approved_at"] is None
    assert again["edited"] is False


def test_approve_and_download(make_client):
    client = make_client(chat_replies=letter_reply())
    letter = create(client)
    approved = client.post(f"/api/cover-letters/{letter['id']}/approve", json={}).json()
    assert approved["status"] == "approved" and approved["approved_at"]

    response = client.get(f"/api/cover-letters/{letter['id']}/download")
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    name = unquote(response.headers["content-disposition"])
    assert "Alex Morgan - Cover letter - Graduate Python Developer - Harbour Analytics.docx" in name

    doc = Document(io.BytesIO(response.content))
    text = [p.text for p in doc.paragraphs]
    assert text[0] == "Alex Morgan"
    assert "Dear Harbour Analytics team," in text
    assert GOOD[1] in "\n".join(text)
    assert text[-2:] == ["Kind regards,", "Alex Morgan"]
    assert not doc.tables

    files = list((client.settings.data_dir / "generated").iterdir())
    assert len(files) == 1
    assert stat.S_IMODE(os.stat(files[0]).st_mode) == 0o600

    client.delete(f"/api/cover-letters/{letter['id']}")
    assert not list((client.settings.data_dir / "generated").iterdir())
    assert client.get(f"/api/cover-letters/{letter['id']}").status_code == 404


def test_versions_and_listing(make_client):
    client = make_client(chat_replies=letter_reply() + letter_reply())
    first = create(client)
    second = create(client)
    third = create(client, use_ai=False)
    assert [first["version"], second["version"], third["version"]] == [1, 2, 3]
    listing = client.get("/api/cover-letters", params={"job_id": 1}).json()
    assert [x["version"] for x in listing] == [3, 2, 1]
    assert listing[0]["job_title"] == "Graduate Python Developer"
    assert listing[0]["word_count"] > 20
    assert client.get("/api/cover-letters", params={"job_id": 2}).json() == []


def test_uses_approved_tailored_resume(make_client):
    client = make_client(chat_replies=replies() + letter_reply())
    version = client.post("/api/jobs/1/optimise-resume", json={"use_ai": True}).json()
    client.post(f"/api/resume-versions/{version['id']}/approve")
    letter = create(client)
    assert letter["resume_version_id"] == version["id"]

    response = client.post("/api/jobs/1/cover-letter", json={"use_ai": False, "resume_version_id": 999})
    assert response.status_code == 404


def test_validation(make_client):
    client = make_client()
    letter = create(client, use_ai=False)
    response = client.patch(
        f"/api/cover-letters/{letter['id']}",
        json={"greeting": "Hi", "body": "x" * 9000, "closing": "", "signature": ""},
    )
    assert response.status_code == 422
    assert client.get("/api/cover-letters/999").status_code == 404
