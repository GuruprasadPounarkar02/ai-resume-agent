"""Adzuna — a job search engine covering the UK, India and much of Europe. Free key needed.

API: GET https://api.adzuna.com/v1/api/jobs/{country}/search/{page} with ``app_id``,
``app_key``, ``what`` and other filters. Results contain a short extract of the description
and a ``redirect_url`` to the full listing. Adzuna asks for the attribution “Jobs by Adzuna”.
Salaries Adzuna estimated itself (``salary_is_predicted``) are labelled as estimates.
"""

from __future__ import annotations

import re

import httpx

from app.services.job_normalizer import html_to_text, parse_datetime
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

API_URL = "https://api.adzuna.com/v1/api/jobs"

# Countries Adzuna serves, by the names used in your preferences.
ADZUNA_COUNTRIES: dict[str, str] = {
    "United Kingdom": "gb",
    "India": "in",
    "Germany": "de",
    "Netherlands": "nl",
    "France": "fr",
    "Spain": "es",
    "Poland": "pl",
    "Italy": "it",
    "Austria": "at",
    "Belgium": "be",
    "Switzerland": "ch",
    "United States": "us",
    "Canada": "ca",
    "Australia": "au",
    "Singapore": "sg",
}
CURRENCY = {
    "gb": "GBP", "in": "INR", "de": "EUR", "nl": "EUR", "fr": "EUR", "es": "EUR", "it": "EUR",
    "at": "EUR", "be": "EUR", "pl": "PLN", "ch": "CHF", "us": "USD", "ca": "CAD", "au": "AUD",
    "sg": "SGD",
}  # fmt: skip
SENIOR_WORDS = "senior lead principal staff manager head director"
MAX_ROLES = 4


def _strip_tags(value: object) -> str:
    return " ".join(re.sub(r"<[^>]+>", " ", str(value or "")).split())


class AdzunaSource(JobSource):
    id = "adzuna"
    name = "Adzuna"
    description = "Search engine for jobs across many job boards in the UK, India and Europe."
    homepage = "https://www.adzuna.co.uk"
    terms_url = "https://developer.adzuna.com/docs/terms_of_service"
    attribution = "Jobs by Adzuna"
    key_env_vars = ("ADZUNA_APP_ID", "ADZUNA_APP_KEY")
    coverage = "UK, India, Germany, Netherlands, France, Spain, Poland and more"
    daily_cap = 200
    max_queries_per_search = 8

    def is_configured(self) -> bool:
        return bool(self.settings.adzuna_app_id and self.settings.adzuna_app_key)

    def plan(self, ctx: PlanContext) -> Plan:
        notes: list[str] = []
        codes: list[tuple[str, str]] = []
        for country in ctx.countries:
            code = ADZUNA_COUNTRIES.get(country)
            if code:
                codes.append((country, code))
            elif not country.lower().startswith("remote"):
                notes.append(f"Adzuna doesn't cover {country}.")
        roles = ctx.roles[:MAX_ROLES] or ["software engineer"]
        queries: list[SourceQuery] = []
        for country, code in codes:
            for role in roles:
                params = {
                    "what": role,
                    "results_per_page": 50,
                    "max_days_old": 30,
                    "sort_by": "date",
                    "content-type": "application/json",
                }
                if ctx.exclude_senior:
                    params["what_exclude"] = SENIOR_WORDS
                queries.append(
                    SourceQuery(
                        key=f"adzuna:{code}:{role.lower()}:{int(ctx.exclude_senior)}",
                        label=f"“{role}” in {country}",
                        params=params,
                        board=code,
                    )
                )
        if len(queries) > self.max_queries_per_search:
            notes.append(
                f"Searched the first {self.max_queries_per_search} of {len(queries)} role/country "
                "combinations to stay within Adzuna's limits."
            )
        return Plan(queries=queries[: self.max_queries_per_search], notes=notes)

    def fetch(self, client: httpx.Client, query: SourceQuery) -> list[SourceJob]:
        params = {
            "app_id": self.settings.adzuna_app_id,
            "app_key": self.settings.adzuna_app_key,
            **query.params,
        }
        data = self.get_json(client, f"{API_URL}/{query.board}/search/1", params=params)
        if not isinstance(data, dict) or not isinstance(data.get("results"), list):
            raise SourceError("Adzuna sent an unexpected response.")
        jobs: list[SourceJob] = []
        for item in data["results"]:
            if not isinstance(item, dict) or not item.get("id") or not item.get("title"):
                continue
            company = item.get("company") if isinstance(item.get("company"), dict) else {}
            location = item.get("location") if isinstance(item.get("location"), dict) else {}
            category = item.get("category") if isinstance(item.get("category"), dict) else {}
            contract = [
                text_or_empty(item.get("contract_type")).replace("_", " "),
                text_or_empty(item.get("contract_time")).replace("_", " "),
            ]
            url = text_or_empty(item.get("redirect_url"))
            jobs.append(
                SourceJob(
                    source=self.id,
                    source_job_id=str(item["id"]),
                    source_board=query.board,
                    title=_strip_tags(item.get("title")),
                    company=text_or_empty(company.get("display_name")),
                    location=text_or_empty(location.get("display_name")),
                    country_hint=query.board,
                    employment_type=", ".join(c for c in contract if c),
                    salary_min=number_or_none(item.get("salary_min")),
                    salary_max=number_or_none(item.get("salary_max")),
                    salary_currency=CURRENCY.get(query.board, ""),
                    salary_period="a year" if item.get("salary_min") or item.get("salary_max") else "",
                    salary_is_estimate=str(item.get("salary_is_predicted")) == "1",
                    description=html_to_text(item.get("description")),
                    description_is_snippet=True,
                    tags=[text_or_empty(category.get("label"))] if category.get("label") else [],
                    apply_url=url,
                    source_url=url,
                    posted_at=parse_datetime(item.get("created")),
                )
            )
        return jobs
