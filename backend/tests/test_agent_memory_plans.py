# ruff: noqa: F811  (make_app is a fixture imported from test_agent)
"""Stage 3: working memory across replies, facts written by CareerPilot, and fixed plans.

- Memory: "forget that one", "no internships", "I'm not a student any more" carry through the
  replies that follow, and CareerPilot enforces them in code (run 19 tailored the job you said to
  forget).
- Facts: job lists carry company, place, score and tracker stage written by CareerPilot.
- Fixed plans: common requests (show the tracker, find jobs, add to the tracker, prepare
  applications, explain a match, search) run a fixed sequence of tools in code; the model only
  writes the summary, which is then checked like any other answer.
"""

from __future__ import annotations

from app.models import Application, CoverLetter, ResumeVersion
from tests.job_fixtures import FakeJobSites
from tests.test_agent import (  # noqa: F401  (make_app is a fixture)
    ScriptedOllama,
    answer,
    calls,
    count,
    make_app,
    run_goal,
    tool_steps,
)
from tests.test_agent_understanding import start


def listed(run: dict, position: int = 0) -> list[int]:
    finds = [s for s in run["steps"] if s["kind"] == "tool" and s["tool"] == "find_jobs"]
    return [link["id"] for link in finds[position]["links"]]


# ----------------------------------------------------------------------------- working memory


def test_forget_that_one_stays_forgotten_through_the_replies(make_app):
    """Run 19: "ok forget that one since I'm not a student any more, show my top 3 other matches"."""
    ollama = ScriptedOllama(
        [calls(("find_jobs", {})), calls(("get_match", {"job_id": 1})), answer("A good fit.")]
    )
    client = make_app(ollama)
    first = start(client, "Why am I a good match for Graduate Python Developer?")
    assert ("get_match", "ok") in tool_steps(first)

    ollama.intent = {
        "summary": "Show your top 3 other matches",
        "tasks": ["find_jobs"],
        "how_many": 3,
        "exclude_earlier_positions": [1],
        "remember": ["Not a student any more"],
    }
    second = start(
        client,
        "ok forget that one since I'm not a student any more. show my top 3 other matches",
        previous_run_id=first["id"],
    )
    memory = second["intent"]["memory"]
    assert [j["id"] for j in memory["excluded"]] == [1]
    assert memory["notes"] == ["Not a student any more"]
    assert 1 not in listed(second) and listed(second)
    assert count(client, ResumeVersion) == 0  # nothing was tailored (run 19 made a resume and a letter)

    # A later reply still remembers, and CareerPilot refuses to work on the job ruled out.
    ollama.intent = {}
    ollama.script = [calls(("tailor_resume", {"job_id": 1})), answer("I couldn't.")]
    third = start(
        client, "tailor my resume for my best match", previous_run_id=second["id"], confirm_changes=False
    )
    assert [j["id"] for j in third["intent"]["memory"]["excluded"]] == [1]
    assert tool_steps(third) == [("tailor_resume", "refused")]
    assert "you asked to leave that job out" in third["steps"][0]["summary"]


def test_forget_that_one_is_understood_even_when_the_model_misses_it(make_app):
    ollama = ScriptedOllama([calls(("find_jobs", {})), calls(("get_match", {"job_id": 2})), answer("ok")])
    client = make_app(ollama)
    first = start(client, "How well do I match Junior Backend Engineer?")
    ollama.intent = {"summary": "Show other matches", "tasks": ["find_jobs"]}
    second = start(client, "forget that one, show me others", previous_run_id=first["id"])
    assert [j["id"] for j in second["intent"]["memory"]["excluded"]] == [2]
    assert 2 not in listed(second)


def test_no_internships_is_remembered_and_applied(make_app):
    ollama = ScriptedOllama()
    ollama.intent = {"summary": "Show your best matches", "tasks": ["find_jobs"]}
    client = make_app(ollama)
    first = start(client, "show my best matches, no internships")
    assert first["intent"]["memory"]["exclude_levels"] == ["internship"]
    assert 3 not in listed(first)  # job 3 is the Python Developer Intern role
    second = start(client, "show me more", previous_run_id=first["id"])
    assert second["intent"]["memory"]["exclude_levels"] == ["internship"] and 3 not in listed(second)
    fresh = start(client, "show my best matches")
    assert fresh["intent"]["memory"] == {} and 3 in listed(fresh)  # a new request starts afresh


def test_them_means_the_jobs_just_shown(make_app):
    ollama = ScriptedOllama()
    ollama.intent = {"summary": "Find Python jobs", "tasks": ["find_jobs"], "title_words": ["Python"]}
    client = make_app(ollama)
    first = start(client, "find python jobs")
    shown = listed(first)
    ollama.intent = {"summary": "Add them to your tracker", "tasks": ["track_jobs"]}
    second = start(client, "now add them to my tracker", previous_run_id=first["id"], confirm_changes=False)
    assert [j["id"] for j in second["intent"]["jobs"]] == shown
    assert tool_steps(second) == [("track_job", "ok")]
    assert count(client, Application) == len(shown)


# ----------------------------------------------------------------------------- facts


def test_job_lists_carry_facts_written_by_careerpilot(make_app):
    ollama = ScriptedOllama()
    ollama.intent = {"summary": "Show your best matches", "tasks": ["find_jobs"]}
    client = make_app(ollama)
    client.post("/api/applications", json={"job_id": 2})
    run = start(client, "show my best matches")
    details = {link["id"]: link["detail"] for link in run["steps"][0]["links"]}
    assert details[1].startswith("Harbour Analytics · London, United Kingdom · score ")
    assert "in tracker:" not in details[1]


# ----------------------------------------------------------------------------- fixed plans


def test_add_my_best_python_jobs_runs_a_fixed_plan(make_app):
    ollama = ScriptedOllama()
    ollama.intent = {
        "summary": "Add your 2 best Python matches to your tracker",
        "tasks": ["find_jobs", "track_jobs"],
        "title_words": ["Python"],
        "how_many": 2,
    }
    ollama.final = "I added Graduate Python Developer and Python Developer Intern to your tracker."
    client = make_app(ollama)
    run = start(client, "add my 2 best python jobs to my tracker", confirm_changes=False)
    assert tool_steps(run) == [("find_jobs", "ok"), ("track_job", "ok")]
    assert run["steps"][0]["arguments"] == {"roles": ["Python"], "limit": 2}
    assert ollama.agent_requests == []  # no tool choices left to the model
    assert count(client, Application) == 2
    summary_request = ollama.plain_requests[0]["messages"][-1]["content"]
    assert (
        "What CareerPilot did (facts):" in summary_request
        and "Added 2 jobs to your tracker" in summary_request
    )
    assert run["answer"] == ollama.final


def test_prepare_my_best_application_makes_all_three(make_app):
    ollama = ScriptedOllama()
    ollama.intent = {
        "summary": "Prepare an application for your best match",
        "tasks": ["prepare_applications"],
    }
    client = make_app(ollama)
    run = start(client, "prepare an application for my best match", confirm_changes=False)
    assert tool_steps(run) == [
        ("find_jobs", "ok"),
        ("tailor_resume", "ok"),
        ("draft_cover_letter", "ok"),
        ("track_job", "ok"),
    ]
    assert (
        count(client, ResumeVersion) == 1
        and count(client, CoverLetter) == 1
        and count(client, Application) == 1
    )
    assert sorted(m["kind"] for m in run["made"]) == ["application", "letter", "resume"]


def test_explaining_a_named_job_is_a_fixed_plan(make_app):
    ollama = ScriptedOllama()
    ollama.intent = {"summary": "Explain how well you match job 1", "tasks": ["explain_match"]}
    client = make_app(ollama)
    run = start(client, "how well do I match job 1?")
    assert tool_steps(run) == [("get_match", "ok")]
    assert run["steps"][0]["arguments"] == {"job_id": 1}


def test_search_then_list_is_a_fixed_plan(make_app):
    ollama = ScriptedOllama()
    ollama.intent = {"summary": "Search for new jobs", "tasks": ["search_new_jobs"]}
    client = make_app(ollama, sites=FakeJobSites())
    run = start(client, "search for new jobs")
    assert [s["tool"] for s in run["steps"] if s["kind"] == "tool"] == ["search_jobs", "find_jobs"]


def test_a_plan_summary_is_still_checked(make_app):
    ollama = ScriptedOllama()
    ollama.intent = {"summary": "Add your best match to your tracker", "tasks": ["track_jobs"], "how_many": 1}
    ollama.final = "I added job 999 to your tracker."  # invents a job number, twice
    client = make_app(ollama)
    run = start(client, "add my best match to my tracker", confirm_changes=False)
    assert tool_steps(run) == [("find_jobs", "ok"), ("track_job", "ok")]
    assert any(
        "job number 999, which no step returned" in s["summary"] for s in run["steps"] if s["kind"] == "check"
    )


def test_nothing_found_ends_the_plan_without_changes(make_app):
    ollama = ScriptedOllama()
    ollama.intent = {
        "summary": "Add astronaut jobs to your tracker",
        "tasks": ["track_jobs"],
        "title_words": ["Astronaut"],
    }
    ollama.final = "No saved astronaut jobs matched, so nothing was added."
    client = make_app(ollama)
    run = start(client, "add astronaut jobs to my tracker", confirm_changes=False)
    assert tool_steps(run) == [("find_jobs", "ok")]
    assert count(client, Application) == 0
    assert run["answer"] == ollama.final


def test_unusual_requests_still_go_to_the_step_by_step_agent(make_app):
    ollama = ScriptedOllama([calls(("get_profile", {})), answer("You have 3 skills.")])
    ollama.intent = {"summary": "Talk about your profile", "tasks": ["chat"]}
    client = make_app(ollama)
    run = start(client, "what does my profile say about me?")
    assert tool_steps(run) == [("get_profile", "ok")] and len(ollama.agent_requests) == 2
