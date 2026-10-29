# ruff: noqa: F811  (make_app is a fixture imported from test_agent)
"""Fixes for what the audit of 29 Oct 2026 found when the agent ran on qwen2.5:7b.

Each test replays a real failure from that audit, run numbers in brackets:
- a question ended with a tracker entry, or "ok, forget that one" with documents (runs 19, 20, 38)
- invented job numbers and "I've updated your preferences" reached the user (runs 31, 34)
- a named job already in the tracker couldn't be found, so another was used (runs 28, 30)
- the user's saved countries were thrown away, so Paris jobs were recommended (run 16)
- cover letters came back empty (3 of 7)
- the agent page counted tracker entries it only listed as things it made (run 35)
"""

from __future__ import annotations

import json

from app.models import AgentRun, Application, CoverLetter, ResumeVersion
from app.services import agent_checks, agent_tools
from tests import test_agent
from tests.test_agent import (  # noqa: F401  (make_app is a fixture)
    ScriptedOllama,
    answer,
    calls,
    count,
    make_app,
    run_goal,
    tool_steps,
)
from tests.test_agent_tracking import context


def checks(run: dict) -> list[str]:
    return [s["summary"] for s in run["steps"] if s["kind"] == "check"]


def track(client, job_id: int) -> None:
    assert client.post("/api/applications", json={"job_id": job_id}).status_code == 201


# ----------------------------------------------------------------------------- only what was asked


def test_a_tracker_question_never_makes_anything(make_app):
    """Run 38: the tracker list said "Resume generated" and "tailored resume ... linked"; that was
    read as a claim and the agent was ordered to tailor and write."""
    ollama = ScriptedOllama(
        [
            calls(("list_tracked", {})),
            answer(
                "You have 1 application: **Graduate Python Developer** at Harbour Analytics "
                "(Resume generated), with the tailored resume and cover letter linked."
            ),
        ]
    )
    client = make_app(ollama)
    track(client, 1)
    run = run_goal(client, "What is in my tracker?")
    assert tool_steps(run) == [("list_tracked", "ok")]
    assert checks(run) == []
    assert count(client, ResumeVersion) == 0 and count(client, CoverLetter) == 0
    assert count(client, Application) == 1
    assert run["made"] == []  # listing the tracker made nothing (run 35 showed "10 to review")


def test_a_false_claim_about_unasked_work_is_corrected_not_carried_out(make_app):
    """Run 24: "I tailored your resume" for a request that never asked for one led to three
    tailored resumes. Now the answer is corrected instead."""
    ollama = ScriptedOllama(
        [calls(("find_jobs", {})), answer("I have tailored your resume for Graduate Python Developer.")]
    )
    ollama.final = "Graduate Python Developer at Harbour Analytics is your best match."
    client = make_app(ollama)
    run = run_goal(client, "Which saved job am I the best match for?")
    assert tool_steps(run) == [("find_jobs", "ok")]
    assert count(client, ResumeVersion) == 0
    assert len(checks(run)) == 1 and "CareerPilot asked the agent to correct it" in checks(run)[0]
    rewrite = ollama.plain_requests[-1]["messages"][-1]["content"]
    assert "You said you tailored a resume, but that didn't happen." in rewrite
    assert "don't mention tool names" in rewrite
    assert run["answer"] == "Graduate Python Developer at Harbour Analytics is your best match."


def test_ok_forget_that_one_is_a_new_request_not_a_yes(make_app):
    """Run 19: "ok forget that one ... show my top 3 other matches as a table" inherited "tailor
    your resume" from the earlier answer, and a resume and letter were made for the job to forget."""
    ollama = ScriptedOllama(
        [calls(("find_jobs", {"limit": 2})), answer("Would you like me to tailor your resume for it?")]
    )
    client = make_app(ollama)
    first = run_goal(client, "Which job am I the strongest match for?")
    ollama.script = [calls(("find_jobs", {"limit": 3})), answer("| Title | Company |\n| --- | --- |")]
    started = client.post(
        "/api/agent/runs",
        json={
            "goal": "ok forget that one, show my top 3 other matches as a table",
            "previous_run_id": first["id"],
        },
    )
    assert client.app.state.agent_runner.wait(30)
    second = client.get(f"/api/agent/runs/{started.json()['id']}").json()
    assert checks(second) == [] and count(client, ResumeVersion) == 0
    # A plain "yes" still takes up the offer.
    assert agent_checks.is_affirmative("yes please")
    assert not agent_checks.is_affirmative("yes, but only the top one")


# ----------------------------------------------------------------------------- answers checked


def test_invented_job_numbers_and_settings_changes_are_flagged(make_app):
    """Run 34: "We have updated your job preferences ... New Job ID: 709" — neither was true."""
    lie = "We have updated your job preferences to focus on the United States. New Job ID: 709."
    ollama = ScriptedOllama([calls(("find_jobs", {"limit": 2})), answer(lie)])
    ollama.final = lie  # it says the same again when asked to correct it
    client = make_app(ollama)
    run = run_goal(client, "Change my job preferences to United States only")
    notes = [n for n in checks(run) if n.startswith("CareerPilot check:")]
    assert any("job number 709, which no step returned" in n for n in notes)
    assert any("says the agent changed your settings, but it can't do that" in n for n in notes)
    assert run["answer"].startswith("CareerPilot check:") and run["answer"].endswith(lie)


def test_a_corrected_answer_replaces_the_wrong_one(make_app):
    """Run 31: the answer named a job the agent never used. Asked to correct it, it can."""
    ollama = ScriptedOllama(
        [calls(("find_jobs", {"limit": 1})), answer("I matched you to **Senior Staff Engineer** at Google.")]
    )
    ollama.final = "Your best saved match is Graduate Python Developer at Harbour Analytics."
    client = make_app(ollama)
    run = run_goal(client, "What's my best match?")
    rewrite = ollama.plain_requests[-1]["messages"][-1]["content"]
    assert "These jobs didn't appear in any tool result: Senior Staff Engineer." in rewrite
    assert run["answer"] == ollama.final
    assert len(checks(run)) == 1  # the rewrite request; no note needed afterwards


# ----------------------------------------------------------------------------- finding named jobs


def test_a_named_job_already_in_the_tracker_is_found_by_company(make_app):
    """Run 28: "tailor my resume for the ... job at Sanderson" — it was tracked, so find_jobs hid
    it, and Spotify was tailored instead. Looking up by company now includes tracked jobs."""
    ollama = ScriptedOllama()
    client = make_app(ollama)
    track(client, 1)
    found: dict = {}

    def tailor_what_was_found(body: dict) -> dict:
        result = json.loads([m for m in body["messages"] if m["role"] == "tool"][-1]["content"])
        found.update(result)
        return calls(("tailor_resume", {"job_id": result["jobs"][0]["job_id"]}))

    ollama.script = [
        calls(("find_jobs", {"company": "Harbour"})),
        tailor_what_was_found,
        answer("Made a tailored resume for Graduate Python Developer at Harbour Analytics."),
    ]
    run = run_goal(client, "Tailor my resume for the Harbour Analytics job")
    assert [j["job_id"] for j in found["jobs"]] == [1] and found["jobs"][0]["tracked"]
    assert tool_steps(run) == [("find_jobs", "ok"), ("tailor_resume", "ok")]


def test_a_named_company_with_no_saved_job_says_so(make_app):
    client = make_app(ScriptedOllama())
    ctx, db = context(client, goal="tailor my resume for the job at Google")
    try:
        result = agent_tools.find_jobs(ctx, agent_tools.FindArgs(company="Google"))
        assert result.summary == "No saved job matches “Google”."
        assert "never guess a job_id" in result.data["note"]
    finally:
        db.close()


def test_a_guessed_job_number_is_refused_even_when_it_exists(make_app):
    """Run 31 used job 73: a real job, but not one any tool had shown, so the wrong one."""
    ollama = ScriptedOllama([calls(("tailor_resume", {"job_id": 2})), answer("I couldn't find it.")])
    client = make_app(ollama)
    run = run_goal(client, "Tailor my resume for my best match")
    assert tool_steps(run) == [("tailor_resume", "refused")]
    assert count(client, ResumeVersion) == 0


def test_a_named_job_that_isnt_saved_is_answered_without_guessing(make_app):
    """Run 23 ("the Senior Staff Engineer job at Google") looped and guessed ids. Now CareerPilot
    looks it up first and says plainly that it isn't saved; the model never runs a tool."""
    ollama = ScriptedOllama([calls(("tailor_resume", {"job_id": 2}))])
    client = make_app(ollama)
    run = run_goal(client, "Tailor my resume for the Robert Walters job")
    assert tool_steps(run) == [] and ollama.agent_requests == []
    assert run["answer"].startswith("I couldn't find a saved job matching “Robert Walters”")
    assert count(client, ResumeVersion) == 0


def test_a_reply_may_use_jobs_the_earlier_request_tracked(make_app):
    ollama = ScriptedOllama([calls(("list_tracked", {})), answer("You have 1 application.")])
    client = make_app(ollama)
    track(client, 2)
    first = run_goal(client, "What's in my tracker?")
    ollama.script = [calls(("get_match", {"job_id": 2})), answer("You match it at 60.")]
    started = client.post(
        "/api/agent/runs", json={"goal": "how well do I match that one?", "previous_run_id": first["id"]}
    )
    assert client.app.state.agent_runner.wait(30)
    second = client.get(f"/api/agent/runs/{started.json()['id']}").json()
    assert tool_steps(second) == [("get_match", "ok")]


# ----------------------------------------------------------------------------- countries


def test_saved_countries_are_kept_and_us_is_recognised(make_app):
    """Run 16: get_profile gave your countries, the model passed them back, and they were dropped."""
    client = make_app(ScriptedOllama())
    ctx, db = context(client, goal="help me get a job")
    try:
        kept, dropped = agent_tools._asked_places(
            ctx, ["United Kingdom", "India", "Remote (Europe)", "Brazil"]
        )
        assert kept == ["United Kingdom", "India", "Remote (Europe)"] and dropped == ["Brazil"]
        ctx.goal = "find jobs in the United States"
        assert agent_tools._asked_places(ctx, ["US", "USA"]) == (["US", "USA"], [])
        assert agent_tools._countries(["us"]) == ["United States"]
    finally:
        db.close()


# ----------------------------------------------------------------------------- cover letters


def test_an_empty_letter_from_the_model_becomes_the_template_draft(make_app, monkeypatch):
    """3 of 7 letters came back empty: the format let the model leave the paragraphs out."""
    monkeypatch.setitem(test_agent.ANSWERS, "paragraphs", [])
    client = make_app(ScriptedOllama())
    created = client.post("/api/jobs/1/cover-letter", json={"use_ai": True})
    assert created.status_code == 201, created.text
    letter = created.json()
    assert letter["method"] == "template"
    assert letter["word_count"] > 50
    assert "didn't write a usable letter" in letter["generation_note"]


def test_a_letter_needs_two_paragraphs():
    from pydantic import ValidationError

    from app.schemas.cover_letter import LLMCoverLetter

    for bad in ({}, {"paragraphs": []}, {"paragraphs": ["One."]}, {"paragraphs": ["One.", ""]}):
        try:
            LLMCoverLetter.model_validate(bad)
        except ValidationError:
            continue
        raise AssertionError(f"accepted {bad}")
    assert LLMCoverLetter.model_json_schema()["properties"]["paragraphs"]["minItems"] == 2


def test_runs_are_unchanged_by_the_new_checks_when_all_is_well(make_app):
    ollama = ScriptedOllama(
        [
            calls(("find_jobs", {"limit": 8})),
            answer("Your best match is **Graduate Python Developer** at Harbour Analytics (job 1)."),
        ]
    )
    client = make_app(ollama)
    run = run_goal(client, "What's my best match?")
    assert checks(run) == [] and ollama.plain_requests == []
    db = client.app.state.session_factory()
    try:
        assert db.get(AgentRun, run["id"]).answer.startswith("Your best match")
    finally:
        db.close()
