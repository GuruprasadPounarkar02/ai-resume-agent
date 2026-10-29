# ruff: noqa: F811  (make_app is a fixture imported from test_agent)
"""The AI agent with many jobs at once: what a 7B model did with "shortlist 10 AI jobs and add them
to my tracker", and what CareerPilot now does about it.

The model listed ten jobs, then wrote "I have called track_job for the following jobs" without
calling anything, twice. These tests replay that and check that the agent is told exactly which
call to make, that it can add all ten in one call, and that you're told plainly if it still stops
short.
"""

from __future__ import annotations

import json
import re
from datetime import timedelta
from types import SimpleNamespace

from app.models import Application, Job
from app.services import agent_checks, agent_tools
from app.services.agent_tools import TOOLS, ToolContext
from app.utils.timeutil import utcnow
from tests.job_fixtures import FakeJobSites
from tests.tailoring_fixtures import JOB_DESCRIPTION
from tests.test_agent import (  # noqa: F401  (make_app is a fixture)
    ScriptedOllama,
    answer,
    calls,
    count,
    make_app,
    run_goal,
    tool_steps,
)


def add_jobs(client, *titles: str, country: str = "United Kingdom", posted_days_ago: int = 0) -> list[int]:
    db = client.app.state.session_factory()
    try:
        jobs = [
            Job(
                source="reed",
                source_job_id=f"{title}-{country}",
                title=title,
                company=f"Company {n}",
                location="London" if country == "United Kingdom" else "Elsewhere",
                country=country,
                work_mode="hybrid",
                experience_level="junior",
                description=JOB_DESCRIPTION,
                dedup_key=f"extra-{title}-{country}",
                tags=[],
                visa_mentions=[],
                posted_at=utcnow() - timedelta(days=posted_days_ago),
                apply_url=f"https://example.com/{n}",
            )
            for n, title in enumerate(titles)
        ]
        db.add_all(jobs)
        db.commit()
        return [j.id for j in jobs]
    finally:
        db.close()


def context(client, **extra) -> tuple[ToolContext, object]:
    db = client.app.state.session_factory()
    ctx = ToolContext(
        db=db,
        llm=client.app.state.llm_service,
        settings=client.app.state.settings,
        sources=client.app.state.job_sources,
        client_factory=lambda: None,
        **extra,
    )
    return ctx, db


def last_user_message(body: dict) -> str:
    return next(m["content"] for m in reversed(body["messages"]) if m["role"] == "user")


def offered(body: dict) -> list[str]:
    return [t["function"]["name"] for t in body["tools"]]


# ----------------------------------------------------------------------------- the user's run, replayed


def test_shortlist_ten_ai_jobs_and_add_them_to_the_tracker(make_app):
    """What happened: ten jobs listed, then "I have called track_job..." with no call, twice."""
    ollama = ScriptedOllama()
    client = make_app(ollama)
    ai_jobs = add_jobs(client, *[f"AI Engineer {n}" for n in range(12)])
    lie = answer(
        "I have called `track_job` for the following jobs:\n1. AI Engineer 0 (job_id: 6)\n\n"
        "These jobs are now added to your tracker."
    )
    sent: dict = {}

    def follows_the_instruction(body: dict) -> dict:
        # The agent is told the exact call, and offered only that tool.
        sent["nudge"], sent["tools"] = last_user_message(body), offered(body)
        ids = json.loads(re.search(r'\{"job_ids": (\[[\d, ]+\])\}', sent["nudge"]).group(1))
        return calls(("track_job", {"job_ids": ids}))

    ollama.script = [
        calls(("find_jobs", {"roles": ["AI"], "min_score": 60, "limit": 10})),
        lie,
        follows_the_instruction,
        answer("I added 10 AI jobs to your tracker."),
    ]
    run = run_goal(client, "shortlist 10 AI jobs which has scoring above 60% and add it to tracker")

    assert tool_steps(run) == [("find_jobs", "ok"), ("track_job", "ok")]
    listed = [link["id"] for link in run["steps"][0]["links"]]
    assert len(listed) == 10 and set(listed) <= set(ai_jobs)
    assert "you never called track_job" in sent["nudge"]
    assert f'{{"job_ids": {json.dumps(listed)}}}' in sent["nudge"]
    assert "you must make the tool call itself" in sent["nudge"]
    assert sent["tools"] == ["track_job"]
    track = run["steps"][-2]
    assert track["summary"].startswith("Added 10 jobs to your tracker: AI Engineer")
    assert len(track["links"]) == 10
    assert count(client, Application) == 10
    assert run["answer"] == "I added 10 AI jobs to your tracker."
    # The tools offered go back to all of them after the nudge turn.
    assert len(offered(ollama.agent_requests[-1])) == len(TOOLS)


def test_a_model_that_never_tracks_gets_a_correction_and_the_shortfall(make_app):
    lie = answer("These jobs are now added to your tracker.")
    ollama = ScriptedOllama([calls(("find_jobs", {"min_score": 0, "limit": 3})), lie, lie, lie])
    ollama.final = lie["content"]
    client = make_app(ollama)
    run = run_goal(client, "Add my 3 best jobs to my tracker")
    assert count(client, Application) == 0
    assert run["answer"].startswith("CareerPilot check: the answer below mentions tracker entries")


def test_tracking_fewer_than_asked_is_sent_back_then_noted(make_app):
    ollama = ScriptedOllama()
    client = make_app(ollama)
    ollama.script = [
        calls(("find_jobs", {"min_score": 0})),
        lambda body: calls(("track_job", {"job_id": _listed(body)[0]})),
        answer("Done: I added your best job to the tracker."),
        answer("Done."),
        answer("Done."),
    ]
    run = run_goal(client, "Add every job I match to my tracker")
    checks = [s["summary"] for s in run["steps"] if s["kind"] == "check"]
    assert checks[0].startswith("The agent stopped after 1 of 4 tracker entries you asked for.")
    assert run["answer"].startswith("CareerPilot check: the agent added 1 of the 4 jobs you asked for")
    assert '"Add these jobs to your tracker"' in run["answer"]
    nudge = last_user_message(ollama.agent_requests[3])
    assert '{"job_ids": [' in nudge and count(client, Application) == 1


def _listed(body: dict) -> list[int]:
    for m in body["messages"]:
        if m["role"] == "tool" and m.get("tool_name") == "find_jobs":
            return [j["job_id"] for j in json.loads(m["content"])["jobs"]]
    return []


def test_a_reply_uses_the_jobs_the_earlier_request_listed(make_app):
    """ "add these 10 jobs to tracker" as a reply: what the user's second request said."""
    ollama = ScriptedOllama()
    client = make_app(ollama)
    add_jobs(client, *[f"Machine Learning Engineer {n}" for n in range(4)])
    ollama.script = [calls(("find_jobs", {"roles": ["machine learning"]})), answer("Found 4 jobs.")]
    first = run_goal(client, "Find machine learning jobs")
    listed = [link["id"] for link in first["steps"][0]["links"]]
    ollama.script = [
        answer("I've added these jobs to your tracker."),
        lambda body: calls(("track_job", {"job_ids": listed})),
        answer("Added them."),
    ]
    started = client.post(
        "/api/agent/runs",
        json={"goal": "add these 4 jobs to tracker", "previous_run_id": 1, "confirm_changes": False},
    )
    assert started.status_code == 201
    assert client.app.state.agent_runner.wait(30)
    second = client.get(f"/api/agent/runs/{started.json()['id']}").json()
    nudge = last_user_message(ollama.agent_requests[-2])
    assert f'{{"job_ids": {json.dumps(listed)}}}' in nudge
    assert tool_steps(second) == [("track_job", "ok")] and count(client, Application) == 4


def test_nothing_found_means_nothing_to_send_back_for(make_app):
    ollama = ScriptedOllama(
        [calls(("find_jobs", {"query": "astronaut"})), answer("I found no astronaut jobs to add.")]
    )
    client = make_app(ollama)
    run = run_goal(client, "Add astronaut jobs to my tracker")
    assert [s["kind"] for s in run["steps"]] == ["tool", "answer"]


def test_no_need_for_documents_means_none_are_asked_for(make_app):
    ollama = ScriptedOllama()
    client = make_app(ollama)
    ollama.script = [
        calls(("find_jobs", {"limit": 2})),
        lambda body: calls(("track_job", {"job_ids": _listed(body)})),
        answer("Added 2 jobs to your tracker."),
    ]
    run = run_goal(
        client,
        "search for AI jobs and add them to tracker, no need to create tailored resume or cover letter",
    )
    assert not [s for s in run["steps"] if s["kind"] == "check"]


# ----------------------------------------------------------------------------- the tools


def test_track_job_takes_several_ids_and_counts_jobs_against_the_limit(make_app):
    client = make_app(ScriptedOllama())
    ids = add_jobs(client, "AI Engineer A", "AI Engineer B", "AI Engineer C")
    ctx, db = context(client)
    try:
        args = TOOLS["track_job"].args
        assert args.model_validate({"job_ids": "1, 2"}).ids() == [1, 2]
        assert args.model_validate({"job_id": [1, 2]}).ids() == [1, 2]
        assert args.model_validate({"job_id": 1, "job_ids": [1, 2]}).ids() == [1, 2]

        ctx.used["track_job"] = 8  # 8 of the 10 used already
        result = agent_tools.track_job(ctx, args.model_validate({"job_ids": [*ids, 999]}))
        assert [a["job_id"] for a in result.data["added"]] == ids[:2]
        assert "2 more" in result.data["not_added"]  # AI Engineer C and 999
        assert ctx.used["track_job"] == 9  # +1 more when the agent counts this call
        assert result.summary.startswith(
            "Added 2 jobs to your tracker: AI Engineer A at Company 0, AI Engineer B"
        )
        assert "2 not added: the limit is 10 per request." in result.summary

        ctx.used["track_job"] = 0
        again = agent_tools.track_job(ctx, args.model_validate({"job_ids": [ids[0], 999]}))
        assert again.data["already_tracked"][0]["job_id"] == ids[0]
        assert again.data["problems"] == ["There is no job with id 999. Use a job_id from find_jobs."]
        assert "1 was already there" in again.summary and "1 couldn't be added" in again.summary
    finally:
        db.close()


def test_find_jobs_filters_by_title_words_place_and_date(make_app):
    client = make_app(ScriptedOllama())
    ai = add_jobs(client, "AI Engineer", "Gen AI Developer")
    maintenance = add_jobs(client, "Maintenance Planner")
    abroad = add_jobs(client, "AI Researcher", country="France")
    old = add_jobs(client, "AI Lead", posted_days_ago=10)
    ctx, db = context(client, goal="AI jobs in London posted this week")
    try:
        found = agent_tools.find_jobs(ctx, agent_tools.FindArgs(roles=["AI"], limit=20))
        ids = {j["job_id"] for j in found.data["jobs"]}
        assert set(ai + abroad + old) <= ids and not ids & set(maintenance)  # whole words only
        assert ctx.listed == [j["job_id"] for j in found.data["jobs"]] and ctx.looked

        london = agent_tools.find_jobs(
            ctx, agent_tools.FindArgs(roles=["AI"], countries=["London"], posted_within_days=7)
        )
        assert {j["job_id"] for j in london.data["jobs"]} == set(ai)

        # A country the request never mentioned is ignored, and you're told.
        invented = agent_tools.find_jobs(ctx, agent_tools.FindArgs(roles=["AI"], countries=["United States"]))
        assert {j["job_id"] for j in invented.data["jobs"]} == ids
        assert "Didn't limit it to United States, which you didn't ask for." in invented.summary
        assert "didn't ask" in invented.data["ignored"]
        assert '"job_ids": [' in invented.data["next"]
    finally:
        db.close()


def test_search_uses_saved_countries_instead_of_invented_ones(make_app):
    sites = FakeJobSites()
    ollama = ScriptedOllama([calls(("search_jobs", {"countries": ["United States"]})), answer("Searched.")])
    client = make_app(ollama, sites=sites)
    run = run_goal(client, "search for AI jobs posted yesterday")
    step = next(s for s in run["steps"] if s["kind"] == "tool")
    assert "Used your saved countries instead of United States" in step["summary"]
    result = json.loads(
        next(m for m in ollama.agent_requests[1]["messages"] if m["role"] == "tool")["content"]
    )
    assert "United States" not in result["countries"]


def test_places_the_request_names_are_kept():
    ctx = SimpleNamespace(goal="Find AI jobs in London or the UK, or remote")
    kept, dropped = agent_tools._asked_places(ctx, ["United Kingdom", "uk", "remote", "India"])
    assert kept == ["United Kingdom", "uk", "remote"] and dropped == ["India"]
    assert agent_tools._asked_places(SimpleNamespace(goal=""), ["India"]) == (["India"], [])


def test_an_empty_cover_letter_is_reported_as_empty(make_app, monkeypatch):
    client = make_app(ScriptedOllama())
    ctx, db = context(client)
    empty = SimpleNamespace(id=3, version=1, word_count=0, removed=[])
    monkeypatch.setattr(agent_tools.cover_letter_service, "create_letter", lambda *a, **k: empty)
    try:
        result = agent_tools.draft_cover_letter(ctx, agent_tools.JobArgs(job_id=1))
        assert "your model gave no usable text, so it's empty" in result.summary
        assert "empty" in result.data["problem"]
    finally:
        db.close()


# ----------------------------------------------------------------------------- reading requests


def test_counting_what_the_request_asks_for():
    count_of = agent_checks.wanted_count
    assert (
        count_of("shortlist 10 AI jobs scoring above 60% and add it to tracker", plural_means_all=True) == 10
    )
    assert count_of("prepare the best two for my review", plural_means_all=False) == 2
    assert count_of("add my three best jobs to my tracker", plural_means_all=True) == 3
    assert count_of("add every job scoring over 80 to my tracker", plural_means_all=True) is None
    assert count_of("find AI jobs and add them to my tracker", plural_means_all=True) is None
    assert count_of("find AI jobs and tailor my resume for the best", plural_means_all=False) == 1
    assert count_of("jobs posted 1 day ago", plural_means_all=False) == 1
    assert count_of("add the best job to my tracker", plural_means_all=True) == 1


def test_negated_asks_are_not_asks():
    asked = agent_checks.requested
    assert asked("add AI jobs to tracker no need to create tailored resume or cover letter") == {"track_job"}
    assert asked("don't add anything to my tracker, just tailor my resume for job 5") == {"tailor_resume"}
    assert asked("tailor my resume without a cover letter") == {"tailor_resume"}
    assert asked("prepare 3 applications") == set(agent_checks.ACTIONS)


def test_nudges_name_the_exact_calls():
    text = agent_checks.nudge(
        {"track_job", "tailor_resume"}, set(), False, {"track_job": [5, 9], "tailor_resume": [5]}
    )
    assert 'Call track_job now with {"job_ids": [5, 9]}.' in text
    assert 'Call tailor_resume with {"job_id": 5}.' in text
    assert "Call find_jobs to get job_id values, then call draft_cover_letter." in agent_checks.nudge(
        {"draft_cover_letter"}, set(), False, {}
    )


def test_several_tool_calls_written_as_text_one_per_line():
    from app.services.llm_service import _tool_calls_from_text

    text = (
        '{"name": "track_job", "arguments": {"job_id": 5}}\n{"name": "track_job", "arguments": {"job_id": 9}}'
    )
    assert [c.arguments for c in _tool_calls_from_text(text, {"track_job"})] == [{"job_id": 5}, {"job_id": 9}]
    assert _tool_calls_from_text('{"name": "track_job", "arguments": {}} and some words', {"track_job"}) == []
