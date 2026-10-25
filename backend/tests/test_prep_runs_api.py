"""Preparing applications in the background: choosing jobs, the steps, stop and continue."""

from __future__ import annotations

import json
import threading
import time

import httpx
import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.models import Application, CandidateProfile, CoverLetter, Job, PrepRun, Resume, ResumeVersion
from app.services.llm_service import LLMService
from tests.tailoring_fixtures import JOB_DESCRIPTION, RESUME_TEXT, profile

ANSWERS = {
    "bullets": [{"index": 0, "text": "Built REST services with Python and FastAPI for internal reporting"}],
    "summary": "Graduate software engineer who builds backend services in Python, FastAPI and PostgreSQL.",
    "greeting": "Dear Hiring Manager,",
    "paragraphs": [
        "I am applying for this role.",
        "During my internship at Northwind Analytics I built REST services in Python and FastAPI.",
        "Thank you for considering my application.",
    ],
    "closing": "Kind regards,",
}


class FakeOllama:
    """Answers by schema; can be paused to hold a run mid-step, and counts calls."""

    def __init__(self, *, down: bool = False) -> None:
        self.down = down
        self.calls = 0
        self.hold = threading.Event()
        self.hold.set()  # not holding
        self.entered = threading.Event()

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if self.down:
            raise httpx.ConnectError("refused", request=request)
        if request.url.path == "/api/version":
            return httpx.Response(200, json={"version": "test"})
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": "test-model"}]})
        body = json.loads(request.content)
        self.calls += 1
        self.entered.set()
        self.hold.wait(10)
        keys = body.get("format", {}).get("properties", {})
        content = json.dumps({k: v for k, v in ANSWERS.items() if k in keys})
        return httpx.Response(200, json={"message": {"role": "assistant", "content": content}, "done": True})


JOBS = [
    # title, company, level, description, state
    ("Graduate Python Developer", "Harbour Analytics", "graduate", JOB_DESCRIPTION, "new"),
    ("Junior Backend Engineer", "Contoso", "junior", JOB_DESCRIPTION, "new"),
    ("Python Developer Intern", "Fabrikam", "internship", JOB_DESCRIPTION, "new"),
    ("Graduate Data Engineer", "Adatum", "graduate", JOB_DESCRIPTION, "dismissed"),
    (
        "Senior Java Architect",
        "Litware",
        "senior",
        "Requirements\n• Java\n• Spring\n• Kubernetes\n• 10 years",
        "new",
    ),
]


@pytest.fixture
def make_app(tmp_path):
    clients: list[TestClient] = []

    def factory(*, ollama: FakeOllama | None = None, with_profile: bool = True, jobs=JOBS):
        ollama = ollama or FakeOllama()
        settings = Settings(
            _env_file=None, data_dir=tmp_path / f"data{len(clients)}", ollama_model="test-model"
        )
        llm = LLMService(
            "http://ollama.test",
            "test-model",
            timeout=5,
            health_timeout=1,
            transport=httpx.MockTransport(ollama),
        )
        client = TestClient(create_app(settings, llm_service=llm))
        client.__enter__()
        client.ollama = ollama  # type: ignore[attr-defined]
        clients.append(client)
        db = client.app.state.session_factory()
        for n, (title, company, level, description, state) in enumerate(jobs, start=1):
            db.add(
                Job(
                    source="greenhouse",
                    source_job_id=str(n),
                    title=title,
                    company=company,
                    location="London, United Kingdom",
                    country="United Kingdom",
                    work_mode="hybrid",
                    experience_level=level,
                    description=description,
                    dedup_key=f"k{n}",
                    tags=[],
                    visa_mentions=[],
                    user_state=state,
                    apply_url=f"https://boards.greenhouse.io/acme/jobs/{n}",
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
        client.ollama = ollama  # type: ignore[attr-defined]
        return client

    yield factory
    for c in clients:
        c.app.state.prep_runner.request_stop()
        c.ollama.hold.set()  # type: ignore[attr-defined]
        c.app.state.prep_runner.wait(10)
        c.__exit__(None, None, None)


def wait_done(client) -> dict:
    assert client.app.state.prep_runner.wait(30), "run didn't finish"
    return client.get("/api/prep-runs/current").json()


def wait_for(predicate, timeout: float = 10) -> None:
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if predicate():
            return
        time.sleep(0.05)
    raise AssertionError("timed out")


def counts(client) -> dict:
    db = client.app.state.session_factory()
    try:
        return {
            "applications": db.query(Application).count(),
            "versions": db.query(ResumeVersion).count(),
            "letters": db.query(CoverLetter).count(),
        }
    finally:
        db.close()


# ----------------------------------------------------------------------------- choosing jobs


def test_preview_picks_best_matches_and_leaves_out_the_rest(make_app):
    client = make_app()
    data = client.post("/api/prep-runs/preview", json={"min_score": 50, "limit": 10}).json()
    titles = [j["job_title"] for j in data["jobs"]]
    assert "Graduate Data Engineer" not in titles  # dismissed
    assert "Senior Java Architect" not in titles  # scores too low
    assert set(titles) == {"Graduate Python Developer", "Junior Backend Engineer", "Python Developer Intern"}
    scores = [j["match_score"] for j in data["jobs"]]
    assert scores == sorted(scores, reverse=True)

    only_graduate = client.post(
        "/api/prep-runs/preview", json={"min_score": 50, "levels": ["graduate"]}
    ).json()
    assert [j["job_title"] for j in only_graduate["jobs"]] == ["Graduate Python Developer"]
    assert len(client.post("/api/prep-runs/preview", json={"min_score": 50, "limit": 1}).json()["jobs"]) == 1

    client.post("/api/applications", json={"job_id": 1})
    after = client.post("/api/prep-runs/preview", json={"min_score": 50}).json()
    assert after["skipped_tracked"] == 1
    assert "Graduate Python Developer" not in [j["job_title"] for j in after["jobs"]]


def test_validation_and_preconditions(make_app):
    client = make_app(with_profile=False)
    assert client.post("/api/prep-runs", json={}).json()["error"]["code"] == "no_profile"
    for bad in (
        {"limit": 0},
        {"limit": 26},
        {"min_score": 101},
        {"resume_mode": "fancy"},
        {"levels": ["boss"]},
    ):
        assert client.post("/api/prep-runs", json=bad).status_code == 422, bad

    down = make_app(ollama=FakeOllama(down=True))
    response = down.post("/api/prep-runs", json={"min_score": 50})
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "ollama_not_ready"
    assert "untick" in response.json()["error"]["hint"].lower() or response.json()["error"]["hint"]

    response = down.post("/api/prep-runs", json={"min_score": 100, "use_ai": False})
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "no_matching_jobs"
    assert down.get("/api/prep-runs/current").json() is None


# ----------------------------------------------------------------------------- running


def test_prepares_tailored_resumes_and_letters(make_app):
    client = make_app()
    response = client.post("/api/prep-runs", json={"min_score": 50, "limit": 2})
    assert response.status_code == 201, response.text
    started = response.json()
    assert started["status"] in ("running", "completed") and started["total"] == 2

    run = wait_done(client)
    assert run["status"] == "completed"
    assert run["counts"]["done"] == 2 and run["counts"]["pending"] == 0
    assert run["message"] == "Finished: 2 of 2 ready to review."
    assert counts(client) == {"applications": 2, "versions": 2, "letters": 2}

    for item in run["items"]:
        assert item["status"] == "done"
        assert item["message"] == "Ready to review: tailored resume v1 and cover letter v1."
        app = client.get(f"/api/applications/{item['application_id']}").json()
        assert app["status"] == "resume_generated"
        assert app["resume_choice"] == "tailored"
        assert app["prep_run_id"] == run["id"]
        assert app["resume_version"]["status"] == "draft" and app["cover_letter"]["status"] == "draft"
        # Nothing is approved for you.
        assert app["readiness"]["state"] == "needs_review"
        assert app["readiness"]["resume"] == "draft" and app["readiness"]["letter"] == "draft"
        assert len(app["readiness"]["todo"]) == 2
        assert "prepared by the assistant" in app["events"][0]["message"]

    # A second run skips the jobs already prepared.
    second = client.post("/api/prep-runs", json={"min_score": 50, "limit": 5})
    assert second.status_code == 201
    run2 = wait_done(client)
    assert [i["job_title"] for i in run2["items"]] == ["Python Developer Intern"] or run2["total"] == 1


def test_original_resume_without_letters_is_ready_straight_away(make_app):
    client = make_app()
    client.post("/api/prep-runs", json={"min_score": 50, "resume_mode": "original", "cover_letter": False})
    run = wait_done(client)
    assert run["counts"]["done"] == 3
    assert counts(client) == {"applications": 3, "versions": 0, "letters": 0}
    assert client.ollama.calls == 0  # nothing needed the model
    app = client.get(f"/api/applications/{run['items'][0]['application_id']}").json()
    assert app["status"] == "shortlisted" and app["resume_choice"] == "original"
    assert app["readiness"] == {"state": "ready", "resume": "ready", "letter": "none", "todo": []}
    assert run["items"][0]["message"] == "Ready to apply with your original resume."
    queue = client.get("/api/dashboard").json()["queue"]
    assert queue == {"needs_review": 0, "ready": 3, "run_status": "completed", "run_done": 3, "run_total": 3}


def test_without_ai_uses_templates(make_app):
    client = make_app(ollama=FakeOllama(down=True))
    client.post("/api/prep-runs", json={"min_score": 50, "limit": 1, "use_ai": False})
    run = wait_done(client)
    assert run["counts"]["done"] == 1
    assert "(template)" in run["items"][0]["message"]
    letter_id = client.get(f"/api/applications/{run['items'][0]['application_id']}").json()["cover_letter"][
        "id"
    ]
    assert client.get(f"/api/cover-letters/{letter_id}").json()["method"] == "template"


def test_stop_rolls_back_the_current_job_and_continue_finishes(make_app):
    ollama = FakeOllama()
    client = make_app(ollama=ollama)
    ollama.hold.clear()  # the first model call will wait
    run = client.post("/api/prep-runs", json={"min_score": 50, "limit": 3}).json()
    assert ollama.entered.wait(10)

    # Only one run at a time.
    assert client.post("/api/prep-runs", json={"min_score": 50}).json()["error"]["code"] == "prep_run_active"

    stopping = client.post(f"/api/prep-runs/{run['id']}/stop").json()
    assert stopping["status"] == "stopping"
    assert stopping["current"]["step"] == "Tailoring your resume"
    ollama.hold.set()  # let the in-flight call return; the next one is refused
    stopped = wait_done(client)
    assert stopped["status"] == "stopped"
    assert stopped["can_continue"] is True
    assert stopped["counts"]["pending"] == 3 and stopped["counts"]["done"] == 0
    # The half-prepared job left nothing behind.
    assert counts(client) == {"applications": 0, "versions": 0, "letters": 0}
    assert list((client.app.state.settings.data_dir / "generated").iterdir()) == []
    assert client.post(f"/api/prep-runs/{run['id']}/stop").status_code == 409

    resumed = client.post(f"/api/prep-runs/{run['id']}/continue")
    assert resumed.status_code == 200, resumed.text
    final = wait_done(client)
    assert final["status"] == "completed" and final["counts"]["done"] == 3
    assert counts(client) == {"applications": 3, "versions": 3, "letters": 3}
    assert client.post(f"/api/prep-runs/{run['id']}/continue").json()["error"]["code"] == "prep_run_finished"


def test_stop_between_jobs(make_app):
    client = make_app()
    client.post(
        "/api/prep-runs", json={"min_score": 50, "resume_mode": "original", "cover_letter": False, "limit": 3}
    )
    runner = client.app.state.prep_runner
    runner.request_stop()
    run = wait_done(client)
    assert run["status"] in ("stopped", "completed")
    assert run["counts"]["done"] + run["counts"]["pending"] == 3
    assert counts(client)["applications"] == run["counts"]["done"]


def test_ai_going_away_pauses_the_run(make_app):
    ollama = FakeOllama()
    client = make_app(ollama=ollama)
    ollama.hold.clear()
    run = client.post("/api/prep-runs", json={"min_score": 50, "limit": 2, "resume_mode": "original"}).json()
    assert ollama.entered.wait(10)
    ollama.down = True
    ollama.hold.set()
    stopped = wait_done(client)
    assert stopped["status"] == "stopped"
    assert "local AI stopped responding" in stopped["message"]
    # The call already in progress finished the first job; the second found the model gone.
    assert stopped["counts"]["done"] == 1 and stopped["counts"]["pending"] == 1
    assert counts(client)["applications"] == 1
    # Continuing checks the model first.
    assert client.post(f"/api/prep-runs/{run['id']}/continue").json()["error"]["code"] == "ollama_not_ready"


def test_jobs_tracked_meanwhile_are_skipped(make_app):
    ollama = FakeOllama()
    client = make_app(ollama=ollama)
    ollama.hold.clear()
    client.post("/api/prep-runs", json={"min_score": 50, "limit": 3})
    assert ollama.entered.wait(10)
    current = client.get("/api/prep-runs/current").json()
    later = [i for i in current["items"] if i["status"] == "pending"][-1]
    client.post("/api/applications", json={"job_id": later["job_id"]})
    ollama.hold.set()
    run = wait_done(client)
    skipped = next(i for i in run["items"] if i["job_id"] == later["job_id"])
    assert skipped["status"] == "skipped" and skipped["message"] == "Already in your tracker."


def test_restart_marks_running_runs_stopped(make_app, tmp_path):
    client = make_app()
    db = client.app.state.session_factory()
    run = PrepRun(status="running", criteria={"min_score": 50}, message="")
    db.add(run)
    db.commit()
    run_id = run.id
    db.close()
    settings = client.app.state.settings
    again = TestClient(create_app(settings, llm_service=client.app.state.llm_service))
    with again:
        data = again.get(f"/api/prep-runs/{run_id}").json()
        assert data["status"] == "stopped"
        assert "restarted" in data["message"]


def test_listing_and_not_found(make_app):
    client = make_app()
    assert client.get("/api/prep-runs").json() == []
    assert client.get("/api/prep-runs/99").status_code == 404
    client.post(
        "/api/prep-runs", json={"min_score": 50, "limit": 1, "resume_mode": "original", "cover_letter": False}
    )
    wait_done(client)
    assert len(client.get("/api/prep-runs").json()) == 1


def test_delete_everything_removes_runs(make_app):
    client = make_app()
    client.post(
        "/api/prep-runs", json={"min_score": 50, "limit": 1, "resume_mode": "original", "cover_letter": False}
    )
    wait_done(client)
    client.post("/api/data/delete", json={"scope": "everything", "confirm": "DELETE"})
    assert client.get("/api/prep-runs/current").json() is None


# ----------------------------------------------------------------------------- resume choice


def test_switching_resume_choice_changes_readiness(make_app):
    client = make_app()
    app = client.post("/api/applications", json={"job_id": 1}).json()
    assert app["resume_choice"] == "original" and app["readiness"]["state"] == "ready"
    switched = client.patch(f"/api/applications/{app['id']}", json={"resume_choice": "tailored"}).json()
    assert switched["readiness"]["resume"] == "missing"
    assert switched["readiness"]["state"] == "needs_review"
    assert "Sending a tailored resume" in switched["events"][0]["message"]
    assert client.patch(f"/api/applications/{app['id']}", json={"resume_choice": "other"}).status_code == 422
