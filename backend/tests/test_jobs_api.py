from __future__ import annotations

from datetime import timedelta

import httpx
import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.models import JobSourceRequest
from tests.conftest import make_llm
from tests.job_fixtures import (
    FakeJobSites,
    adzuna_job,
    arbeitnow_job,
    arbeitnow_payload,
    greenhouse_job,
    lever_job,
    reed_job,
    remotive_job,
    remotive_payload,
)

ADZUNA = "https://api.adzuna.com/v1/api/jobs"
REED = "https://www.reed.co.uk/api/1.0"
GREENHOUSE = "https://boards-api.greenhouse.io/v1/boards/brightwave/jobs"
LEVER = "https://api.lever.co/v0/postings/tidewater"
REMOTIVE = "https://remotive.com/api/remote-jobs"
ARBEITNOW = "https://www.arbeitnow.com/api/job-board-api"

PREFS = {
    "job_preferences": {
        "countries": ["United Kingdom", "Remote (Europe)"],
        "role_levels": ["graduate", "junior"],
        "role_categories": ["Software Engineer", "Python Developer"],
        "keywords": [],
        "work_modes": ["remote", "hybrid", "onsite"],
        "min_match_score": 50,
    }
}


def standard_sites() -> FakeJobSites:
    return (
        FakeJobSites()
        .on(
            f"{ADZUNA}/gb/search/1",
            {
                "results": [
                    adzuna_job("a1", "Graduate Software Engineer", company="Harbour Analytics Ltd"),
                    adzuna_job("a2", "Senior Software Engineer"),
                    adzuna_job("a3", "Office Administrator"),
                ]
            },
        )
        .on(
            f"{REED}/search",
            {"results": [reed_job(901, "Graduate Software Engineer", employer="Harbour Analytics")]},
        )
        .on(
            GREENHOUSE,
            {
                "jobs": [
                    greenhouse_job(11, "Junior Python Developer"),
                    greenhouse_job(12, "Account Executive"),
                ]
            },
        )
        .on(
            LEVER,
            [
                lever_job(
                    "lv-1", "Software Engineer, Graduate Programme", all_locations=["London"], country="GB"
                )
            ],
        )
        .on(
            REMOTIVE,
            remotive_payload(
                remotive_job(
                    1, "Python Developer", description="<p>Fully remote. 1+ years of experience.</p>"
                ),
                remotive_job(2, "Marketing Lead"),
            ),
        )
        .on(ARBEITNOW, arbeitnow_payload(arbeitnow_job("be-1", "Software Engineer (m/w/d)")))
    )


@pytest.fixture
def make_client(tmp_path):
    clients: list[TestClient] = []

    def factory(sites: FakeJobSites, *, keys: bool = True) -> TestClient:
        settings = Settings(
            _env_file=None,
            data_dir=tmp_path / "data",
            ollama_base_url="http://ollama.test",
            ollama_model="test-model",
            adzuna_app_id="secret-adzuna-id" if keys else "",
            adzuna_app_key="secret-adzuna-key" if keys else "",
            reed_api_key="secret-reed-key" if keys else "",
        )
        app = create_app(
            settings, llm_service=make_llm(models=["test-model"]), job_transport=sites.transport()
        )
        client = TestClient(app)
        client.__enter__()
        clients.append(client)
        client.put("/api/settings", json=PREFS).raise_for_status()
        client.put(
            "/api/jobs/sources",
            json={"enabled": {}, "greenhouse_boards": ["brightwave"], "lever_sites": ["tidewater"]},
        ).raise_for_status()
        return client

    yield factory
    for c in clients:
        c.__exit__(None, None, None)


def by_source(result: dict) -> dict[str, dict]:
    return {s["source"]: s for s in result["sources"]}


def test_search_stores_relevant_real_results_and_reports_each_source(make_client):
    sites = standard_sites()
    client = make_client(sites)

    response = client.post("/api/jobs/search", json={})
    assert response.status_code == 200
    result = response.json()
    runs = by_source(result)
    assert set(runs) == {"adzuna", "reed", "greenhouse", "lever", "remotive", "arbeitnow"}
    # Adzuna: only the UK is covered, senior and irrelevant titles are dropped.
    assert runs["adzuna"]["status"] == "ok"
    assert runs["adzuna"]["fetched_count"] == 6  # two role queries x three results
    assert runs["adzuna"]["kept_count"] == 1
    assert runs["greenhouse"]["kept_count"] == 1
    assert runs["remotive"]["kept_count"] == 1
    assert result["total_new"] == 6

    listing = client.get("/api/jobs").json()
    titles = sorted(j["title"] for j in listing["items"])
    # Reed's copy of the Harbour Analytics job is a duplicate of Adzuna's and isn't listed twice.
    assert titles == [
        "Graduate Software Engineer",
        "Junior Python Developer",
        "Python Developer",
        "Software Engineer",
        "Software Engineer, Graduate Programme",
    ]
    harbour = next(j for j in listing["items"] if j["title"] == "Graduate Software Engineer")
    assert harbour["source"] == "adzuna"
    assert [d["source"] for d in harbour["also_listed_on"]] == ["reed"]
    assert harbour["attribution"] == "Jobs by Adzuna"
    assert harbour["country"] == "United Kingdom"
    assert harbour["experience_level"] == "graduate"
    assert harbour["salary_text"] == "£28,000 – £32,000 a year"

    remote = next(j for j in listing["items"] if j["source"] == "remotive")
    assert remote["work_mode"] == "remote"
    assert remote["remote_scope"] == "europe"
    assert remote["experience_level"] == "entry_level"
    assert remote["level_reason"] == "asks for 1 year of experience"

    berlin = next(j for j in listing["items"] if j["source"] == "arbeitnow")
    assert berlin["title"] == "Software Engineer"  # gender marker removed
    assert berlin["country"] == "Germany"

    assert listing["facets"]["sources"] == {
        "adzuna": 1,
        "greenhouse": 1,
        "lever": 1,
        "remotive": 1,
        "arbeitnow": 1,
    }
    # The user agent identifies the app; API keys are sent only to their own source.
    assert all("CareerPilot" in r.headers["user-agent"] for r in sites.requests)
    assert all("app_key" not in str(r.url) for r in sites.requests if "adzuna" not in str(r.url))


def test_search_respects_rate_limits_and_reuses_results(make_client):
    sites = standard_sites()
    client = make_client(sites)
    client.post("/api/jobs/search", json={}).raise_for_status()
    first_remotive = sites.count(REMOTIVE)

    result = client.post("/api/jobs/search", json={}).json()
    runs = by_source(result)
    assert sites.count(REMOTIVE) == first_remotive == 1
    assert runs["remotive"]["status"] == "skipped"
    assert "at most every 6 hours" in runs["remotive"]["message"]
    assert runs["adzuna"]["status"] == "skipped"
    assert result["total_new"] == 0


def test_daily_cap_is_enforced(make_client):
    sites = standard_sites()
    client = make_client(sites)
    session = client.app.state.session_factory()
    from app.utils.timeutil import utcnow

    for i in range(4):  # Remotive allows four requests a day
        session.add(
            JobSourceRequest(
                source="remotive",
                query_key=f"old{i}",
                status_code=200,
                requested_at=utcnow() - timedelta(hours=1),
            )
        )
    session.commit()
    session.close()
    runs = by_source(client.post("/api/jobs/search", json={"sources": ["remotive"]}).json())
    assert runs["remotive"]["status"] == "skipped"
    assert "today's limit of 4" in runs["remotive"]["message"]
    assert sites.count(REMOTIVE) == 0


def test_failed_query_is_retried_next_time(make_client):
    sites = standard_sites().on(REMOTIVE, lambda _r: httpx.Response(503))
    client = make_client(sites)
    runs = by_source(client.post("/api/jobs/search", json={"sources": ["remotive"]}).json())
    assert runs["remotive"]["status"] == "error"
    assert "HTTP 503" in runs["remotive"]["message"]
    sites.on(REMOTIVE, remotive_payload(remotive_job(1, "Python Developer")))
    runs = by_source(client.post("/api/jobs/search", json={"sources": ["remotive"]}).json())
    assert runs["remotive"]["status"] == "ok"


def test_one_failing_source_does_not_stop_the_others(make_client):
    def boom(request):
        raise httpx.ConnectError("down", request=request)

    sites = standard_sites().on(f"{ADZUNA}/gb/search/1", boom)
    client = make_client(sites)
    runs = by_source(client.post("/api/jobs/search", json={}).json())
    assert runs["adzuna"]["status"] == "error"
    assert "Could not reach Adzuna" in runs["adzuna"]["message"]
    assert runs["greenhouse"]["status"] == "ok"
    assert runs["reed"]["kept_count"] == 1  # stored on its own now


def test_sources_without_keys_or_turned_off(make_client):
    client = make_client(standard_sites(), keys=False)
    client.put(
        "/api/jobs/sources",
        json={"enabled": {"arbeitnow": False}, "greenhouse_boards": [], "lever_sites": []},
    ).raise_for_status()
    runs = by_source(client.post("/api/jobs/search", json={}).json())
    assert runs["adzuna"]["status"] == "not_configured"
    assert "ADZUNA_APP_ID and ADZUNA_APP_KEY" in runs["adzuna"]["message"]
    assert runs["reed"]["status"] == "not_configured"
    assert runs["arbeitnow"]["status"] == "disabled"
    assert runs["greenhouse"]["status"] == "skipped"
    assert runs["remotive"]["status"] == "ok"

    sources = client.get("/api/jobs/sources").json()
    adzuna = next(s for s in sources["sources"] if s["id"] == "adzuna")
    assert adzuna["key_configured"] is False and adzuna["requires_key"] is True
    remotive = next(s for s in sources["sources"] if s["id"] == "remotive")
    assert remotive["requests_last_24h"] == 1 and remotive["daily_cap"] == 4


def test_api_keys_never_reach_the_browser(make_client):
    client = make_client(standard_sites())
    client.post("/api/jobs/search", json={}).raise_for_status()
    for path in ("/api/jobs/sources", "/api/jobs", "/api/jobs/searches/latest", "/api/settings"):
        assert "secret-" not in client.get(path).text
    sources = {s["id"]: s for s in client.get("/api/jobs/sources").json()["sources"]}
    assert sources["adzuna"]["key_configured"] is True


def test_source_settings_accept_careers_page_links(make_client):
    client = make_client(standard_sites())
    response = client.put(
        "/api/jobs/sources",
        json={
            "enabled": {"remotive": False},
            "greenhouse_boards": ["https://job-boards.greenhouse.io/Brightwave/jobs/123", "brightwave"],
            "lever_sites": ["https://jobs.lever.co/tidewater"],
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert body["greenhouse_boards"] == ["brightwave"]
    assert body["lever_sites"] == ["tidewater"]
    assert client.put("/api/jobs/sources", json={"greenhouse_boards": ["bad name!"]}).status_code == 422
    bad = client.put("/api/jobs/sources", json={"enabled": {"monster": True}})
    assert bad.status_code == 422 and bad.json()["error"]["code"] == "unknown_source"


def test_board_jobs_missing_from_the_next_listing_are_closed(make_client, monkeypatch):
    sites = standard_sites()
    client = make_client(sites)
    client.post("/api/jobs/search", json={"sources": ["greenhouse"]}).raise_for_status()
    [job] = client.get("/api/jobs", params={"source": "greenhouse"}).json()["items"]

    # Next time the board no longer lists the job (rate-limit interval bypassed for the test).
    from app.services.job_sources.greenhouse import GreenhouseSource

    monkeypatch.setattr(GreenhouseSource, "min_interval", timedelta(0))
    sites.on(GREENHOUSE, {"jobs": [greenhouse_job(12, "Account Executive")]})
    runs = by_source(client.post("/api/jobs/search", json={"sources": ["greenhouse"]}).json())
    assert runs["greenhouse"]["closed_count"] == 1

    assert client.get("/api/jobs", params={"source": "greenhouse"}).json()["total"] == 0
    closed = client.get(f"/api/jobs/{job['id']}").json()
    assert closed["status"] == "closed"
    assert "No longer on the company's careers page" in closed["status_note"]
    assert (
        client.get("/api/jobs", params={"include_closed": True, "source": "greenhouse"}).json()["total"] == 1
    )


def test_filters_state_and_detail(make_client):
    client = make_client(standard_sites())
    client.post("/api/jobs/search", json={}).raise_for_status()

    remote = client.get("/api/jobs", params={"country": "Remote (Europe)"}).json()
    assert {j["source"] for j in remote["items"]} == {"remotive"}
    uk = client.get("/api/jobs", params={"country": "United Kingdom", "level": "graduate"}).json()
    assert sorted(j["source"] for j in uk["items"]) == ["adzuna", "lever"]
    assert client.get("/api/jobs", params={"q": "harbour"}).json()["total"] == 1

    job = uk["items"][0]
    detail = client.get(f"/api/jobs/{job['id']}").json()
    assert detail["description"]
    assert detail["first_seen_at"]

    shortlisted = client.patch(f"/api/jobs/{job['id']}", json={"user_state": "shortlisted"}).json()
    assert shortlisted["user_state"] == "shortlisted"
    client.patch(f"/api/jobs/{job['id']}", json={"user_state": "dismissed"}).raise_for_status()
    assert job["id"] not in [j["id"] for j in client.get("/api/jobs").json()["items"]]
    assert [j["id"] for j in client.get("/api/jobs", params={"state": "dismissed"}).json()["items"]] == [
        job["id"]
    ]
    assert client.patch(f"/api/jobs/{job['id']}", json={"user_state": "applied"}).status_code == 422
    assert client.get("/api/jobs/99999").status_code == 404


def test_lever_visa_mention_is_quoted(make_client):
    client = make_client(standard_sites())
    client.post("/api/jobs/search", json={"sources": ["lever"]}).raise_for_status()
    [job] = client.get("/api/jobs").json()["items"]
    assert job["has_visa_mention"] is True
    detail = client.get(f"/api/jobs/{job['id']}").json()
    assert detail["visa_mentions"] == ["We can sponsor visas for this role."]
    assert detail["work_mode"] == "hybrid"
    assert detail["salary_text"] == "€40,000 – €50,000 a year"


def test_check_job_open_closed_and_unsupported(make_client):
    sites = standard_sites()
    client = make_client(sites)
    client.post("/api/jobs/search", json={}).raise_for_status()
    items = client.get("/api/jobs").json()["items"]
    gh = next(j for j in items if j["source"] == "greenhouse")
    remote = next(j for j in items if j["source"] == "remotive")

    sites.on(f"{GREENHOUSE}/11", greenhouse_job(11, "Junior Python Developer"))
    check = client.post(f"/api/jobs/{gh['id']}/check").json()
    assert check["result"] == "open"
    assert check["job"]["last_checked_at"]

    sites.on(f"{GREENHOUSE}/11", lambda _r: httpx.Response(404, json={}))
    check = client.post(f"/api/jobs/{gh['id']}/check").json()
    assert check["result"] == "closed"
    assert check["job"]["status"] == "closed"

    check = client.post(f"/api/jobs/{remote['id']}/check").json()
    assert check["result"] == "not_supported"
    assert "Open the listing" in check["message"]


def test_reed_check_replaces_extract_with_full_description(make_client):
    sites = standard_sites()
    client = make_client(sites)
    client.post("/api/jobs/search", json={"sources": ["reed"]}).raise_for_status()
    [job] = client.get("/api/jobs").json()["items"]
    sites.on(
        f"{REED}/jobs/901",
        reed_job(
            901,
            "Graduate Software Engineer",
            employer="Harbour Analytics",
            description="<p>Full description.</p><p>Visa sponsorship is not available.</p>",
            salaryType="per annum",
            externalUrl="https://careers.harbour.example/apply/901",
        ),
    )
    check = client.post(f"/api/jobs/{job['id']}/check").json()
    detail = check["job"]
    assert detail["description_is_snippet"] is False
    assert detail["description"] == "Full description.\n\nVisa sponsorship is not available."
    assert detail["visa_mentions"] == ["Visa sponsorship is not available."]
    assert detail["apply_url"] == "https://careers.harbour.example/apply/901"

    # A later search returning the extract again keeps the full description.
    from app.services.job_sources.reed import ReedSource

    ReedSource.min_interval = timedelta(0)
    try:
        client.post("/api/jobs/search", json={"sources": ["reed"]}).raise_for_status()
    finally:
        ReedSource.min_interval = timedelta(hours=1)
    assert client.get(f"/api/jobs/{job['id']}").json()["description"].startswith("Full description.")


def test_latest_search_summary(make_client):
    client = make_client(standard_sites())
    assert client.get("/api/jobs/searches/latest").json() is None
    run = client.post("/api/jobs/search", json={}).json()
    latest = client.get("/api/jobs/searches/latest").json()
    assert latest["run_id"] == run["run_id"]
    assert by_source(latest)["adzuna"]["kept_count"] == 1
    new_only = client.get("/api/jobs", params={"found_since_run": run["run_id"]}).json()
    assert new_only["total"] == 5


def test_unknown_source_in_search_request(make_client):
    client = make_client(standard_sites())
    response = client.post("/api/jobs/search", json={"sources": ["linkedin"]})
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "unknown_source"
