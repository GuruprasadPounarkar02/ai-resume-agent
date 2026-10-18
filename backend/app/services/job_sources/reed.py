"""Reed — UK job board. Free key needed.

API: GET https://www.reed.co.uk/api/1.0/search (keywords, locationName, resultsToTake …)
and GET https://www.reed.co.uk/api/1.0/jobs/{id}, using HTTP basic auth with the API key as
the user name and an empty password. Search results contain a description extract; checking
a job fetches the full description.
"""

from __future__ import annotations

import httpx

from app.services.job_normalizer import html_to_text, parse_date, parse_datetime
from app.services.job_sources.base import (
    JobSource,
    Plan,
    PlanContext,
    SourceError,
    SourceJob,
    SourceQuery,
    number_or_none,
    text_or_empty,
)

API_URL = "https://www.reed.co.uk/api/1.0"
MAX_ROLES = 4


class ReedSource(JobSource):
    id = "reed"
    name = "Reed"
    description = "One of the UK's largest job boards."
    homepage = "https://www.reed.co.uk"
    terms_url = "https://www.reed.co.uk/developers"
    attribution = "Source: Reed.co.uk"
    key_env_vars = ("REED_API_KEY",)
    coverage = "United Kingdom"
    daily_cap = 200
    max_queries_per_search = MAX_ROLES
    can_check_single_job = True

    def is_configured(self) -> bool:
        return bool(self.settings.reed_api_key)

    def plan(self, ctx: PlanContext) -> Plan:
        if ctx.countries and "United Kingdom" not in ctx.countries:
            return Plan(queries=[], notes=["Reed only lists UK jobs, and the UK isn't in your countries."])
        roles = ctx.roles[:MAX_ROLES] or ["software engineer"]
        return Plan(
            queries=[
                SourceQuery(
                    key=f"reed:{role.lower()}",
                    label=f"“{role}” in the UK",
                    params={"keywords": role, "resultsToTake": 100},
                )
                for role in roles
            ]
        )

    def _auth(self) -> httpx.BasicAuth:
        return httpx.BasicAuth(self.settings.reed_api_key, "")

    def _to_job(self, item: dict, full: bool) -> SourceJob:
        url = text_or_empty(item.get("jobUrl"))
        employment = []
        if full:
            employment = [
                text_or_empty(item.get("contractType")),
                "full time" if item.get("fullTime") else "",
                "part time" if item.get("partTime") else "",
            ]
        minimum = number_or_none(item.get("minimumSalary"))
        maximum = number_or_none(item.get("maximumSalary"))
        return SourceJob(
            source=self.id,
            source_job_id=str(item["jobId"]),
            title=text_or_empty(item.get("jobTitle")),
            company=text_or_empty(item.get("employerName")),
            location=text_or_empty(item.get("locationName")),
            country_hint="gb",
            employment_type=", ".join(e for e in employment if e),
            salary_min=minimum,
            salary_max=maximum,
            salary_currency=text_or_empty(item.get("currency")) or ("GBP" if minimum or maximum else ""),
            salary_period=text_or_empty(item.get("salaryType")) if full else "",
            description=html_to_text(item.get("jobDescription")),
            description_is_snippet=not full,
            apply_url=text_or_empty(item.get("externalUrl")) or url,
            source_url=url,
            posted_at=parse_datetime(item.get("datePosted") or item.get("date")),
            closing_date=parse_date(item.get("expirationDate")),
        )

    def fetch(self, client: httpx.Client, query: SourceQuery) -> list[SourceJob]:
        data = self.get_json(client, f"{API_URL}/search", params=query.params, auth=self._auth())
        if not isinstance(data, dict) or not isinstance(data.get("results"), list):
            raise SourceError("Reed sent an unexpected response.")
        return [
            self._to_job(item, full=False)
            for item in data["results"]
            if isinstance(item, dict) and item.get("jobId") and item.get("jobTitle")
        ]

    def fetch_one(self, client: httpx.Client, source_job_id: str, board: str) -> SourceJob:
        data = self.get_json(client, f"{API_URL}/jobs/{source_job_id}", auth=self._auth())
        if not isinstance(data, dict) or not data.get("jobId"):
            raise SourceError("Reed sent an unexpected response.")
        return self._to_job(data, full=True)
