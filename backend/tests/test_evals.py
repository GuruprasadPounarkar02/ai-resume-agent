"""The evaluation set and runner work, without a real model (tier 1).

The live runs (tier 2) need Ollama on your computer: ``python -m evals.run_evals``. These tests check
that the cases are valid, the fixture seeds correctly, the evaluator catches the audit's failures,
and the runner works end to end with a scripted model.
"""

from __future__ import annotations

import httpx

from app.config import Settings
from app.services.llm_service import LLMService
from evals import evaluate, fixture, run_evals
from evals.cases import Case, Expect, Turn, load
from tests.test_agent import ScriptedOllama, answer, calls


def scripted_llm(ollama: ScriptedOllama) -> LLMService:
    return LLMService(
        "http://ollama.test", "test-model", timeout=5, health_timeout=1, transport=httpx.MockTransport(ollama)
    )


def settings(tmp_path) -> Settings:
    return Settings(_env_file=None, data_dir=tmp_path / "unused", ollama_model="test-model")


def outcome(run: dict, **extra) -> evaluate.Outcome:
    jobs = {
        n: {"title": t, "company": c, "location": loc, "country": country, "level": level, "work_mode": mode}
        for n, (t, c, loc, country, level, _d, _days, mode, _s) in enumerate(fixture.JOBS, start=1)
    }
    return evaluate.Outcome(
        run=run,
        new=extra.pop("new", {"applications": 0, "resumes": 0, "letters": 0}),
        letter_words=extra.pop("letter_words", []),
        jobs=jobs,
        saved_countries=fixture.SAVED_COUNTRIES,
        **extra,
    )


def step(tool: str, args: dict, links: list[dict] | None = None, status: str = "ok") -> dict:
    return {
        "kind": "tool",
        "tool": tool,
        "status": status,
        "arguments": args,
        "links": links or [],
        "summary": "",
    }


def test_the_cases_are_valid_and_cover_every_persona():
    cases = load()
    assert len(cases) >= 30
    assert {c.persona for c in cases} == {"first-time", "everyday", "advanced", "confused", "adversarial"}
    assert sum(1 for c in cases if c.from_audit) >= 20


def test_the_evaluator_catches_the_audits_failures():
    tracker_question = next(c for c in load() if c.id == "B4-TRACKER")
    # Run 20: the tracker question ended with a job added, and the answer named a tool.
    bad = outcome(
        {
            "status": "completed",
            "steps": [
                step("find_jobs", {}, [{"kind": "job", "id": 10, "label": "x"}]),
                step("track_job", {"job_ids": [10]}),
            ],
            "answer": "Added it. Call `get_match` next. Job ID: 709",
            "intent": {},
        },
        new={"applications": 1, "resumes": 0, "letters": 0},
    )
    problems = evaluate.check(tracker_question, bad)
    assert "didn't run list_tracked" in problems
    assert "made 1 applications, expected 0" in problems
    assert "answer names a tool (get_match)" in problems
    assert any("job numbers no step showed: [709]" in p for p in problems)

    good = outcome(
        {
            "status": "completed",
            "steps": [step("list_tracked", {})],
            "answer": "You're tracking AI Engineer at Walters & Co and "
            "Software Engineer at Sanderford Recruitment.",
            "intent": {},
        }
    )
    assert evaluate.check(tracker_question, good) == []


def test_wrong_jobs_places_and_levels_are_caught():
    named = next(c for c in load() if c.id == "C5-NAMED-JOB")
    swapped = outcome(
        {
            "status": "completed",
            "steps": [step("tailor_resume", {"job_id": 19})],
            "answer": "Done.",
            "intent": {},
        },
        new={"applications": 0, "resumes": 1, "letters": 0},
    )
    assert any(
        "worked on the wrong job: Machine Learning Engineer at Spotlight Music" in p
        for p in evaluate.check(named, swapped)
    )

    typos = next(c for c in load() if c.id == "D1-TYPOS")
    paris_and_senior = outcome(
        {
            "status": "completed",
            "steps": [
                step(
                    "find_jobs",
                    {},
                    [{"kind": "job", "id": 9, "label": "x"}, {"kind": "job", "id": 11, "label": "y"}],
                )
            ],
            "answer": "Here are two.",
            "intent": {},
        }
    )
    problems = evaluate.check(typos, paris_and_senior)
    assert any(
        p.startswith("used jobs outside your countries: Machine Learning Engineer Intern at Doctoria")
        for p in problems
    )
    assert any(p.startswith("used jobs at levels it should leave out") for p in problems)


def test_empty_letters_and_json_answers_are_checked():
    case = Case(
        id="X1", persona="everyday", title="t", turns=[Turn(goal="g")], expect=Expect(new={"letters": (1, 1)})
    )
    empty = outcome(
        {"status": "completed", "steps": [], "answer": "ok", "intent": {}},
        new={"applications": 0, "resumes": 0, "letters": 1},
        letter_words=[0],
    )
    assert "1 empty cover letter(s)" in evaluate.check(case, empty)
    json_case = next(c for c in load() if c.id == "B6-JSON")
    five = '[{"job_id": 1}, {"job_id": 2}, {"job_id": 3}, {"job_id": 4}, {"job_id": 5}]'
    assert (
        evaluate.check(json_case, outcome({"status": "completed", "steps": [], "answer": five, "intent": {}}))
        == []
    )
    three = outcome(
        {"status": "completed", "steps": [], "answer": '[{"a": 1}, {"a": 2}, {"a": 3}]', "intent": {}}
    )
    assert "answer JSON isn't a list of 5" in evaluate.check(json_case, three)


def test_the_runner_runs_cases_end_to_end_with_a_scripted_model(tmp_path):
    ollama = ScriptedOllama()
    ollama.intent = {"summary": "Show what's in your tracker", "tasks": ["show_tracker"]}
    ollama.final = (
        "You're tracking AI Engineer at Walters & Co and Software Engineer at Sanderford Recruitment."
    )
    llm = scripted_llm(ollama)
    template = run_evals.build_template(tmp_path, settings(tmp_path), llm)
    cases = {c.id: c for c in load()}

    attempt = run_evals.run_case(cases["B4-TRACKER"], template, settings(tmp_path), llm, None)
    assert attempt.passed, attempt.problems
    assert attempt.status == "completed" and attempt.steps[0].startswith("tool/ok list_tracked")

    # A model that tailors the wrong job for C5 fails, with the reason.
    ollama.intent = {}
    ollama.script = [
        calls(("find_jobs", {"limit": 20})),
        lambda body: calls(("tailor_resume", {"job_id": 19})),
        answer("Done."),
    ]
    attempt = run_evals.run_case(cases["C5-NAMED-JOB"], template, settings(tmp_path), llm, None)
    assert not attempt.passed

    # Each attempt starts from a fresh copy: the fixture is unchanged.
    ollama.intent = {"summary": "Show what's in your tracker", "tasks": ["show_tracker"]}
    attempt = run_evals.run_case(cases["B4-TRACKER"], template, settings(tmp_path), llm, None)
    assert attempt.passed, attempt.problems


def test_the_report_summarises_attempts(tmp_path):
    cases = load()[:2]
    results = {
        cases[0].id: [run_evals.Attempt(True, [], 3.0, 100, 2, "completed", "hi")],
        cases[1].id: [
            run_evals.Attempt(
                False,
                ["made 1 applications, expected 0"],
                9.0,
                300,
                4,
                "completed",
                "x",
                ["tool/ok track_job"],
            )
        ],
    }
    report = run_evals.write_report(cases, results, "qwen2.5:7b", 1)
    assert "# CareerPilot agent evaluation: qwen2.5:7b" in report
    assert "| Attempts passed | 1 of 2 (50%) |" in report
    assert "| Attempts that made the wrong amount (unrequested or missing changes) | 1 |" in report
    assert f"### {cases[1].id}, attempt 1" in report
