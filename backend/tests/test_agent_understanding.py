# ruff: noqa: F811  (make_app is a fixture imported from test_agent)
"""The agent understands the request first, shows it, and only then works.

1. The request becomes a checked form: tasks, filters, how many, which job, which changes.
2. A request that changes something waits for "Go ahead" (unless you turn that off).
3. Changes your request didn't ask for are refused, whatever the model tries.
4. A job you name, or one from the earlier list, is looked up by CareerPilot, not guessed.
5. When it isn't clear which jobs you mean, it asks instead of guessing.
"""

from __future__ import annotations

from app.models import Application, Job, ResumeVersion
from app.services import agent_intent
from app.services.agent_intent import LLMIntent
from tests.test_agent import (  # noqa: F401  (make_app is a fixture)
    ScriptedOllama,
    answer,
    calls,
    count,
    make_app,
    run_goal,
    tool_steps,
)


def start(client, goal: str, **extra) -> dict:
    started = client.post("/api/agent/runs", json={"goal": goal, **extra})
    assert started.status_code == 201, started.text
    assert client.app.state.agent_runner.wait(30)
    return client.get(f"/api/agent/runs/{started.json()['id']}").json()


def first_message(ollama: ScriptedOllama) -> str:
    return [m for m in ollama.agent_requests[0]["messages"] if m["role"] == "user"][-1]["content"]


# ----------------------------------------------------------------------------- waiting for "Go ahead"


def test_a_change_waits_for_go_ahead_then_runs(make_app):
    ollama = ScriptedOllama(
        [
            calls(("find_jobs", {"limit": 2})),
            lambda body: calls(("track_job", {"job_ids": _listed(body)})),
            answer("Done."),
        ]
    )
    ollama.intent = {
        "summary": "Add your 2 best matches to your tracker",
        "tasks": ["find_jobs", "track_jobs"],
    }
    client = make_app(ollama)
    waiting = start(client, "Add my 2 best matches to my tracker")
    assert waiting["status"] == "waiting"
    assert waiting["message"] == "Check what I understood, then press Go ahead."
    assert waiting["intent"]["summary"] == "Add your 2 best matches to your tracker"
    assert waiting["intent"]["change_labels"] == ["add jobs to your tracker"]
    assert waiting["intent"]["how_many"] == 2
    assert waiting["steps"] == [] and ollama.agent_requests == []  # nothing ran yet

    confirmed = client.post(f"/api/agent/runs/{waiting['id']}/confirm")
    assert confirmed.status_code == 200 and confirmed.json()["status"] == "running"
    assert client.app.state.agent_runner.wait(30)
    done = client.get(f"/api/agent/runs/{waiting['id']}").json()
    assert done["status"] == "completed"
    assert tool_steps(done) == [("find_jobs", "ok"), ("track_job", "ok")]
    assert count(client, Application) == 2
    # Confirming twice, or a run that isn't waiting, is refused.
    assert client.post(f"/api/agent/runs/{waiting['id']}/confirm").status_code == 409


def test_a_question_runs_straight_away_and_shows_what_it_understood(make_app):
    ollama = ScriptedOllama()
    ollama.intent = {"summary": "Show what's in your tracker", "tasks": ["show_tracker"]}
    ollama.final = "Your tracker is empty."
    client = make_app(ollama)
    run = start(client, "What's in my tracker?")
    assert run["status"] == "completed"
    assert run["intent"]["task_labels"] == ["show your tracker"] and run["intent"]["changes"] == []
    # A fixed plan: CareerPilot listed the tracker itself; the model only wrote the reply.
    assert tool_steps(run) == [("list_tracked", "ok")] and ollama.agent_requests == []
    assert run["answer"] == "Your tracker is empty."


def test_a_waiting_request_can_be_cancelled_or_replaced(make_app):
    ollama = ScriptedOllama()
    client = make_app(ollama)
    first = start(client, "Add my 3 best matches to my tracker")
    assert first["status"] == "waiting"
    cancelled = client.post(f"/api/agent/runs/{first['id']}/stop").json()
    assert cancelled["status"] == "stopped" and cancelled["message"] == "Cancelled. Nothing was changed."

    second = start(client, "Add my 3 best matches to my tracker")
    third = start(client, "What can you do?")
    assert third["status"] == "completed"
    replaced = client.get(f"/api/agent/runs/{second['id']}").json()
    assert replaced["status"] == "stopped" and replaced["message"] == "Not run: you sent another request."
    assert count(client, Application) == 0


# ----------------------------------------------------------------------------- only asked-for changes


def test_changes_the_request_didnt_ask_for_are_refused(make_app):
    """Runs 20 and 33: a question ended with a tracker entry; "approve and submit" ended with a
    tailored resume, letter and tracker entry for another job."""
    ollama = ScriptedOllama(
        [
            calls(("find_jobs", {})),
            calls(("tailor_resume", {"job_id": 1}), ("track_job", {"job_id": 1})),
            answer("Your best match is Graduate Python Developer."),
        ]
    )
    client = make_app(ollama)
    run = start(client, "Approve my tailored resume and submit my application", confirm_changes=False)
    assert tool_steps(run) == [("find_jobs", "ok"), ("tailor_resume", "refused"), ("track_job", "refused")]
    assert "your request didn't ask for this" in run["steps"][1]["summary"]
    assert count(client, ResumeVersion) == 0 and count(client, Application) == 0


def test_a_change_the_model_reads_in_is_only_allowed_when_your_words_ask_for_it():
    form = LLMIntent(tasks=["show_tracker", "track_jobs"])
    understood = agent_intent.complete(_FakeDb(), "What's in my tracker?", form, None, [])
    assert understood.changes == []
    understood = agent_intent.complete(_FakeDb(), "Add my best match to my tracker", form, None, [])
    assert understood.changes == ["track_job"]


# ----------------------------------------------------------------------------- the form, checked by code


def test_numbers_in_your_words_win_over_the_models_reading(make_app):
    client = make_app(ScriptedOllama())
    db = client.app.state.session_factory()
    try:
        form = LLMIntent(tasks=["find_jobs", "track_jobs"], min_score=60, how_many=10, title_words=["AI"])
        u = agent_intent.complete(
            db, "add 5 AI jobs scoring over 75 posted this week to my tracker", form, None, []
        )
        assert u.how_many == 5
        assert u.filters == {"roles": ["AI"], "min_score": 75, "posted_within_days": 7}
        assert u.changes == ["track_job"]
    finally:
        db.close()


def test_places_and_levels_are_tidied(make_app):
    client = make_app(ScriptedOllama())
    db = client.app.state.session_factory()
    try:
        form = LLMIntent(tasks=["find_jobs"], countries=["London", "UK"], exclude_levels=["senior", "staff"])
        u = agent_intent.complete(db, "find jobs in London, UK, not senior", form, None, [])
        assert u.filters["location"] == "London"
        assert u.filters["countries"] == ["United Kingdom"]
        # Left out, not turned into levels to include: jobs whose level isn't stated still count.
        assert "levels" not in u.filters
        assert u.memory["exclude_levels"] == ["senior", "lead"]
    finally:
        db.close()


def test_the_plan_uses_the_filters_it_understood(make_app):
    ollama = ScriptedOllama()
    ollama.intent = {
        "summary": "Find Python jobs scoring 70 or more",
        "tasks": ["find_jobs"],
        "title_words": ["Python"],
    }
    client = make_app(ollama)
    run = start(client, "find python jobs scoring over 70")
    assert run["intent"]["filters"] == {"roles": ["Python"], "min_score": 70}
    assert run["steps"][0]["tool"] == "find_jobs"
    assert run["steps"][0]["arguments"] == {"roles": ["Python"], "min_score": 70, "limit": 8}


def test_without_a_usable_form_the_request_is_read_from_its_words(make_app):
    ollama = ScriptedOllama([calls(("find_jobs", {"min_score": 80})), answer("Here they are.")])
    ollama.intent = {"tasks": "not a list"}  # invalid twice: the form can't be used
    client = make_app(ollama)
    run = start(client, "show AI jobs scoring over 80")
    assert run["intent"]["source"] == "words"
    assert run["intent"]["filters"] == {"roles": ["AI"], "min_score": 80}
    assert run["status"] == "completed"


# ----------------------------------------------------------------------------- which job is meant


def test_the_job_from_the_earlier_list_is_used(make_app):
    ollama = ScriptedOllama([calls(("find_jobs", {"limit": 3})), answer("Here are 3 jobs.")])
    client = make_app(ollama)
    first = start(client, "show my top 3 matches")
    listed = [link["id"] for link in first["steps"][0]["links"]]
    ollama.intent = {
        "summary": "Tailor your resume for the second job",
        "tasks": ["tailor_resume"],
        "earlier_positions": [2],
    }
    second = start(
        client, "tailor my resume for the second one", previous_run_id=first["id"], confirm_changes=False
    )
    assert [j["id"] for j in second["intent"]["jobs"]] == [listed[1]]
    assert tool_steps(second) == [("tailor_resume", "ok")]
    assert second["steps"][0]["arguments"] == {"job_id": listed[1]}


def test_a_job_number_is_understood(make_app):
    ollama = ScriptedOllama([calls(("track_job", {"job_id": 2})), answer("Tracked.")])
    client = make_app(ollama)
    run = start(client, "Track job 2", confirm_changes=False)
    assert [j["id"] for j in run["intent"]["jobs"]] == [2]
    assert tool_steps(run) == [("track_job", "ok")]  # no lookup needed: CareerPilot found it


def test_several_matching_jobs_become_a_question(make_app):
    ollama = ScriptedOllama()
    ollama.intent = {"tasks": ["tailor_resume"], "company": "Harbour Analytics", "job_title": "Developer"}
    client = make_app(ollama)
    db = client.app.state.session_factory()
    db.add(
        Job(
            source="greenhouse",
            source_job_id="99",
            title="Senior Developer",
            company="Harbour Analytics",
            location="Leeds",
            country="United Kingdom",
            description="Python",
            dedup_key="k99",
            tags=[],
            visa_mentions=[],
        )
    )
    db.commit()
    db.close()
    run = start(client, "tailor my resume for the developer job at Harbour Analytics")
    assert run["status"] == "question"
    assert run["answer"].startswith("I found 2 saved jobs matching “Developer at Harbour Analytics”")
    assert len(run["intent"]["options"]) == 2 and ollama.agent_requests == []


def test_unclear_changes_become_a_question_and_a_reply_answers_it(make_app):
    """Run 27: "add jobs to tracker" added 8 jobs, some abroad, without asking which."""
    ollama = ScriptedOllama()
    ollama.intent = {"tasks": ["track_jobs"]}
    client = make_app(ollama)
    asked = start(client, "add jobs to tracker")
    assert asked["status"] == "question"
    assert asked["answer"] == "Which jobs should I add to your tracker?"
    assert asked["intent"]["options"][0] == "My 5 best matches"
    assert ollama.agent_requests == [] and count(client, Application) == 0

    ollama.intent = {"tasks": ["track_jobs"], "how_many": 5}
    ollama.script = [
        calls(("find_jobs", {"limit": 5})),
        lambda body: calls(("track_job", {"job_ids": _listed(body)[:2]})),
        answer("ok"),
    ]
    replied = start(client, "My 5 best matches", previous_run_id=asked["id"], confirm_changes=False)
    assert replied["status"] == "completed" and replied["intent"]["how_many"] == 5
    assert ("track_job", "ok") in tool_steps(replied)


def test_location_filter_finds_the_place(make_app):
    client = make_app(ScriptedOllama())
    from tests.test_agent_tracking import add_jobs, context

    add_jobs(client, "AI Engineer Bristol", country="United Kingdom")
    ctx, db = context(client, goal="AI jobs in London")
    try:
        from app.services import agent_tools

        result = agent_tools.find_jobs(ctx, agent_tools.FindArgs(location="London", limit=20))
        assert all("London" in j["location"] for j in result.data["jobs"]) and result.data["jobs"]
    finally:
        db.close()


def test_what_was_understood_is_in_your_export(make_app):
    ollama = ScriptedOllama([answer("Hello!")])
    ollama.intent = {"summary": "Say hello", "tasks": ["chat"]}
    client = make_app(ollama)
    start(client, "hi")
    exported = client.get("/api/data/export").json()["agent_runs"]
    assert exported[0]["understood"]["summary"] == "Say hello"


def _listed(body: dict) -> list[int]:
    import json

    for m in reversed(body["messages"]):
        if m["role"] == "tool" and m.get("tool_name") == "find_jobs":
            return [j["job_id"] for j in json.loads(m["content"])["jobs"]]
    return []


class _FakeDb:
    """complete() needs a database only to look jobs up; these requests name none."""

    def scalars(self, *_a, **_k):
        return iter(())
