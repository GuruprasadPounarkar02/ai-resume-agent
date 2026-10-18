"""Remotive — remote jobs. Public API, no key.

API: GET https://remotive.com/api/remote-jobs (optional ``category``, ``search``, ``limit``).
Terms (https://github.com/remotive-com/remote-jobs-api): link back to the listing on Remotive
and name Remotive as the source; jobs appear with a 24-hour delay; please don't fetch more
than about four times a day. CareerPilot therefore makes one request per search and reuses
the results for six hours.
"""

from __future__ import annotations

from datetime import timedelta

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

API_URL = "https://remotive.com/api/remote-jobs"


class RemotiveSource(JobSource):
    id = "remotive"
    name = "Remotive"
    description = "Remote jobs worldwide, mostly tech. Listings appear 24 hours after posting."
    homepage = "https://remotive.com"
    terms_url = "https://github.com/remotive-com/remote-jobs-api"
    attribution = "Source: Remotive"
    coverage = "Remote only"
    min_interval = timedelta(hours=6)
    daily_cap = 4
    max_queries_per_search = 1

    def plan(self, ctx: PlanContext) -> Plan:
        return Plan(
            queries=[
                SourceQuery(
                    key="remotive:latest",
                    label="Newest remote jobs",
                    params={"limit": 500},
                )
            ]
        )

    def fetch(self, client: httpx.Client, query: SourceQuery) -> list[SourceJob]:
        data = self.get_json(client, API_URL, params=query.params)
        if not isinstance(data, dict) or not isinstance(data.get("jobs"), list):
            raise SourceError("Remotive sent an unexpected response.")
        jobs: list[SourceJob] = []
        for item in data["jobs"]:
            if not isinstance(item, dict) or not item.get("id") or not item.get("title"):
                continue
            url = text_or_empty(item.get("url"))
            tags = item.get("tags") if isinstance(item.get("tags"), list) else []
            jobs.append(
                SourceJob(
                    source=self.id,
                    source_job_id=str(item["id"]),
                    title=text_or_empty(item.get("title")),
                    company=text_or_empty(item.get("company_name")),
                    location=text_or_empty(item.get("candidate_required_location")),
                    work_mode_hint="remote",
                    employment_type=text_or_empty(item.get("job_type")).replace("_", " "),
                    salary_text=text_or_empty(item.get("salary"))[:200],
                    description=html_to_text(item.get("description")),
                    tags=[text_or_empty(t) for t in tags if text_or_empty(t)][:20],
                    apply_url=url,
                    source_url=url,
                    posted_at=parse_datetime(item.get("publication_date")),
                )
            )
        return jobs
