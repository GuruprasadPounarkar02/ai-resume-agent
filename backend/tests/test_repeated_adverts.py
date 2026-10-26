"""One advert posted separately for many towns on the same site is shown as one job."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.models import Job
from app.services.job_normalizer import advert_fingerprint
from app.services.job_search_service import group_repeated_adverts
from tests.conftest import make_llm
from tests.job_fixtures import FakeJobSites, greenhouse_job
from tests.test_match_api import PREFS

TITLE = "Junior Python Developer"
GREENHOUSE = "https://boards-api.greenhouse.io/v1/boards/brightwave/jobs"

ADVERT = (
    "&lt;p&gt;Junior Python Developer – no experience needed. Looking for a career change? "
    "Our programme trains you in Python and cloud tools, then places you with a client.&lt;/p&gt;"
)
OTHER = (
    "&lt;p&gt;Join our platform team building reporting services in Python and FastAPI, "
    "with PostgreSQL and Docker, in a small friendly team.&lt;/p&gt;"
)


def board(*jobs: dict) -> FakeJobSites:
    return FakeJobSites().on(GREENHOUSE, {"jobs": list(jobs)})


@pytest.fixture
def make_client(tmp_path):
    clients: list[TestClient] = []

    def factory(sites: FakeJobSites) -> TestClient:
        settings = Settings(_env_file=None, data_dir=tmp_path / "data", ollama_model="test-model")
        client = TestClient(
            create_app(settings, llm_service=make_llm(models=["test-model"]), job_transport=sites.transport())
        )
        client.__enter__()
        clients.append(client)
        client.put("/api/settings", json=PREFS).raise_for_status()
        client.put("/api/jobs/sources", json={"greenhouse_boards": ["brightwave"]}).raise_for_status()
        return client

    yield factory
    for c in clients:
        c.__exit__(None, None, None)


def search(client: TestClient) -> list[dict]:
    client.post("/api/jobs/search", json={"sources": ["greenhouse"]}).raise_for_status()
    return client.get("/api/jobs").json()["items"]


def test_fingerprint_needs_enough_text():
    assert advert_fingerprint("Python") == ""
    long = "Junior Python Developer, no experience needed. Our programme trains you in Python."
    assert advert_fingerprint(long) == advert_fingerprint(long.upper().replace(",", " ,"))


def test_the_same_advert_in_several_towns_is_one_job(make_client):
    client = make_client(
        board(
            greenhouse_job(1, TITLE, location="Birmingham, United Kingdom", content=ADVERT),
            greenhouse_job(2, TITLE, location="Ilford, United Kingdom", content=ADVERT),
            greenhouse_job(3, TITLE, location="Harrogate, United Kingdom", content=ADVERT),
            # Same title, different advert: a separate job.
            greenhouse_job(4, TITLE, location="Leeds, United Kingdom", content=OTHER),
        )
    )
    items = search(client)
    assert len(items) == 2
    grouped = next(j for j in items if j["location"].startswith("Birmingham"))
    assert sorted(d["location"] for d in grouped["also_listed_on"]) == [
        "Harrogate, United Kingdom",
        "Ilford, United Kingdom",
    ]
    assert {d["source"] for d in grouped["also_listed_on"]} == {"greenhouse"}
    # Searching again changes nothing.
    assert len(search(client)) == 2


def test_a_copy_you_acted_on_stays_its_own_job(make_client):
    sites = board(
        greenhouse_job(1, TITLE, location="Birmingham, United Kingdom", content=ADVERT),
        greenhouse_job(2, TITLE, location="Ilford, United Kingdom", content=ADVERT),
    )
    client = make_client(sites)
    session = client.app.state.session_factory()
    try:
        # Stored before grouping existed: both listed separately, and you shortlisted the Ilford one.
        client.post("/api/jobs/search", json={"sources": ["greenhouse"]}).raise_for_status()
        for job in session.query(Job):
            job.duplicate_of_id = None
        session.commit()
        ilford = session.query(Job).filter(Job.location.startswith("Ilford")).one()
        client.patch(f"/api/jobs/{ilford.id}", json={"user_state": "shortlisted"}).raise_for_status()
    finally:
        session.close()
    items = client.get("/api/jobs").json()["items"]
    assert len(items) == 2
    # Grouping keeps the job you acted on as the main one and folds the other copy into it.
    session = client.app.state.session_factory()
    try:
        assert group_repeated_adverts(session) == 1
        session.commit()
    finally:
        session.close()
    items = client.get("/api/jobs").json()["items"]
    assert len(items) == 1
    assert items[0]["location"].startswith("Ilford")
    assert items[0]["user_state"] == "shortlisted"
    assert [d["location"] for d in items[0]["also_listed_on"]] == ["Birmingham, United Kingdom"]


def test_searching_again_after_deleting_jobs_brings_them_back(make_client):
    """Sites are asked at most every so often, and a search in between shows the results already saved.
    Once those results are deleted, there's nothing to show, so the next search must ask again."""
    sites = board(greenhouse_job(1, TITLE, location="Birmingham, United Kingdom", content=ADVERT))
    client = make_client(sites)
    assert len(search(client)) == 1
    assert len(search(client)) == 1  # reused, not asked again
    assert sites.count(GREENHOUSE) == 1

    for scope in ("untracked_jobs", "everything"):
        client.post("/api/data/delete", json={"scope": scope, "confirm": "DELETE"}).raise_for_status()
        if scope == "everything":  # saved settings go too
            client.put("/api/settings", json=PREFS).raise_for_status()
            client.put("/api/jobs/sources", json={"greenhouse_boards": ["brightwave"]}).raise_for_status()
        assert client.get("/api/jobs").json()["items"] == []
        assert len(search(client)) == 1, scope
    assert sites.count(GREENHOUSE) == 3
