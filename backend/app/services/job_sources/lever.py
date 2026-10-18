"""Lever job boards — companies that hire through Lever. Public API, no key.

API: GET https://api.lever.co/v0/postings/{site}?mode=json lists every published job;
GET …/{site}/{id}?mode=json returns one job (404 once it is closed). You choose the
companies in Settings by their Lever site name, the part after ``jobs.lever.co/``.
"""

from __future__ import annotations

import httpx

from app.services.job_normalizer import html_to_text, parse_datetime, plain_text
from app.services.job_sources.base import (
    JobGone,
    JobSource,
    Plan,
    PlanContext,
    SourceError,
    SourceJob,
    SourceQuery,
    number_or_none,
    text_or_empty,
)

API_URL = "https://api.lever.co/v0/postings"

_INTERVALS = {
    "per-year-salary": "a year",
    "per-month-salary": "a month",
    "per-hour-wage": "an hour",
    "per-day-wage": "a day",
}


def site_label(site: str) -> str:
    return site.replace("-", " ").replace("_", " ").title()


class LeverSource(JobSource):
    id = "lever"
    name = "Lever boards"
    description = "Open jobs straight from the careers pages of companies you choose."
    homepage = "https://www.lever.co"
    terms_url = "https://github.com/lever/postings-api"
    attribution = "Source: company careers page (Lever)"
    coverage = "Companies you add in Settings"
    daily_cap = 300
    max_queries_per_search = 30
    can_check_single_job = True

    def plan(self, ctx: PlanContext) -> Plan:
        if not ctx.lever_sites:
            return Plan(queries=[], notes=["No Lever companies added yet (Settings → Job sources)."])
        return Plan(
            queries=[
                SourceQuery(
                    key=f"lever:{site}",
                    label=f"{site_label(site)} careers page",
                    params={"mode": "json"},
                    complete_listing=True,
                    board=site,
                )
                for site in ctx.lever_sites[: self.max_queries_per_search]
            ]
        )

    def _to_job(self, item: dict, site: str) -> SourceJob:
        categories = item.get("categories") if isinstance(item.get("categories"), dict) else {}
        locations = categories.get("allLocations") if isinstance(categories.get("allLocations"), list) else []
        location = " / ".join(text_or_empty(x) for x in locations if text_or_empty(x)) or text_or_empty(
            categories.get("location")
        )
        parts = [plain_text(item.get("descriptionPlain")) or html_to_text(item.get("description"))]
        for block in item.get("lists") or []:
            if isinstance(block, dict):
                heading = text_or_empty(block.get("text"))
                body = html_to_text(f"<ul>{block.get('content') or ''}</ul>")
                parts.append(f"{heading}\n{body}".strip())
        parts.append(plain_text(item.get("additionalPlain")))
        salary = item.get("salaryRange") if isinstance(item.get("salaryRange"), dict) else {}
        hosted = text_or_empty(item.get("hostedUrl"))
        return SourceJob(
            source=self.id,
            source_job_id=str(item["id"]),
            source_board=site,
            title=text_or_empty(item.get("text")),
            company=site_label(site),
            location=location,
            country_hint=text_or_empty(item.get("country")),
            work_mode_hint=text_or_empty(item.get("workplaceType")),
            employment_type=text_or_empty(categories.get("commitment")),
            salary_min=number_or_none(salary.get("min")),
            salary_max=number_or_none(salary.get("max")),
            salary_currency=text_or_empty(salary.get("currency")),
            salary_period=_INTERVALS.get(text_or_empty(salary.get("interval")), ""),
            description="\n\n".join(p for p in parts if p),
            tags=[
                t
                for t in (text_or_empty(categories.get("team")), text_or_empty(categories.get("department")))
                if t
            ],
            apply_url=text_or_empty(item.get("applyUrl")) or hosted,
            source_url=hosted,
            posted_at=parse_datetime(item.get("createdAt")),
        )

    def fetch(self, client: httpx.Client, query: SourceQuery) -> list[SourceJob]:
        try:
            data = self.get_json(client, f"{API_URL}/{query.board}", params=query.params)
        except JobGone as exc:
            raise SourceError(
                f"Lever has no site called “{query.board}”. Check the name in Settings.", status_code=404
            ) from exc
        if not isinstance(data, list):
            raise SourceError("Lever sent an unexpected response.")
        return [
            self._to_job(item, query.board)
            for item in data
            if isinstance(item, dict) and item.get("id") and item.get("text")
        ]

    def fetch_one(self, client: httpx.Client, source_job_id: str, board: str) -> SourceJob:
        data = self.get_json(client, f"{API_URL}/{board}/{source_job_id}", params={"mode": "json"})
        if not isinstance(data, dict) or not data.get("id"):
            raise SourceError("Lever sent an unexpected response.")
        return self._to_job(data, board)
