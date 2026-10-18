"""Arbeitnow — jobs in Europe (mostly Germany), many in English. Public API, no key.

API: GET https://www.arbeitnow.com/api/job-board-api?page=N returns the newest listings,
100 per page. There is no keyword search, so CareerPilot reads the first pages and keeps
only titles that match your target roles.
"""

from __future__ import annotations

import httpx

from app.services.job_normalizer import html_to_text, parse_datetime
from app.services.job_sources.base import (
    JobSource,
    Plan,
    PlanContext,
    SourceError,
    SourceJob,
    SourceQuery,
    text_or_empty,
)

API_URL = "https://www.arbeitnow.com/api/job-board-api"
PAGES = 3


class ArbeitnowSource(JobSource):
    id = "arbeitnow"
    name = "Arbeitnow"
    description = "Jobs in Europe, mostly Germany, including English-speaking and remote roles."
    homepage = "https://www.arbeitnow.com"
    terms_url = "https://www.arbeitnow.com/blog/job-board-api"
    attribution = "Source: Arbeitnow"
    coverage = "Europe (mainly Germany)"
    daily_cap = 48
    max_queries_per_search = PAGES

    def plan(self, ctx: PlanContext) -> Plan:
        return Plan(
            queries=[
                SourceQuery(
                    key=f"arbeitnow:page:{page}", label=f"Newest listings, page {page}", params={"page": page}
                )
                for page in range(1, PAGES + 1)
            ]
        )

    def fetch(self, client: httpx.Client, query: SourceQuery) -> list[SourceJob]:
        data = self.get_json(client, API_URL, params=query.params)
        if not isinstance(data, dict) or not isinstance(data.get("data"), list):
            raise SourceError("Arbeitnow sent an unexpected response.")
        jobs: list[SourceJob] = []
        for item in data["data"]:
            if not isinstance(item, dict) or not item.get("slug") or not item.get("title"):
                continue
            url = text_or_empty(item.get("url"))
            job_types = item.get("job_types") if isinstance(item.get("job_types"), list) else []
            tags = item.get("tags") if isinstance(item.get("tags"), list) else []
            jobs.append(
                SourceJob(
                    source=self.id,
                    source_job_id=str(item["slug"])[:200],
                    title=text_or_empty(item.get("title")),
                    company=text_or_empty(item.get("company_name")),
                    location=text_or_empty(item.get("location")),
                    work_mode_hint="remote" if item.get("remote") is True else "",
                    employment_type=", ".join(text_or_empty(t) for t in job_types[:3]),
                    description=html_to_text(item.get("description")),
                    tags=[text_or_empty(t) for t in tags if text_or_empty(t)][:20],
                    apply_url=url,
                    source_url=url,
                    posted_at=parse_datetime(item.get("created_at")),
                )
            )
        return jobs
