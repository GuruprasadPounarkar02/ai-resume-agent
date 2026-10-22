from __future__ import annotations

import json
import sqlite3

from app.models import Job, JobSourceRequest
from app.schemas.settings import JobPreferences
from app.services import preferences
from tests.tailoring_fixtures import replies


def delete(client, scope: str, confirm: str = "DELETE"):
    return client.post("/api/data/delete", json={"scope": scope, "confirm": confirm})


def populate(client) -> dict:
    """A tailored resume (approved, with its DOCX), a template letter, an application with notes,
    one shortlisted job, one untracked job, and a recorded job-source request."""
    version = client.post("/api/jobs/1/optimise-resume", json={"use_ai": True}).json()
    client.post(f"/api/resume-versions/{version['id']}/approve")
    letter = client.post("/api/jobs/1/cover-letter", json={"use_ai": False}).json()
    app = client.post("/api/applications", json={"job_id": 1, "notes": "Recruiter is Sam"}).json()
    db = client.app.state.session_factory()
    for n, state in ((2, "shortlisted"), (3, "new"), (4, "dismissed")):
        db.add(
            Job(
                source="lever",
                source_job_id=str(n),
                title=f"Role {n}",
                company="Contoso",
                description="",
                dedup_key=f"k{n}",
                tags=[],
                visa_mentions=[],
                user_state=state,
            )
        )
    db.add(JobSourceRequest(source="reed", query_key="q"))
    preferences.save_job_preferences(db, JobPreferences(role_categories=["Data Engineer"]))
    db.commit()
    db.close()
    return {"version": version, "letter": letter, "app": app}


def test_summary(make_client):
    client = make_client(chat_replies=replies())
    populate(client)
    data = client.get("/api/data/summary").json()
    assert data["resumes"] == 1 and data["has_profile"] is True
    assert data["jobs"] == 4 and data["jobs_untracked"] == 2  # role 3 (new) and role 4 (dismissed)
    assert data["tailored_resumes"] == 1 and data["cover_letters"] == 1 and data["applications"] == 1
    assert data["generated"]["files"] == 1 and data["generated"]["bytes"] > 0
    assert data["database_bytes"] > 0
    assert data["data_folder"].endswith("data")


def test_export(make_client):
    client = make_client(chat_replies=replies())
    populate(client)
    response = client.get("/api/data/export")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/json")
    assert 'attachment; filename="careerpilot-export-' in response.headers["content-disposition"]
    assert response.headers["cache-control"] == "no-store"
    data = json.loads(response.content)
    assert data["format"] == "careerpilot-export" and data["format_version"] == 1
    assert data["profile"]["data"]["full_name"] == "Alex Morgan"
    assert data["settings"]["job_preferences"]["role_categories"] == ["Data Engineer"]
    assert "Northwind Analytics" in data["resumes"][0]["extracted_text"]
    assert data["applications"][0]["notes"] == "Recruiter is Sam"
    assert data["applications"][0]["history"][0]["kind"] == "created"
    assert "Alex Morgan" in data["tailored_resumes"][0]["text"]
    assert data["cover_letters"][0]["body"]
    # Jobs you've acted on, not the whole list.
    assert sorted(j["title"] for j in data["jobs"]) == ["Graduate Python Developer", "Role 2", "Role 4"]
    text = response.text.lower()
    assert "api_key" not in text and "app_key" not in text


def test_export_with_nothing_stored(make_client):
    client = make_client(with_profile=False)
    data = client.get("/api/data/export").json()
    assert data["profile"] is None and data["resumes"] == [] and data["applications"] == []


def test_delete_needs_the_word(make_client):
    client = make_client()
    for confirm in ("", "delete", "yes"):
        response = delete(client, "everything", confirm)
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "confirmation_required"
    assert delete(client, "nonsense").status_code == 422
    assert client.get("/api/data/summary").json()["resumes"] == 1


def test_delete_generated_files_recreates_on_download(make_client):
    client = make_client(chat_replies=replies())
    made = populate(client)
    generated = client.settings.data_dir / "generated"
    assert len(list(generated.iterdir())) == 1
    result = delete(client, "generated_files").json()
    assert result["files"] == 1
    assert list(generated.iterdir()) == []
    # Records stay; the DOCX is made again when downloaded.
    response = client.get(f"/api/resume-versions/{made['version']['id']}/download")
    assert response.status_code == 200
    assert len(list(generated.iterdir())) == 1


def test_delete_untracked_jobs(make_client):
    client = make_client(chat_replies=replies())
    populate(client)
    result = delete(client, "untracked_jobs").json()
    assert result["rows"]["jobs"] == 2
    titles = sorted(j["title"] for j in client.get("/api/jobs", params={"state": "all"}).json()["items"])
    assert "Role 3" not in titles and "Role 4" not in titles
    assert client.get("/api/jobs/1").status_code == 200  # tracked, with documents
    assert client.get("/api/data/summary").json()["jobs"] == 2


def test_delete_applications_keeps_documents(make_client):
    client = make_client(chat_replies=replies())
    made = populate(client)
    result = delete(client, "applications").json()
    assert result["rows"] == {"application_events": 1, "applications": 1}
    assert client.get("/api/applications").json()["total"] == 0
    assert client.get(f"/api/cover-letters/{made['letter']['id']}").status_code == 200


def test_delete_documents_unlinks_applications(make_client):
    client = make_client(chat_replies=replies())
    made = populate(client)
    assert client.get(f"/api/applications/{made['app']['id']}").json()["resume_version"] is not None
    result = delete(client, "documents").json()
    assert result["rows"]["tailored_resumes"] == 1 and result["rows"]["cover_letters"] == 1
    assert result["files"] == 1
    app = client.get(f"/api/applications/{made['app']['id']}").json()
    assert app["resume_version"] is None and app["cover_letter"] is None
    assert client.get("/api/resume-versions").json() == []


def test_delete_everything(make_client):
    client = make_client(chat_replies=replies())
    populate(client)
    uploads = client.settings.data_dir / "uploads"
    (uploads / "x.pdf").write_bytes(b"%PDF fake")
    result = delete(client, "everything").json()
    assert result["rows"]["resumes"] == 1 and result["rows"]["profiles"] == 1 and result["rows"]["jobs"] == 4
    summary = client.get("/api/data/summary").json()
    assert summary["resumes"] == 0 and summary["jobs"] == 0 and summary["applications"] == 0
    assert summary["has_profile"] is False
    assert summary["uploads"]["files"] == 0 and summary["generated"]["files"] == 0
    assert client.get("/api/settings").json()["job_preferences"]["role_categories"] != ["Data Engineer"]
    # Rate-limit records stay, so job sites' daily limits are still respected.
    db = client.app.state.session_factory()
    assert db.query(JobSourceRequest).count() == 1
    db.close()
    # The app still works afterwards.
    assert client.get("/api/dashboard").status_code == 200

    # Deleted text doesn't linger in the database file (it is compacted).
    raw = (client.settings.data_dir / "careerpilot.db").read_bytes()
    assert b"Recruiter is Sam" not in raw and b"Northwind" not in raw
    sqlite3.connect(client.settings.data_dir / "careerpilot.db").close()
