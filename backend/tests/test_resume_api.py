"""Resume and profile endpoints, end to end through FastAPI with a fake Ollama."""

from __future__ import annotations

import json

from tests.conftest import make_llm
from tests.resume_fixtures import llm_reply, make_docx, make_pdf, make_scanned_pdf

PDF_TYPE = "application/pdf"


def upload(client, data: bytes, name: str = "resume.pdf", ctype: str = PDF_TYPE):
    return client.post("/api/resumes/upload", files={"file": (name, data, ctype)})


def ready_client(client_factory, reply: str | None = None):
    """A client whose fake model answers every section from one full reply."""
    return client_factory(make_llm(models=["test-model"], by_schema=json.loads(reply or llm_reply())))


# -- upload ---------------------------------------------------------------------


def test_upload_pdf_stores_file_and_text(client, settings):
    pdf = make_pdf()
    resp = upload(client, pdf, "Alex Resume.pdf")
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["original_filename"] == "Alex Resume.pdf"
    assert body["file_type"] == "pdf"
    assert body["is_master"] is True  # first upload becomes the master
    assert body["parse_status"] == "not_started"
    assert "Northwind Analytics" in body["extracted_text"]
    stored = list((settings.data_dir / "uploads").iterdir())
    assert len(stored) == 1 and stored[0].suffix == ".pdf"
    assert stored[0].name != "Alex Resume.pdf"  # stored under a random name
    assert stored[0].read_bytes() == pdf


def test_upload_docx(client):
    resp = upload(
        client,
        make_docx(),
        "cv.docx",
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    )
    assert resp.status_code == 201
    assert resp.json()["file_type"] == "docx"


def test_second_upload_is_new_record_and_not_master(client):
    first = upload(client, make_pdf()).json()
    second = upload(client, make_docx(), "v2.docx").json()
    assert second["id"] != first["id"]
    assert second["is_master"] is False
    assert len(client.get("/api/resumes").json()) == 2


def test_duplicate_upload_rejected(client):
    pdf = make_pdf()
    upload(client, pdf)
    resp = upload(client, pdf, "copy.pdf")
    assert resp.status_code == 409
    assert resp.json()["error"]["code"] == "duplicate_resume"


def test_scanned_pdf_rejected_with_ocr_message_and_nothing_stored(client, settings):
    resp = upload(client, make_scanned_pdf())
    assert resp.status_code == 422
    assert resp.json()["error"]["code"] == "ocr_required"
    assert list((settings.data_dir / "uploads").iterdir()) == []
    assert client.get("/api/resumes").json() == []


def test_unsupported_file_rejected(client):
    resp = upload(client, b"just some text", "notes.txt", "text/plain")
    assert resp.status_code == 400
    assert resp.json()["error"]["code"] == "unsupported_file_type"


def test_oversized_file_rejected(client_factory, settings):
    settings.max_upload_size_mb = 0  # anything non-empty is too big
    client = client_factory()
    resp = upload(client, make_pdf())
    assert resp.status_code == 413
    assert resp.json()["error"]["code"] == "file_too_large"


def test_path_traversal_filename_is_neutralised(client, settings):
    resp = upload(client, make_pdf(), "../../../../tmp/evil.pdf")
    assert resp.status_code == 201
    assert resp.json()["original_filename"] == "evil.pdf"
    assert len(list((settings.data_dir / "uploads").iterdir())) == 1


def test_download_returns_original_bytes(client):
    pdf = make_pdf()
    rid = upload(client, pdf, "Alex.pdf").json()["id"]
    resp = client.get(f"/api/resumes/{rid}/file")
    assert resp.status_code == 200
    assert resp.content == pdf
    assert resp.headers["content-type"] == "application/pdf"
    assert "Alex.pdf" in resp.headers["content-disposition"]


def test_missing_resume_404(client):
    resp = client.get("/api/resumes/999")
    assert resp.status_code == 404
    assert resp.json()["error"]["code"] == "not_found"


# -- parse -----------------------------------------------------------------------


def test_parse_creates_draft_profile_with_evidence(client_factory):
    client = ready_client(client_factory)
    rid = upload(client, make_pdf()).json()["id"]
    resp = client.post(f"/api/resumes/{rid}/parse")
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["profile_updated"] is True
    assert body["resume"]["parse_status"] == "parsed"
    assert body["resume"]["parsed_model"] == "test-model"

    profile = client.get("/api/profile").json()
    assert profile["exists"] and profile["status"] == "draft"
    assert profile["source_resume_id"] == rid
    data = profile["data"]
    assert data["full_name"] == "Alex Morgan"
    assert data["contact"]["email"] == "alex.morgan@example.com"
    assert data["experience"][0]["verified"] is True
    python = next(s for s in data["skills"] if s["name"] == "Python")
    assert python["verified"] and python["source_section"]


def test_parse_without_ollama_is_partial_but_useful(client_factory):
    client = client_factory(make_llm(down=True))
    rid = upload(client, make_pdf()).json()["id"]
    resp = client.post(f"/api/resumes/{rid}/parse")
    assert resp.status_code == 200
    body = resp.json()
    assert body["resume"]["parse_status"] == "partial"
    assert "Could not connect to Ollama" in body["resume"]["parse_error"]
    data = client.get("/api/profile").json()["data"]
    assert data["contact"]["email"] == "alex.morgan@example.com"
    assert any(s["name"] == "FastAPI" for s in data["skills"])
    # Layout rules still recover the role and its bullets, copied from the resume.
    job = data["experience"][0]
    assert (job["employer"], job["job_title"]) == ("Northwind Analytics", "AI Engineering Intern")
    assert job["verified"] is True
    assert "Built a FastAPI service exposing a PyTorch text classifier." in job["highlights"]


def test_parse_with_malformed_model_output_is_partial(client_factory):
    client = client_factory(make_llm(models=["test-model"], chat_replies=["not json"] * 10))
    rid = upload(client, make_pdf()).json()["id"]
    body = client.post(f"/api/resumes/{rid}/parse").json()
    assert body["resume"]["parse_status"] == "partial"
    assert "structured output" in body["resume"]["parse_error"]


def test_confirmed_profile_is_not_overwritten_by_reparse(client_factory):
    client = ready_client(client_factory)
    rid = upload(client, make_pdf()).json()["id"]
    client.post(f"/api/resumes/{rid}/parse")
    data = client.get("/api/profile").json()["data"]
    data["headline"] = "My own headline"
    assert client.put("/api/profile", json={"data": data}).json()["status"] == "confirmed"

    body = client.post(f"/api/resumes/{rid}/parse").json()
    assert body["profile_updated"] is False
    assert body["profile_note"]
    assert client.get("/api/profile").json()["data"]["headline"] == "My own headline"


def test_profile_flags_a_newer_reading_of_the_master_resume(client_factory):
    client = ready_client(client_factory)
    rid = upload(client, make_pdf()).json()["id"]
    client.post(f"/api/resumes/{rid}/parse")
    assert client.get("/api/profile").json()["newer_reading"] is None  # the draft is the reading

    data = client.get("/api/profile").json()["data"]
    data["headline"] = "My own headline"
    client.put("/api/profile", json={"data": data}).raise_for_status()
    assert client.get("/api/profile").json()["newer_reading"] is None  # saved after the reading

    client.post(f"/api/resumes/{rid}/parse")
    newer = client.get("/api/profile").json()["newer_reading"]
    assert newer["resume_id"] == rid and newer["reason"] == "reread"

    client.post(f"/api/profile/from-resume/{rid}").raise_for_status()
    assert client.get("/api/profile").json()["newer_reading"] is None

    # A different master resume with its own reading is also offered (once the profile is confirmed;
    # a draft simply follows the master).
    data = client.get("/api/profile").json()["data"]
    client.put("/api/profile", json={"data": data}).raise_for_status()
    second = upload(client, make_docx(), "v2.docx").json()["id"]
    client.post(f"/api/resumes/{second}/make-master").raise_for_status()
    client.post(f"/api/resumes/{second}/parse")
    newer = client.get("/api/profile").json()["newer_reading"]
    assert newer["resume_id"] == second and newer["reason"] == "different_master"


def test_non_master_parse_does_not_touch_profile(client_factory):
    client = ready_client(client_factory)
    first = upload(client, make_pdf()).json()["id"]
    client.post(f"/api/resumes/{first}/parse")
    second = upload(client, make_docx(), "v2.docx").json()["id"]
    body = client.post(f"/api/resumes/{second}/parse").json()
    assert body["profile_updated"] is False
    assert client.get("/api/profile").json()["source_resume_id"] == first


def test_replace_profile_from_resume(client_factory):
    client = ready_client(client_factory)
    first = upload(client, make_pdf()).json()["id"]
    client.post(f"/api/resumes/{first}/parse")
    second = upload(client, make_docx(), "v2.docx").json()["id"]
    client.post(f"/api/resumes/{second}/parse")
    resp = client.post(f"/api/profile/from-resume/{second}")
    assert resp.status_code == 200
    assert resp.json()["source_resume_id"] == second
    assert resp.json()["status"] == "draft"


def test_replace_profile_requires_parsed_resume(client):
    rid = upload(client, make_pdf()).json()["id"]
    resp = client.post(f"/api/profile/from-resume/{rid}")
    assert resp.status_code == 409


# -- master, delete, profile --------------------------------------------------------


def test_make_master_switches_master(client):
    first = upload(client, make_pdf()).json()["id"]
    second = upload(client, make_docx(), "v2.docx").json()["id"]
    assert client.post(f"/api/resumes/{second}/make-master").json()["is_master"] is True
    masters = [r["id"] for r in client.get("/api/resumes").json() if r["is_master"]]
    assert masters == [second]
    assert first != second


def test_delete_removes_file_and_keeps_confirmed_profile(client_factory, settings):
    client = ready_client(client_factory)
    rid = upload(client, make_pdf()).json()["id"]
    client.post(f"/api/resumes/{rid}/parse")
    data = client.get("/api/profile").json()["data"]
    client.put("/api/profile", json={"data": data})

    assert client.delete(f"/api/resumes/{rid}").status_code == 204
    assert list((settings.data_dir / "uploads").iterdir()) == []
    assert client.get(f"/api/resumes/{rid}").status_code == 404
    profile = client.get("/api/profile").json()
    assert profile["exists"] and profile["source_resume_id"] is None
    assert profile["data"]["full_name"] == "Alex Morgan"


def test_profile_empty_before_upload(client):
    body = client.get("/api/profile").json()
    assert body["exists"] is False and body["status"] == "none"


def test_saving_profile_recomputes_evidence(client_factory):
    client = ready_client(client_factory)
    rid = upload(client, make_pdf()).json()["id"]
    client.post(f"/api/resumes/{rid}/parse")
    data = client.get("/api/profile").json()["data"]
    data["skills"].append(
        {"name": "Kubernetes", "category": "cloud_devops", "verified": True, "evidence": "fake"}
    )
    data["skills"].append({"name": "Rust", "category": "programming_language", "user_confirmed": True})
    saved = client.put("/api/profile", json={"data": data}).json()
    skills = {s["name"]: s for s in saved["data"]["skills"]}
    assert skills["Kubernetes"]["verified"] is False  # client claim ignored
    assert skills["Kubernetes"]["evidence"] is None
    assert skills["Rust"]["user_confirmed"] and skills["Rust"]["warnings"] == []
    assert saved["unverified_skill_count"] == 1


def test_profile_validation_errors(client):
    resp = client.put("/api/profile", json={"data": {"skills": [{"name": ""}]}})
    assert resp.status_code == 422
    assert resp.json()["error"]["code"] == "validation_error"


def test_original_file_unchanged_after_parse_and_profile_edits(client_factory, settings):
    client = ready_client(client_factory)
    original = make_pdf()
    rid = upload(client, original).json()["id"]
    client.post(f"/api/resumes/{rid}/parse")
    data = client.get("/api/profile").json()["data"]
    data["summary"] = "Edited"
    client.put("/api/profile", json={"data": data})
    assert client.get(f"/api/resumes/{rid}/file").content == original
