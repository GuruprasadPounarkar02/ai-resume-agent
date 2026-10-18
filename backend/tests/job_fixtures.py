"""Fictional job-source payloads shaped like the real APIs (see docs/job_sources.md).

Company names and listings are invented for tests. Field names follow each source's
public API so the adapters are exercised against realistic responses.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from urllib.parse import parse_qs

import httpx


def remotive_job(job_id: int, title: str, **extra) -> dict:
    return {
        "id": job_id,
        "url": f"https://remotive.com/remote-jobs/software-dev/job-{job_id}",
        "title": title,
        "company_name": extra.pop("company_name", "Orbit Labs"),
        "company_logo": "",
        "category": "Software Development",
        "tags": ["python", "fastapi"],
        "job_type": "full_time",
        "publication_date": "2026-10-15T09:30:00",
        "candidate_required_location": extra.pop("location", "Europe"),
        "salary": extra.pop("salary", ""),
        "description": extra.pop(
            "description", "<p>Build APIs in <b>Python</b>.</p><ul><li>FastAPI</li><li>PostgreSQL</li></ul>"
        ),
        **extra,
    }


def remotive_payload(*jobs: dict) -> dict:
    return {"0-legal-notice": "…", "job-count": len(jobs), "jobs": list(jobs)}


def arbeitnow_job(slug: str, title: str, **extra) -> dict:
    return {
        "slug": slug,
        "company_name": extra.pop("company_name", "Kranich Software GmbH"),
        "title": title,
        "description": extra.pop("description", "<p>Wir suchen Verstärkung. English-speaking team.</p>"),
        "remote": extra.pop("remote", False),
        "url": f"https://www.arbeitnow.com/jobs/companies/kranich/{slug}",
        "tags": ["Software Development"],
        "job_types": ["Full Time"],
        "location": extra.pop("location", "Berlin"),
        "created_at": extra.pop("created_at", 1792353656),
        **extra,
    }


def arbeitnow_payload(*jobs: dict) -> dict:
    return {"data": list(jobs), "links": {"next": None}, "meta": {"current_page": 1}}


def greenhouse_job(job_id: int, title: str, **extra) -> dict:
    return {
        "id": job_id,
        "internal_job_id": job_id + 1000,
        "title": title,
        "company_name": extra.pop("company_name", "Brightwave"),
        "location": {"name": extra.pop("location", "London, United Kingdom")},
        "absolute_url": f"https://job-boards.greenhouse.io/brightwave/jobs/{job_id}",
        "first_published": "2026-10-10T11:31:50-04:00",
        "updated_at": "2026-10-15T15:24:46-04:00",
        "metadata": [],
        "departments": [{"id": 1, "name": "Engineering"}],
        "offices": [],
        # Greenhouse sends entity-encoded HTML.
        "content": extra.pop(
            "content",
            "&lt;p&gt;Join our &lt;strong&gt;platform&lt;/strong&gt; team.&lt;/p&gt;"
            "&lt;ul&gt;&lt;li&gt;Python&lt;/li&gt;&lt;li&gt;AWS&lt;/li&gt;&lt;/ul&gt;",
        ),
        **extra,
    }


def lever_job(job_id: str, title: str, **extra) -> dict:
    return {
        "id": job_id,
        "text": title,
        "categories": {
            "commitment": "Full-time",
            "department": "Engineering",
            "location": "Dublin",
            "team": "Data",
            "allLocations": extra.pop("all_locations", ["Dublin"]),
        },
        "country": extra.pop("country", "IE"),
        "workplaceType": extra.pop("workplace", "hybrid"),
        "createdAt": 1788199939703,
        "descriptionPlain": extra.pop("description", "We build data tools.\nYou will write Python."),
        "description": "<div>We build data tools.</div>",
        "lists": [{"text": "What you'll do", "content": "<li>Ship features</li><li>Review code</li>"}],
        "additionalPlain": "We can sponsor visas for this role.",
        "salaryRange": {"min": 40000, "max": 50000, "currency": "EUR", "interval": "per-year-salary"},
        "hostedUrl": f"https://jobs.lever.co/tidewater/{job_id}",
        "applyUrl": f"https://jobs.lever.co/tidewater/{job_id}/apply",
        **extra,
    }


def adzuna_job(job_id: str, title: str, **extra) -> dict:
    return {
        "id": job_id,
        "title": title,
        "description": extra.pop("description", "An exciting <strong>graduate</strong> role writing Python…"),
        "redirect_url": f"https://www.adzuna.co.uk/jobs/land/ad/{job_id}",
        "created": "2026-10-16T08:00:00Z",
        "company": {"display_name": extra.pop("company", "Harbour Analytics Ltd")},
        "location": {"display_name": extra.pop("location", "Manchester, Greater Manchester"), "area": ["UK"]},
        "salary_min": extra.pop("salary_min", 28000),
        "salary_max": extra.pop("salary_max", 32000),
        "salary_is_predicted": extra.pop("salary_is_predicted", "0"),
        "contract_type": "permanent",
        "contract_time": "full_time",
        "category": {"label": "IT Jobs", "tag": "it-jobs"},
        **extra,
    }


def reed_job(job_id: int, title: str, **extra) -> dict:
    return {
        "jobId": job_id,
        "employerName": extra.pop("employer", "Harbour Analytics"),
        "jobTitle": title,
        "locationName": extra.pop("location", "Manchester"),
        "minimumSalary": 28000.0,
        "maximumSalary": 32000.0,
        "currency": "GBP",
        "expirationDate": extra.pop("expires", "30/11/2026"),
        "date": "16/10/2026",
        "jobDescription": extra.pop("description", "Graduate role writing Python services…"),
        "applications": 3,
        "jobUrl": f"https://www.reed.co.uk/jobs/graduate-python/{job_id}",
        **extra,
    }


Handler = Callable[[httpx.Request], httpx.Response]


class FakeJobSites:
    """Routes requests to per-site handlers and records every request made."""

    def __init__(self) -> None:
        self.routes: dict[str, Handler] = {}
        self.requests: list[httpx.Request] = []

    def on(self, prefix: str, handler: Handler | dict | list) -> FakeJobSites:
        if callable(handler):
            self.routes[prefix] = handler
        else:
            body = handler
            self.routes[prefix] = lambda _req: httpx.Response(200, json=body)
        return self

    def count(self, prefix: str) -> int:
        return sum(1 for r in self.requests if str(r.url).startswith(prefix))

    def params(self, prefix: str) -> list[dict[str, list[str]]]:
        return [parse_qs(r.url.query.decode()) for r in self.requests if str(r.url).startswith(prefix)]

    def transport(self) -> httpx.MockTransport:
        def handler(request: httpx.Request) -> httpx.Response:
            self.requests.append(request)
            url = str(request.url)
            for prefix in sorted(self.routes, key=len, reverse=True):
                if url.startswith(prefix):
                    return self.routes[prefix](request)
            return httpx.Response(404, json={"error": "not found"})

        return httpx.MockTransport(handler)


def json_response(body: object, status: int = 200) -> httpx.Response:
    return httpx.Response(status, content=json.dumps(body), headers={"content-type": "application/json"})
