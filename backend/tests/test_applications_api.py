from __future__ import annotations

import json
from datetime import date, datetime, timedelta

from app.models import ApplicationEvent, Job, JobSearchRun
from app.schemas.application import ApplicationUpdate
from app.services import application_service
from tests.tailoring_fixtures import replies

TODAY = date.today()


def track(client, **body):
    response = client.post("/api/applications", json={"job_id": 1, **body})
    assert response.status_code == 201, response.text
    return response.json()


def patch(client, app_id, **body):
    return client.patch(f"/api/applications/{app_id}", json=body)


def add_job(client, **fields) -> int:
    db = client.app.state.session_factory()
    job = Job(
        source=fields.pop("source", "lever"),
        source_job_id=fields.pop("source_job_id", "2"),
        title=fields.pop("title", "Junior Data Engineer"),
        company=fields.pop("company", "Contoso"),
        location="Cardiff, United Kingdom",
        description="Build pipelines.",
        dedup_key=fields.pop("dedup_key", "k2"),
        tags=[],
        visa_mentions=[],
        **fields,
    )
    db.add(job)
    db.commit()
    job_id = job.id
    db.close()
    return job_id


def test_track_a_job(make_client):
    client = make_client()
    app = track(client)
    assert app["job_title"] == "Graduate Python Developer"
    assert app["company"] == "Harbour Analytics"
    assert app["status"] == "shortlisted" and app["status_label"] == "Shortlisted"
    assert app["applied_on"] is None
    assert app["job_status"] == "active"
    assert app["events"][0]["kind"] == "created"
    assert app["resume_version"] is None and app["cover_letter"] is None

    # The job shows it's tracked, and its own state is unchanged.
    job = client.get("/api/jobs/1").json()
    assert job["application"] == {"id": app["id"], "status": "shortlisted", "status_label": "Shortlisted"}
    assert job["user_state"] == "new"
    listing = client.get("/api/jobs").json()
    assert listing["items"][0]["application"]["id"] == app["id"]


def test_duplicates_are_refused(make_client):
    client = make_client()
    first = track(client)
    response = client.post("/api/applications", json={"job_id": 1})
    assert response.status_code == 409
    error = response.json()["error"]
    assert error["code"] == "application_exists"
    assert error["details"] == [{"field": "application_id", "message": str(first["id"])}]

    # The same listing from another source counts as the same job.
    dup = add_job(client, title="Graduate Python Developer", company="Harbour Analytics", duplicate_of_id=1)
    assert client.post("/api/applications", json={"job_id": dup}).status_code == 409
    assert client.get(f"/api/jobs/{dup}").json()["application"]["id"] == first["id"]

    # Manual entries are matched on company, title and location (ignoring case and spacing).
    manual = {"job_title": "ML Intern", "company": "Fabrikam", "location": "Remote"}
    assert client.post("/api/applications", json=manual).status_code == 201
    again = {"job_title": "ml  intern", "company": "FABRIKAM", "location": "remote"}
    assert client.post("/api/applications", json=again).status_code == 409
    other = {**manual, "location": "London"}
    assert client.post("/api/applications", json=other).status_code == 201


def test_manual_entry_needs_title_and_company(make_client):
    client = make_client()
    response = client.post("/api/applications", json={"job_title": "Analyst"})
    assert response.status_code == 422
    response = client.post(
        "/api/applications", json={"job_title": "Analyst", "company": "Acme", "apply_url": "acme.com/jobs"}
    )
    assert response.status_code == 422
    assert client.post("/api/applications", json={"job_id": 99}).status_code == 404


def test_applied_needs_confirmation(make_client):
    client = make_client()
    response = client.post("/api/applications", json={"job_id": 1, "status": "applied"})
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "confirm_applied_required"
    # A date alone isn't a confirmation.
    dated = {"job_id": 1, "status": "applied", "applied_on": "2026-10-01"}
    assert client.post("/api/applications", json=dated).status_code == 409
    assert client.get("/api/applications").json()["total"] == 0

    app = track(client)
    for status in ("applied", "assessment", "interview", "offer"):
        response = patch(client, app["id"], status=status)
        assert response.status_code == 409, status
    assert client.get(f"/api/applications/{app['id']}").json()["status"] == "shortlisted"

    # Earlier stages and closing it don't need confirming.
    assert patch(client, app["id"], status="ready_to_review").status_code == 200
    assert patch(client, app["id"], status="withdrawn").status_code == 200

    updated = patch(client, app["id"], status="applied", confirm_applied=True).json()
    assert updated["status"] == "applied"
    assert updated["applied_on"] == TODAY.isoformat()
    # Once applied, later stages don't ask again.
    assert patch(client, app["id"], status="interview").status_code == 200
    assert patch(client, app["id"], status="offer").json()["status_label"] == "Offer"

    # The application date is noted on the status change, not as a separate entry.
    assert updated["events"][0]["message"] == f"Withdrawn → Applied (applied {TODAY.day} {TODAY:%b %Y})"
    assert all(e["kind"] != "details" for e in updated["events"])
    statuses = [
        (e["from_status"], e["to_status"]) for e in reversed(updated["events"]) if e["kind"] == "status"
    ]
    assert statuses == [
        ("shortlisted", "ready_to_review"),
        ("ready_to_review", "withdrawn"),
        ("withdrawn", "applied"),
    ]


def test_confirmed_create_with_a_date(make_client):
    client = make_client()
    app = track(client, status="applied", confirm_applied=True, applied_on="2026-10-01")
    assert app["applied_on"] == "2026-10-01"
    events = app["events"]
    assert len(events) == 1 and events[0]["to_status"] == "applied"


def test_dates_notes_and_events(make_client):
    client = make_client()
    app = track(client)
    updated = patch(
        client,
        app["id"],
        deadline="2026-11-30",
        follow_up_on="2026-11-10",
        interview_at="2026-11-20T14:30:00+01:00",
        notes="  Spoke to the recruiter.  ",
    ).json()
    assert updated["deadline"] == "2026-11-30"
    assert updated["follow_up_on"] == "2026-11-10"
    assert updated["interview_at"] == "2026-11-20T14:30:00"  # kept as the local time entered
    assert updated["notes"] == "Spoke to the recruiter."
    message = updated["events"][0]["message"]
    assert "Deadline set to 30 Nov 2026" in message
    assert "Follow-up set to 10 Nov 2026" in message
    assert "Interview set to 20 Nov 2026, 14:30" in message
    assert "Notes updated" in message

    cleared = patch(client, app["id"], follow_up_on=None).json()
    assert cleared["follow_up_on"] is None and cleared["deadline"] == "2026-11-30"
    assert cleared["events"][0]["message"] == "Follow-up cleared"

    # Sending nothing new records nothing.
    same = patch(client, app["id"], deadline="2026-11-30").json()
    assert len(same["events"]) == len(cleared["events"])

    assert patch(client, app["id"], notes="x" * 10001).status_code == 422
    assert patch(client, app["id"], status="hired").status_code == 422
    assert patch(client, app["id"], company="  ").status_code == 422


def test_links_and_suggestions(make_client):
    letter_reply = json.dumps(
        {
            "greeting": "Dear Hiring Manager,",
            "paragraphs": [
                "I am applying for the Graduate Python Developer role at Harbour Analytics.",
                "Thank you for considering my application.",
            ],
            "closing": "Kind regards,",
        }
    )
    client = make_client(chat_replies=replies() + [letter_reply])
    version = client.post("/api/jobs/1/optimise-resume", json={"use_ai": True}).json()
    client.post(f"/api/resume-versions/{version['id']}/approve")
    letter = client.post("/api/jobs/1/cover-letter", json={"use_ai": True}).json()

    app = track(client)
    # The approved resume is linked automatically; the draft letter isn't.
    assert app["resume_version"] == {"id": version["id"], "version": 1, "status": "approved"}
    assert app["cover_letter"] is None
    assert [v["id"] for v in app["resume_versions"]] == [version["id"]]
    assert [c["id"] for c in app["cover_letters"]] == [letter["id"]]
    assert app["suggestion"]["status"] == "resume_generated"

    client.post(f"/api/cover-letters/{letter['id']}/approve", json={"confirm_unsupported": True})
    linked = patch(client, app["id"], cover_letter_id=letter["id"]).json()
    assert linked["cover_letter"]["status"] == "approved"
    assert "Cover letter v1 linked" in linked["events"][0]["message"]
    assert linked["suggestion"]["status"] == "ready_to_review"
    # Suggestions are never applied for you.
    assert linked["status"] == "shortlisted"

    other_job = add_job(client)
    other = track(client, job_id=other_job)
    response = patch(client, other["id"], resume_version_id=version["id"])
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "wrong_resume_version"
    assert patch(client, other["id"], cover_letter_id=999).status_code == 404

    unlinked = patch(client, app["id"], resume_version_id=None).json()
    assert unlinked["resume_version"] is None


def test_deadline_comes_from_the_job(make_client):
    client = make_client()
    job_id = add_job(client, closing_date=TODAY + timedelta(days=3))
    app = track(client, job_id=job_id)
    assert app["deadline"] == (TODAY + timedelta(days=3)).isoformat()
    assert app["deadline_soon"] is True and app["deadline_passed"] is False


def test_filters_and_sorting(make_client):
    client = make_client()
    a = track(client, follow_up_on=(TODAY - timedelta(days=1)).isoformat(), notes="recruiter called")
    b = track(client, job_id=add_job(client), deadline=(TODAY + timedelta(days=20)).isoformat())
    c = client.post(
        "/api/applications",
        json={
            "job_title": "AI Intern",
            "company": "Adatum",
            "status": "applied",
            "confirm_applied": True,
            "applied_on": "2026-09-01",
            "deadline": (TODAY - timedelta(days=2)).isoformat(),
        },
    ).json()

    listing = client.get("/api/applications").json()
    assert listing["total"] == 3
    assert listing["counts"]["shortlisted"] == 2 and listing["counts"]["applied"] == 1
    assert [i["id"] for i in listing["items"]] == [c["id"], b["id"], a["id"]]  # most recently updated first

    by_status = client.get("/api/applications", params={"status": "applied"}).json()
    assert [i["id"] for i in by_status["items"]] == [c["id"]]
    assert by_status["counts"]["shortlisted"] == 2  # counts ignore filters
    several = client.get(
        "/api/applications", params=[("status", "applied"), ("status", "shortlisted")]
    ).json()
    assert several["total"] == 3

    assert [i["id"] for i in client.get("/api/applications", params={"q": "RECRUITER"}).json()["items"]] == [
        a["id"]
    ]
    assert [i["id"] for i in client.get("/api/applications", params={"q": "contoso"}).json()["items"]] == [
        b["id"]
    ]

    # Deadline: soonest first, missing dates last.
    by_deadline = client.get("/api/applications", params={"sort": "deadline"}).json()["items"]
    assert [i["id"] for i in by_deadline] == [c["id"], b["id"], a["id"]]
    reverse = client.get("/api/applications", params={"sort": "deadline", "order": "desc"}).json()["items"]
    assert [i["id"] for i in reverse] == [b["id"], c["id"], a["id"]]
    by_company = client.get("/api/applications", params={"sort": "company"}).json()["items"]
    assert [i["company"] for i in by_company] == ["Adatum", "Contoso", "Harbour Analytics"]
    by_status_order = client.get("/api/applications", params={"sort": "status"}).json()["items"]
    assert by_status_order[-1]["id"] == c["id"]

    # A passed deadline only matters before you apply.
    assert next(i for i in listing["items"] if i["id"] == c["id"])["deadline_passed"] is False
    needs = client.get("/api/applications", params={"attention": True}).json()["items"]
    assert [i["id"] for i in needs] == [a["id"]]
    assert needs[0]["follow_up_due"] is True

    assert client.get("/api/applications", params={"sort": "nonsense"}).status_code == 422
    assert client.get("/api/applications", params={"status": "hired"}).status_code == 422


def test_delete_keeps_the_job(make_client):
    client = make_client()
    app = track(client)
    assert client.delete(f"/api/applications/{app['id']}").status_code == 204
    assert client.get(f"/api/applications/{app['id']}").status_code == 404
    assert client.get("/api/jobs/1").json()["application"] is None
    db = client.app.state.session_factory()
    assert db.query(ApplicationEvent).count() == 0
    assert db.get(Job, 1) is not None
    db.close()
    # It can be tracked again.
    track(client)


def test_persists_across_restarts(make_client, tmp_path):
    client = make_client()
    app = track(client, notes="first")
    patch(client, app["id"], status="applied", confirm_applied=True)
    client.__exit__(None, None, None)
    from fastapi.testclient import TestClient

    from app.main import create_app

    again = TestClient(create_app(client.settings))
    with again:
        stored = again.get(f"/api/applications/{app['id']}").json()
        assert stored["status"] == "applied" and stored["notes"] == "first"


def test_service_uses_the_given_day(make_client):
    client = make_client()
    app = track(client)
    db = client.app.state.session_factory()
    row = application_service.get_or_404(db, app["id"])
    application_service.update(
        db, row, ApplicationUpdate(status="applied", confirm_applied=True), today=date(2026, 10, 5)
    )
    assert row.applied_on == date(2026, 10, 5)
    db.close()


# ----------------------------------------------------------------------------- dashboard


def test_dashboard_empty(make_client):
    client = make_client(with_profile=False)
    data = client.get("/api/dashboard").json()
    assert data["has_profile"] is False
    assert data["jobs"] == {"total": 1, "new_this_week": 1, "shortlisted": 0}
    assert data["applications"]["tracked"] == 0
    assert data["upcoming"] == [] and data["activity"] == []


def test_dashboard_counts(make_client):
    client = make_client()
    add_job(client, title="Graduate Python Developer", company="Harbour Analytics", duplicate_of_id=1)
    second = add_job(client, source_job_id="3", dedup_key="k3", user_state="shortlisted")
    add_job(
        client,
        source_job_id="4",
        dedup_key="k4",
        first_seen_at=datetime.now() - timedelta(days=30),  # noqa: DTZ005
    )

    a = track(
        client, interview_at=(datetime.now() + timedelta(days=2)).replace(hour=10, minute=0).isoformat()
    )  # noqa: DTZ005
    patch(client, a["id"], status="applied", confirm_applied=True)
    patch(client, a["id"], status="interview")
    patch(client, a["id"], status="rejected")
    b = track(
        client,
        job_id=second,
        deadline=(TODAY + timedelta(days=5)).isoformat(),
        follow_up_on=(TODAY - timedelta(days=1)).isoformat(),
    )
    client.post(
        "/api/applications",
        json={"job_title": "AI Intern", "company": "Adatum", "status": "offer", "confirm_applied": True},
    )

    db = client.app.state.session_factory()
    db.add(
        JobSearchRun(
            run_id="r1",
            source="remotive",
            status="ok",
            kept_count=12,
            new_count=4,
            finished_at=datetime.now(),
        )
    )  # noqa: DTZ005
    db.commit()
    db.close()

    data = client.get("/api/dashboard").json()
    assert data["has_profile"] is True
    assert data["jobs"] == {"total": 3, "new_this_week": 1, "shortlisted": 1}
    apps = data["applications"]
    assert apps["tracked"] == 3
    assert apps["by_status"]["rejected"] == 1 and apps["by_status"]["offer"] == 1
    assert apps["submitted"] == 2
    assert apps["interviews"] == 2  # reached interview before the rejection, and the offer
    assert apps["offers"] == 1
    assert apps["active"] == 1

    kinds = [(u["application_id"], u["kind"], u["overdue"]) for u in data["upcoming"]]
    assert (b["id"], "follow_up", True) in kinds
    assert (b["id"], "deadline", False) in kinds
    # Rejected applications drop off the upcoming list.
    assert all(u["application_id"] != a["id"] for u in data["upcoming"])

    texts = [x["text"] for x in data["activity"]]
    assert "Job search: 12 matching listings, 4 new" in texts
    assert any(t.endswith("now Rejected") for t in texts)
    assert any(t.startswith("Started tracking AI Intern at Adatum") for t in texts)
    assert all(x["link"] for x in data["activity"])
