from __future__ import annotations

import httpx
import pytest

from app.config import Settings
from app.services.job_sources import JobGone, PlanContext, SourceError, build_sources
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


@pytest.fixture
def sources(tmp_path):
    settings = Settings(
        _env_file=None,
        data_dir=tmp_path,
        adzuna_app_id="id123",
        adzuna_app_key="key456",
        reed_api_key="reedkey",
    )
    return build_sources(settings)


def ctx(**overrides) -> PlanContext:
    base = {
        "countries": ["United Kingdom", "India", "Ireland", "Remote (Europe)"],
        "roles": ["Software Engineer", "AI Engineer"],
        "keywords": [],
        "exclude_senior": True,
        "greenhouse_boards": ["brightwave"],
        "lever_sites": ["tidewater"],
    }
    return PlanContext(**{**base, **overrides})


def client(sites: FakeJobSites) -> httpx.Client:
    return httpx.Client(transport=sites.transport())


def test_remotive_parses_jobs(sources):
    sites = FakeJobSites().on(
        "https://remotive.com/api/remote-jobs",
        remotive_payload(remotive_job(1, "Python Developer", salary="$60k"), {"id": None}),
    )
    source = sources["remotive"]
    [query] = source.plan(ctx()).queries
    [job] = source.fetch(client(sites), query)
    assert job.source_job_id == "1"
    assert job.work_mode_hint == "remote"
    assert job.location == "Europe"
    assert job.salary_text == "$60k"
    assert job.description == "Build APIs in Python.\n\n• FastAPI\n• PostgreSQL"
    assert job.apply_url == job.source_url == "https://remotive.com/remote-jobs/software-dev/job-1"
    assert sites.params("https://remotive.com")[0]["limit"] == ["500"]


def test_arbeitnow_reads_three_pages(sources):
    sites = FakeJobSites().on(
        "https://www.arbeitnow.com/api/job-board-api",
        arbeitnow_payload(arbeitnow_job("dev-berlin-1", "Backend Developer (m/w/d)", remote=True)),
    )
    source = sources["arbeitnow"]
    queries = source.plan(ctx()).queries
    assert [q.params["page"] for q in queries] == [1, 2, 3]
    [job] = source.fetch(client(sites), queries[0])
    assert job.work_mode_hint == "remote"
    assert job.posted_at is not None and job.posted_at.year == 2026


def test_greenhouse_decodes_content_and_lists_board(sources):
    sites = FakeJobSites().on(
        "https://boards-api.greenhouse.io/v1/boards/brightwave/jobs",
        {"jobs": [greenhouse_job(11, "Graduate Software Engineer")], "meta": {"total": 1}},
    )
    source = sources["greenhouse"]
    [query] = source.plan(ctx()).queries
    assert query.complete_listing and query.board == "brightwave"
    [job] = source.fetch(client(sites), query)
    assert job.description == "Join our platform team.\n\n• Python\n• AWS"
    assert job.company == "Brightwave"
    assert job.posted_at is not None
    assert sites.params("https://boards-api")[0]["content"] == ["true"]


def test_greenhouse_unknown_board_is_a_clear_error(sources):
    sites = FakeJobSites()  # everything 404s
    source = sources["greenhouse"]
    [query] = source.plan(ctx()).queries
    with pytest.raises(SourceError, match="no board called “brightwave”"):
        source.fetch(client(sites), query)


def test_greenhouse_and_lever_have_no_queries_without_boards(sources):
    plan = sources["greenhouse"].plan(ctx(greenhouse_boards=[]))
    assert plan.queries == [] and "No Greenhouse companies" in plan.notes[0]
    assert sources["lever"].plan(ctx(lever_sites=[])).queries == []


def test_lever_builds_full_description(sources):
    sites = FakeJobSites().on(
        "https://api.lever.co/v0/postings/tidewater", [lever_job("abc-1", "Data Engineer, Graduate")]
    )
    source = sources["lever"]
    [query] = source.plan(ctx()).queries
    [job] = source.fetch(client(sites), query)
    assert job.company == "Tidewater"
    assert job.work_mode_hint == "hybrid"
    assert job.country_hint == "IE"
    assert "What you'll do\n• Ship features\n• Review code" in job.description
    assert "We can sponsor visas" in job.description
    assert (job.salary_min, job.salary_max, job.salary_currency, job.salary_period) == (
        40000,
        50000,
        "EUR",
        "a year",
    )
    assert job.apply_url.endswith("/apply")


def test_lever_single_job_404_means_gone(sources):
    sites = FakeJobSites()
    with pytest.raises(JobGone):
        sources["lever"].fetch_one(client(sites), "abc-1", "tidewater")


def test_adzuna_plans_supported_countries_and_strips_highlights(sources):
    source = sources["adzuna"]
    plan = source.plan(ctx())
    assert [q.label for q in plan.queries] == [
        "“Software Engineer” in United Kingdom",
        "“AI Engineer” in United Kingdom",
        "“Software Engineer” in India",
        "“AI Engineer” in India",
    ]
    assert plan.notes == ["Adzuna doesn't cover Ireland."]
    assert plan.queries[0].params["what_exclude"].startswith("senior")

    sites = FakeJobSites().on(
        "https://api.adzuna.com/v1/api/jobs/gb/search/1",
        {
            "results": [
                adzuna_job("123", "<strong>Graduate</strong> Software Engineer", salary_is_predicted="1")
            ]
        },
    )
    [job] = source.fetch(client(sites), plan.queries[0])
    assert job.title == "Graduate Software Engineer"
    assert job.description == "An exciting graduate role writing Python…"
    assert job.description_is_snippet
    assert job.salary_is_estimate and job.salary_currency == "GBP"
    params = sites.params("https://api.adzuna.com")[0]
    assert params["app_id"] == ["id123"] and params["what"] == ["Software Engineer"]


def test_adzuna_and_reed_need_keys(tmp_path):
    sources = build_sources(Settings(_env_file=None, data_dir=tmp_path))
    assert not sources["adzuna"].is_configured()
    assert not sources["reed"].is_configured()
    assert sources["remotive"].is_configured()


def test_reed_uses_basic_auth_and_skips_without_uk(sources):
    source = sources["reed"]
    assert source.plan(ctx(countries=["India"])).queries == []
    [query, _] = source.plan(ctx()).queries
    sites = FakeJobSites().on(
        "https://www.reed.co.uk/api/1.0/search", {"results": [reed_job(555, "Graduate Python Developer")]}
    )
    [job] = source.fetch(client(sites), query)
    assert job.description_is_snippet
    assert job.closing_date is not None and job.closing_date.isoformat() == "2026-11-30"
    auth = sites.requests[0].headers["authorization"]
    assert auth.startswith("Basic ")


@pytest.mark.parametrize(
    ("status", "message"),
    [
        (401, r"refused the request \(HTTP 401\)\. Check ADZUNA_APP_ID and ADZUNA_APP_KEY"),
        (429, "too many requests"),
        (500, r"returned an error \(HTTP 500\)"),
    ],
)
def test_http_errors_become_readable(sources, status, message):
    source = sources["adzuna"]
    query = source.plan(ctx()).queries[0]
    sites = FakeJobSites().on("https://api.adzuna.com", lambda _r: httpx.Response(status, json={}))
    with pytest.raises(SourceError, match=message):
        source.fetch(client(sites), query)


def test_network_failures_and_bad_json(sources):
    source = sources["remotive"]
    [query] = source.plan(ctx()).queries

    def boom(request):
        raise httpx.ConnectError("nope", request=request)

    with pytest.raises(SourceError, match="Could not reach Remotive"):
        source.fetch(client(FakeJobSites().on("https://remotive.com", boom)), query)

    def slow(request):
        raise httpx.ReadTimeout("slow", request=request)

    with pytest.raises(SourceError, match="did not answer in time"):
        source.fetch(client(FakeJobSites().on("https://remotive.com", slow)), query)

    bad = FakeJobSites().on("https://remotive.com", lambda _r: httpx.Response(200, content=b"<html>"))
    with pytest.raises(SourceError, match="isn't valid JSON"):
        source.fetch(client(bad), query)

    odd = FakeJobSites().on("https://remotive.com", {"unexpected": True})
    with pytest.raises(SourceError, match="unexpected response"):
        source.fetch(client(odd), query)
