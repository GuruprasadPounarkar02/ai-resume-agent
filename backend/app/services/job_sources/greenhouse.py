"""Greenhouse job boards — companies that hire through Greenhouse. Public API, no key.

API: GET https://boards-api.greenhouse.io/v1/boards/{board}/jobs?content=true lists every
open job on a company's board; GET …/jobs/{id} returns one job (404 once it is closed).
You choose the companies in Settings by their board name, the part after
``boards.greenhouse.io/`` or ``job-boards.greenhouse.io/`` in their careers page address.
"""

from __future__ import annotations

import httpx

from app.services.job_normalizer import html_to_text, parse_date, parse_datetime
from app.services.job_sources.base import (
    JobGone,
    JobSource,
    Plan,
    PlanContext,
    SourceError,
    SourceJob,
    SourceQuery,
    text_or_empty,
)

API_URL = "https://boards-api.greenhouse.io/v1/boards"


def board_label(board: str) -> str:
    return board.replace("-", " ").replace("_", " ").title()


class GreenhouseSource(JobSource):
    id = "greenhouse"
    name = "Greenhouse boards"
    description = "Open jobs straight from the careers pages of companies you choose."
    homepage = "https://www.greenhouse.com"
    terms_url = "https://developers.greenhouse.io/job-board.html"
    attribution = "Source: company careers page (Greenhouse)"
    coverage = "Companies you add in Settings"
    daily_cap = 300
    max_queries_per_search = 30
    can_check_single_job = True

    def plan(self, ctx: PlanContext) -> Plan:
        if not ctx.greenhouse_boards:
            return Plan(queries=[], notes=["No Greenhouse companies added yet (Settings → Job sources)."])
        return Plan(
            queries=[
                SourceQuery(
                    key=f"greenhouse:{board}",
                    label=f"{board_label(board)} careers page",
                    params={"content": "true"},
                    complete_listing=True,
                    board=board,
                )
                for board in ctx.greenhouse_boards[: self.max_queries_per_search]
            ]
        )

    def _to_job(self, item: dict, board: str) -> SourceJob:
        location = item.get("location") if isinstance(item.get("location"), dict) else {}
        url = text_or_empty(item.get("absolute_url"))
        departments = item.get("departments") if isinstance(item.get("departments"), list) else []
        return SourceJob(
            source=self.id,
            source_job_id=str(item["id"]),
            source_board=board,
            title=text_or_empty(item.get("title")),
            company=text_or_empty(item.get("company_name")) or board_label(board),
            location=text_or_empty(location.get("name")),
            description=html_to_text(item.get("content")),
            tags=[text_or_empty(d.get("name")) for d in departments if isinstance(d, dict) and d.get("name")][
                :5
            ],
            apply_url=url,
            source_url=url,
            posted_at=parse_datetime(item.get("first_published")),
            source_updated_at=parse_datetime(item.get("updated_at")),
            closing_date=parse_date(item.get("application_deadline")),
        )

    def fetch(self, client: httpx.Client, query: SourceQuery) -> list[SourceJob]:
        try:
            data = self.get_json(client, f"{API_URL}/{query.board}/jobs", params=query.params)
        except JobGone as exc:
            raise SourceError(
                f"Greenhouse has no board called “{query.board}”. Check the name in Settings.",
                status_code=404,
            ) from exc
        if not isinstance(data, dict) or not isinstance(data.get("jobs"), list):
            raise SourceError("Greenhouse sent an unexpected response.")
        return [
            self._to_job(item, query.board)
            for item in data["jobs"]
            if isinstance(item, dict) and item.get("id") and item.get("title")
        ]

    def fetch_one(self, client: httpx.Client, source_job_id: str, board: str) -> SourceJob:
        data = self.get_json(client, f"{API_URL}/{board}/jobs/{source_job_id}")
        if not isinstance(data, dict) or not data.get("id"):
            raise SourceError("Greenhouse sent an unexpected response.")
        return self._to_job(data, board)
