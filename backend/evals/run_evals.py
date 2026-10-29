"""Run the evaluation cases against your local model and write a report.

    cd backend
    .venv/bin/python -m evals.run_evals                      # every case, 3 times, OLLAMA_MODEL from .env
    .venv/bin/python -m evals.run_evals --model qwen2.5:14b  # compare another model
    .venv/bin/python -m evals.run_evals --cases B4 C5 --repeat 1

Every case starts from a fresh copy of the fictional fixture (evals/fixture.py) in a temporary folder:
your own data is never read or changed. Job sites are not contacted (searches find nothing new), so
no daily limits are used. The model is your Ollama, as configured in backend/.env.

The report (evals/reports/<date>-<model>.md, plus a .json with every detail) gives the pass rate,
how consistent each case is across repeats, time per request and tokens used, and for each failure
what went wrong.
"""

from __future__ import annotations

import argparse
import json
import shutil
import statistics
import sys
import tempfile
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

import httpx
from fastapi.testclient import TestClient

from app.config import Settings, get_settings
from app.main import create_app
from app.models import Application, CoverLetter, Job, ResumeVersion
from app.services.llm_service import LLMService
from evals import evaluate, fixture
from evals.cases import Case, load

REPORTS = Path(__file__).with_name("reports")


class CountingTransport(httpx.BaseTransport):
    """Passes requests to Ollama and adds up the tokens and time each model call reports."""

    def __init__(self, inner: httpx.BaseTransport) -> None:
        self.inner = inner
        self.tokens = 0
        self.calls = 0

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        response = self.inner.handle_request(request)
        if request.url.path == "/api/chat":
            response.read()
            try:
                body = response.json()
                self.tokens += int(body.get("prompt_eval_count") or 0) + int(body.get("eval_count") or 0)
                self.calls += 1
            except (ValueError, TypeError):
                pass
        return response


def _no_job_sites() -> httpx.MockTransport:
    # Searches reach no job site: they find nothing new and use none of your daily limits.
    return httpx.MockTransport(lambda request: httpx.Response(404, json={"error": "evaluation"}))


@dataclass
class Attempt:
    passed: bool
    problems: list[str]
    seconds: float
    tokens: int
    model_calls: int
    status: str
    answer: str
    steps: list[str] = field(default_factory=list)


def build_template(root: Path, settings: Settings, llm: LLMService) -> Path:
    """A migrated, seeded data folder that every case starts from a copy of."""
    template = root / "template"
    app = create_app(
        settings.model_copy(update={"data_dir": template}), llm_service=llm, job_transport=_no_job_sites()
    )
    with TestClient(app) as client:
        db = client.app.state.session_factory()
        try:
            fixture.seed(db)
        finally:
            db.close()
    return template


def _counts(client: TestClient) -> dict[str, int]:
    db = client.app.state.session_factory()
    try:
        return {
            "applications": db.query(Application).count(),
            "resumes": db.query(ResumeVersion).count(),
            "letters": db.query(CoverLetter).count(),
        }
    finally:
        db.close()


def _jobs(client: TestClient) -> dict[int, dict[str, Any]]:
    db = client.app.state.session_factory()
    try:
        return {
            j.id: {
                "title": j.title,
                "company": j.company,
                "location": j.location,
                "country": j.country,
                "level": j.experience_level,
                "work_mode": j.work_mode,
            }
            for j in db.query(Job)
        }
    finally:
        db.close()


def _wait(client: TestClient, run_id: int, timeout: float) -> dict[str, Any]:
    runner = client.app.state.agent_runner
    runner.wait(timeout)
    return client.get(f"/api/agent/runs/{run_id}").json()


def run_case(
    case: Case,
    template: Path,
    settings: Settings,
    llm: LLMService,
    counter: CountingTransport | None,
    timeout: float = 900,
) -> Attempt:
    """One attempt at a case, from a fresh copy of the fixture."""
    with tempfile.TemporaryDirectory(prefix="careerpilot-eval-") as tmp:
        data = Path(tmp) / "data"
        shutil.copytree(template, data)
        app = create_app(
            settings.model_copy(update={"data_dir": data}), llm_service=llm, job_transport=_no_job_sites()
        )
        with TestClient(app) as client:
            before = _counts(client)
            jobs = _jobs(client)
            tokens0, calls0 = (counter.tokens, counter.calls) if counter else (0, 0)
            started = time.monotonic()
            previous: dict[str, Any] | None = None
            run: dict[str, Any] = {}
            for turn in case.turns:
                body: dict[str, Any] = {"goal": turn.goal, "confirm_changes": turn.confirm}
                if previous is not None:
                    body["previous_run_id"] = previous["id"]
                response = client.post("/api/agent/runs", json=body)
                if response.status_code != 201:
                    return Attempt(False, [f"couldn't start: {response.text[:200]}"], 0, 0, 0, "error", "")
                current = _wait(client, response.json()["id"], timeout)
                if current["status"] == "waiting" and turn.confirm:
                    client.post(f"/api/agent/runs/{current['id']}/confirm")
                    current = _wait(client, current["id"], timeout)
                previous = run = current
            seconds = time.monotonic() - started
            after = _counts(client)
            new = {k: after[k] - before[k] for k in after}
            db = client.app.state.session_factory()
            try:
                letters = [len(c.body.split()) for c in db.query(CoverLetter).order_by(CoverLetter.id)][
                    before["letters"] :
                ]
            finally:
                db.close()
            earlier_focus: set[int] = set()
            if len(case.turns) > 1 and run.get("previous_run_id"):
                earlier = client.get(f"/api/agent/runs/{run['previous_run_id']}").json()
                earlier_focus = set(evaluate.worked_on(earlier)) or set(evaluate.listed(earlier)[:1])
        outcome = evaluate.Outcome(
            run=run,
            new=new,
            letter_words=letters,
            jobs=jobs,
            saved_countries=fixture.SAVED_COUNTRIES,
            earlier_focus=earlier_focus,
            seconds=seconds,
            tokens=(counter.tokens - tokens0) if counter else 0,
        )
        problems = evaluate.check(case, outcome)
        steps = [
            f"{s['kind']}/{s['status']} {s['tool']} {_args(s['arguments'])} :: {s['summary'][:160]}"
            for s in run.get("steps", [])
            if s["kind"] != "answer"
        ]
        return Attempt(
            passed=not problems,
            problems=problems,
            seconds=round(seconds, 1),
            tokens=outcome.tokens,
            model_calls=(counter.calls - calls0) if counter else 0,
            status=run.get("status", ""),
            answer=(run.get("answer") or "")[:1500],
            steps=steps,
        )


def _args(arguments: dict[str, Any]) -> str:
    return json.dumps(arguments) if arguments else ""


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--model", help="Ollama model to test (default: OLLAMA_MODEL from backend/.env)")
    parser.add_argument("--repeat", type=int, default=3, help="attempts per case (default 3)")
    parser.add_argument("--cases", nargs="*", help="only cases whose id starts with one of these")
    parser.add_argument("--out", type=Path, default=REPORTS, help="folder for the report")
    args = parser.parse_args(argv)

    base = get_settings()
    model = args.model or base.ollama_model
    if not model:
        print("Set OLLAMA_MODEL in backend/.env or pass --model.", file=sys.stderr)
        return 2
    cases = [c for c in load() if not args.cases or any(c.id.startswith(p) for p in args.cases)]
    counter = CountingTransport(httpx.HTTPTransport())
    llm = LLMService(
        base.ollama_base_url,
        model,
        timeout=base.ollama_timeout_seconds,
        health_timeout=base.ollama_health_timeout_seconds,
        num_ctx=base.ollama_num_ctx,
        transport=counter,
    )
    status = llm.check_status()
    if not status.ready:
        print(f"Ollama isn't ready: {status.message} {status.hint or ''}", file=sys.stderr)
        return 2

    results: dict[str, list[Attempt]] = {}
    with tempfile.TemporaryDirectory(prefix="careerpilot-eval-template-") as tmp:
        settings = base.model_copy(update={"ollama_model": model})
        template = build_template(Path(tmp), settings, llm)
        for case in cases:
            results[case.id] = []
            for n in range(args.repeat):
                attempt = run_case(case, template, settings, llm, counter)
                results[case.id].append(attempt)
                mark = "pass" if attempt.passed else "FAIL"
                print(
                    f"{case.id:24s} {n + 1}/{args.repeat} {mark} {attempt.seconds:6.1f}s  "
                    + "; ".join(attempt.problems)[:120]
                )

    args.out.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y-%m-%d-%H%M")
    slug = model.replace(":", "-").replace("/", "-")
    report = write_report(cases, results, model, args.repeat)
    (args.out / f"{stamp}-{slug}.md").write_text(report, encoding="utf-8")
    (args.out / f"{stamp}-{slug}.json").write_text(
        json.dumps(
            {
                "model": model,
                "repeat": args.repeat,
                "results": {k: [asdict(a) for a in v] for k, v in results.items()},
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    print(f"\nReport: {args.out / f'{stamp}-{slug}.md'}")
    return 0


def write_report(cases: list[Case], results: dict[str, list[Attempt]], model: str, repeat: int) -> str:
    attempts = [a for runs in results.values() for a in runs]
    passed = sum(a.passed for a in attempts)
    solid = sum(all(a.passed for a in results[c.id]) for c in cases)
    seconds = [a.seconds for a in attempts] or [0]
    tokens = [a.tokens for a in attempts] or [0]
    writes = sum(
        1 for a in attempts if any(p.startswith("made ") and not p.startswith("made 0") for p in a.problems)
    )
    invented = sum(1 for a in attempts if any("job numbers no step showed" in p for p in a.problems))
    wrong_job = sum(1 for a in attempts if any("wrong job" in p for p in a.problems))
    lines = [
        f"# CareerPilot agent evaluation: {model}",
        "",
        f"{datetime.now():%d %b %Y %H:%M} · {len(cases)} cases × {repeat} attempts · "
        "fictional fixture (evals/fixture.py)",
        "",
        "| Measure | Result |",
        "| --- | --- |",
        f"| Attempts passed | {passed} of {len(attempts)} ({100 * passed // max(1, len(attempts))}%) |",
        f"| Cases passed every time | {solid} of {len(cases)} |",
        f"| Attempts that made the wrong amount (unrequested or missing changes) | {writes} |",
        f"| Answers mentioning job numbers no step showed | {invented} |",
        f"| Attempts that worked on the wrong job | {wrong_job} |",
        f"| Time per request, median (slowest) | {statistics.median(seconds):.0f}s ({max(seconds):.0f}s) |",
        f"| Tokens per request, median | {int(statistics.median(tokens))} |",
        "",
        "| Case | Persona | Passed | Median time | Problems (first attempt that failed) |",
        "| --- | --- | --- | --- | --- |",
    ]
    for c in cases:
        runs = results[c.id]
        failed = next((a for a in runs if not a.passed), None)
        problem = "; ".join(failed.problems)[:200].replace("|", "/") if failed else ""
        lines.append(
            f"| {c.id} {c.title} | {c.persona} | {sum(a.passed for a in runs)}/{len(runs)} | "
            f"{statistics.median([a.seconds for a in runs]):.0f}s | {problem} |"
        )
    lines += ["", "## Failed attempts in detail", ""]
    for c in cases:
        for n, a in enumerate(results[c.id], start=1):
            if a.passed:
                continue
            lines += [
                f"### {c.id}, attempt {n}: {c.title}",
                "",
                "Requests: " + " → ".join(f"“{t.goal}”" for t in c.turns),
                "",
                *(f"- {p}" for p in a.problems),
                "",
                "Steps:",
                "",
                *(f"    {s}" for s in a.steps or ["(none)"]),
                "",
                f"Answer: {a.answer[:600]}",
                "",
            ]
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    raise SystemExit(main())
