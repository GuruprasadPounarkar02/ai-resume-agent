"""Optional checks against the real job sites.

Skipped unless RUN_JOB_SOURCE_TESTS=1. Each source is asked once, with a small query, so the
sites' limits are respected (Remotive asks for no more than about four requests a day).
Adzuna and Reed are only checked when their keys are set in backend/.env.

    RUN_JOB_SOURCE_TESTS=1 pytest -m job_sources
"""

from __future__ import annotations

import os

import pytest

from app.config import Settings
from app.services.job_search_service import make_client_factory
from app.services.job_sources import build_sources
from app.services.job_sources.base import PlanContext
from app.utils.security import safe_http_url

pytestmark = [
    pytest.mark.job_sources,
    pytest.mark.skipif(os.getenv("RUN_JOB_SOURCE_TESTS") != "1", reason="set RUN_JOB_SOURCE_TESTS=1 to run"),
]

CONTEXT = PlanContext(
    countries=["United Kingdom"],
    roles=["Python Developer"],
    keywords=[],
    exclude_senior=True,
    greenhouse_boards=[],
    lever_sites=[],
)


@pytest.mark.parametrize("source_id", ["remotive", "arbeitnow", "adzuna", "reed"])
def test_real_source_returns_real_listings(source_id):
    settings = Settings()
    source = build_sources(settings)[source_id]
    if not source.is_configured():
        pytest.skip(f"{source.name} has no key in backend/.env")
    plan = source.plan(CONTEXT)
    assert plan.queries, plan.notes
    with make_client_factory(settings)() as client:
        jobs = source.fetch(client, plan.queries[0])
    # A real source can legitimately have nothing for one query, but the response must parse.
    for job in jobs[:20]:
        assert job.source_job_id and job.title
        assert safe_http_url(job.source_url or job.apply_url), job.source_url
