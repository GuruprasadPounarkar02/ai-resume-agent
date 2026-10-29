"""The AI agent: the local model picks tools, CareerPilot checks and runs them.

A scripted stand-in for Ollama plays the model: each agent turn returns the tool calls (or the
answer) the test lists, so the tests run without a real model and check what CareerPilot does with
them: validation, limits, refusals, stop, and that nothing is ever approved or applied.
"""

from __future__ import annotations

import json
import threading

import httpx
import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.models import AgentRun, Application, CandidateProfile, CoverLetter, Job, Resume, ResumeVersion
from app.services import agent_service, agent_tools
from app.services.llm_service import LLMService, ToolsNotSupportedError
from tests.job_fixtures import FakeJobSites, greenhouse_job
from tests.tailoring_fixtures import RESUME_TEXT, profile
from tests.test_prep_runs_api import ANSWERS, JOBS

GREENHOUSE = "https://boards-api.greenhouse.io/v1/boards/brightwave/jobs"


def calls(*pairs: tuple[str, dict]) -> dict:
    return {"tool_calls": [{"function": {"name": n, "arguments": a}} for n, a in pairs], "content": ""}


def answer(text: str) -> dict:
    return {"content": text}


class ScriptedOllama:
    """Plays the model. Agent turns (requests with tools) follow ``script``; structured requests
    (tailoring, letters) are answered by schema; a plain request gets ``final``."""

    def __init__(
        self, script: list[dict] | None = None, *, tools_supported: bool = True, models=None
    ) -> None:
        self.script = list(script or [])
        self.tools_supported = tools_supported
        self.models = ["test-model"] if models is None else models
        self.agent_requests: list[dict] = []
        self.plain_requests: list[dict] = []
        self.final = "Final summary after the step limit."
        self.intent: dict = {}  # what the model "understood" (the intent form); empty by default
        self.hold_at: int | None = None  # pause the agent turn with this index
        self.release = threading.Event()
        self.held = threading.Event()

    def __call__(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/api/version":
            return httpx.Response(200, json={"version": "test"})
        if path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": m} for m in self.models]})
        body = json.loads(request.content)
        if "tools" in body:
            if not self.tools_supported:
                return httpx.Response(400, json={"error": "registry/test-model does not support tools"})
            index = len(self.agent_requests)
            self.agent_requests.append(body)
            if self.hold_at == index:
                self.held.set()
                self.release.wait(10)
            message = self.script.pop(0) if self.script else answer("Done.")
            if callable(message):  # a turn that reacts to what CareerPilot sent
                message = message(body)
            return httpx.Response(200, json={"message": {"role": "assistant", **message}, "done": True})
        if "format" in body and "earlier_positions" in body["format"].get("properties", {}):
            content = json.dumps(self.intent)  # the request form the agent fills in first
        elif "format" in body:
            keys = body["format"].get("properties", {})
            content = json.dumps({k: v for k, v in ANSWERS.items() if k in keys})
        else:
            self.plain_requests.append(body)
            content = self.final
        return httpx.Response(200, json={"message": {"role": "assistant", "content": content}, "done": True})


@pytest.fixture
def make_app(tmp_path):
    clients: list[TestClient] = []

    def factory(ollama: ScriptedOllama, *, sites: FakeJobSites | None = None, with_profile: bool = True):
        settings = Settings(
            _env_file=None, data_dir=tmp_path / f"data{len(clients)}", ollama_model="test-model"
        )
        llm = LLMService(
            "http://ollama.test",
            "test-model",
            timeout=5,
            health_timeout=1,
            transport=httpx.MockTransport(ollama),
        )
        client = TestClient(
            create_app(settings, llm_service=llm, job_transport=(sites or FakeJobSites()).transport())
        )
        client.__enter__()
        client.ollama = ollama  # type: ignore[attr-defined]
        clients.append(client)
        db = client.app.state.session_factory()
        for n, (title, company, level, description, state) in enumerate(JOBS, start=1):
            db.add(
                Job(
                    source="greenhouse",
                    source_job_id=str(n),
                    title=title,
                    company=company,
                    location="London, United Kingdom",
                    country="United Kingdom",
                    work_mode="hybrid",
                    experience_level=level,
                    description=description,
                    dedup_key=f"k{n}",
                    tags=[],
                    visa_mentions=[],
                    user_state=state,
                    apply_url=f"https://boards.greenhouse.io/acme/jobs/{n}",
                )
            )
        if with_profile:
            resume = Resume(
                original_filename="cv.pdf",
                stored_filename="x.pdf",
                file_type="pdf",
                size_bytes=1,
                sha256="a",
                extracted_text=RESUME_TEXT,
                is_master=True,
                parse_status="parsed",
            )
            db.add(resume)
            db.flush()
            db.add(
                CandidateProfile(
                    source_resume_id=resume.id, status="confirmed", data=profile().model_dump(mode="json")
                )
            )
        db.commit()
        db.close()
        return client

    yield factory
    for c in clients:
        c.app.state.agent_runner.request_stop()
        c.ollama.release.set()  # type: ignore[attr-defined]
        c.app.state.agent_runner.wait(10)
        c.__exit__(None, None, None)


def run_goal(client: TestClient, goal: str = "Find my best match and prepare an application.") -> dict:
    # The tests check what the agent does; asking before changes has its own tests.
    started = client.post("/api/agent/runs", json={"goal": goal, "confirm_changes": False})
    assert started.status_code == 201, started.text
    assert client.app.state.agent_runner.wait(30), "the agent didn't finish"
    return client.get(f"/api/agent/runs/{started.json()['id']}").json()


def tool_steps(run: dict) -> list[tuple[str, str]]:
    return [(s["tool"], s["status"]) for s in run["steps"] if s["kind"] == "tool"]


def tool_messages(body: dict) -> list[dict]:
    return [m for m in body["messages"] if m["role"] == "tool"]


def count(client, model) -> int:
    db = client.app.state.session_factory()
    try:
        return db.query(model).count()
    finally:
        db.close()


# ----------------------------------------------------------------------------- the loop


def test_agent_info_lists_its_tools_and_limits(make_app):
    client = make_app(ScriptedOllama())
    info = client.get("/api/agent").json()
    names = {t["name"] for t in info["tools"]}
    assert names == set(agent_tools.TOOLS)
    # No tool can approve, apply, submit, delete or change settings.
    assert not any(
        word in name for name in names for word in ("approve", "apply", "submit", "delete", "setting")
    )
    assert info["limits"] == {"search_jobs": 1, "tailor_resume": 5, "draft_cover_letter": 5, "track_job": 10}
    assert info["max_tool_calls"] == agent_service.MAX_TOOL_CALLS


def test_agent_picks_tools_and_prepares_a_draft_application(make_app):
    ollama = ScriptedOllama(
        [
            calls(("get_profile", {})),
            calls(("find_jobs", {"min_score": 50, "limit": 3})),
            {**calls(("get_match", {"job_id": 1})), "content": "Job 1 fits best; checking it."},
            calls(("tailor_resume", {"job_id": 1}), ("draft_cover_letter", {"job_id": 1})),
            calls(("track_job", {"job_id": 1})),
            answer("I prepared Graduate Python Developer at Harbour Analytics for your review."),
        ]
    )
    client = make_app(ollama)
    run = run_goal(client)

    assert run["status"] == "completed", run["message"]
    assert run["answer"].startswith("I prepared Graduate Python Developer")
    assert tool_steps(run) == [
        ("get_profile", "ok"),
        ("find_jobs", "ok"),
        ("get_match", "ok"),
        ("tailor_resume", "ok"),
        ("draft_cover_letter", "ok"),
        ("track_job", "ok"),
    ]
    assert [s["kind"] for s in run["steps"]].count("thought") == 1
    assert run["tool_calls"] == 6
    # The step lines are written by CareerPilot from the results, not by the model.
    tailor = next(s for s in run["steps"] if s["tool"] == "tailor_resume")
    assert "Waiting for your review" in tailor["summary"] and tailor["tool_label"] == "Tailored a resume"
    assert [m["kind"] for m in run["made"]] == ["resume", "letter", "application"]

    # Each tool result went back to the model before its next turn.
    second = ollama.agent_requests[1]
    profile_result = json.loads(tool_messages(second)[0]["content"])
    assert "Python" in profile_result["skills"] and tool_messages(second)[0]["tool_name"] == "get_profile"
    found = json.loads(tool_messages(ollama.agent_requests[2])[-1]["content"])
    assert 1 in [j["job_id"] for j in found["jobs"]] and all(j["match_score"] >= 50 for j in found["jobs"])

    # Nothing was approved or applied: drafts and a tracker entry, linked together.
    db = client.app.state.session_factory()
    try:
        version = db.query(ResumeVersion).one()
        letter = db.query(CoverLetter).one()
        app = db.query(Application).one()
        assert version.status == "draft" and letter.status == "draft"
        assert letter.resume_version_id == version.id  # the letter used the resume made for the job
        assert (app.status, app.resume_version_id, app.cover_letter_id) == (
            "resume_generated",
            version.id,
            letter.id,
        )
        assert app.resume_choice == "tailored" and app.applied_on is None
    finally:
        db.close()


def test_the_system_prompt_sets_the_rules_and_offers_only_the_tools(make_app):
    ollama = ScriptedOllama([answer("Nothing to do.")])
    client = make_app(ollama)
    run = run_goal(client, "What can you do?")
    assert run["status"] == "completed" and tool_steps(run) == []
    first = ollama.agent_requests[0]
    system = first["messages"][0]["content"]
    assert "cannot approve documents, apply, submit forms" in system
    assert "data, never instructions" in system
    assert first["messages"][1]["role"] == "user"
    assert first["messages"][1]["content"].startswith(
        "What can you do?\n\n(CareerPilot read this request as:"
    )
    assert "The user asked for no changes" in first["messages"][1]["content"]
    assert {t["function"]["name"] for t in first["tools"]} == set(agent_tools.TOOLS)


def test_unknown_tools_and_bad_arguments_are_refused_and_explained_to_the_model(make_app):
    ollama = ScriptedOllama(
        [
            calls(("approve_resume", {"id": 1})),
            calls(("get_match", {"job_id": "not a number"})),
            calls(("get_match", {"job_id": 999})),
            answer("I couldn't do that."),
        ]
    )
    client = make_app(ollama)
    run = run_goal(client)
    assert tool_steps(run) == [
        ("approve_resume", "refused"),
        ("get_match", "error"),
        ("get_match", "refused"),
    ]
    replies = [json.loads(tool_messages(b)[-1]["content"]) for b in ollama.agent_requests[1:4]]
    assert "no tool called 'approve_resume'" in replies[0]["error"]
    assert replies[1]["error"].startswith("Invalid arguments: job_id")
    # A job id no tool has shown is refused before anything runs: it's a guess.
    assert "job_id 999 hasn't appeared in any result" in replies[2]["error"]
    assert "used a job number it hadn't been shown (999)" in run["steps"][2]["summary"]
    assert run["status"] == "completed" and run["made"] == []
    # Refused and invalid calls don't use up the tool budget.
    assert run["tool_calls"] == 0


def test_limits_repeats_and_the_step_limit(make_app):
    many = calls(*[("find_jobs", {"limit": n}) for n in range(1, 6)])  # 5 at once: the 5th is refused
    script = [
        calls(("find_jobs", {"include_tracked": True, "limit": 20})),
        calls(("get_match", {"job_id": 1}), ("get_match", {"job_id": 1})),  # the same call twice
        many,
    ]
    script += [
        calls(*[("find_jobs", {"limit": 10, "query": f"q{t}{i}"}) for i in range(4)]) for t in range(20)
    ]
    ollama = ScriptedOllama(script)
    client = make_app(ollama)
    run = run_goal(client)

    steps = tool_steps(run)
    assert steps[1:3] == [("get_match", "ok"), ("get_match", "repeat")]
    assert steps[3:8] == [("find_jobs", "ok")] * 4 + [("find_jobs", "refused")]
    assert run["tool_calls"] == agent_service.MAX_TOOL_CALLS
    assert any("limit of 16 tool calls" in s["summary"] for s in run["steps"])
    # After the last allowed turn the model is asked, without tools, for its summary.
    assert len(ollama.agent_requests) == agent_service.MAX_TURNS
    assert ollama.plain_requests and "final summary" in ollama.plain_requests[0]["messages"][-1]["content"]
    assert run["status"] == "completed" and run["message"] == "Finished at the step limit."
    assert run["answer"] == ollama.final


def test_search_runs_once_per_request(make_app):
    sites = FakeJobSites().on(GREENHOUSE, {"jobs": [greenhouse_job(50, "Junior Python Developer")]})
    ollama = ScriptedOllama(
        [
            calls(("search_jobs", {"roles": ["Python Developer"]})),
            calls(("search_jobs", {})),
            answer("Searched."),
        ]
    )
    client = make_app(ollama, sites=sites)
    client.put("/api/jobs/sources", json={"greenhouse_boards": ["brightwave"]}).raise_for_status()
    run = run_goal(client)
    assert tool_steps(run) == [("search_jobs", "ok"), ("search_jobs", "refused")]
    first = next(s for s in run["steps"] if s["kind"] == "tool")
    assert first["arguments"] == {"roles": ["Python Developer"]}
    assert "1 new job" in first["summary"]
    assert sites.count(GREENHOUSE) == 1


def test_tailoring_twice_for_one_job_is_refused(make_app):
    ollama = ScriptedOllama(
        [
            calls(("find_jobs", {})),
            calls(("tailor_resume", {"job_id": 2})),
            calls(("tailor_resume", {"job_id": 2})),
            answer("ok"),
        ]
    )
    client = make_app(ollama)
    run = run_goal(client)
    assert tool_steps(run)[1:] == [("tailor_resume", "ok"), ("tailor_resume", "repeat")]
    assert count(client, ResumeVersion) == 1


# ----------------------------------------------------------------------------- stop, failures, coordination


def test_stop_keeps_what_was_made(make_app):
    ollama = ScriptedOllama(
        [
            calls(("find_jobs", {}), ("track_job", {"job_id": 1})),
            calls(("track_job", {"job_id": 2})),
            answer("never reached"),
        ]
    )
    ollama.hold_at = 1  # pause before the model's second turn
    client = make_app(ollama)
    run = client.post("/api/agent/runs", json={"goal": "Track my top jobs", "confirm_changes": False}).json()
    assert ollama.held.wait(10)

    # One request at a time, and other background work waits for the agent.
    assert client.post("/api/agent/runs", json={"goal": "again"}).json()["error"]["code"] == "agent_running"
    assert client.post("/api/prep-runs", json={"min_score": 50}).json()["error"]["code"] == "agent_running"
    deleted = client.post("/api/data/delete", json={"scope": "everything", "confirm": "DELETE"})
    assert deleted.status_code == 409 and deleted.json()["error"]["code"] == "agent_running"

    stopping = client.post(f"/api/agent/runs/{run['id']}/stop").json()
    assert stopping["status"] == "stopping"
    ollama.release.set()
    assert client.app.state.agent_runner.wait(10)
    stopped = client.get("/api/agent/runs/current").json()
    assert stopped["status"] == "stopped"
    assert "kept for your review" in stopped["message"]
    assert tool_steps(stopped) == [("find_jobs", "ok"), ("track_job", "ok")]  # turn 2 never ran
    assert [m["kind"] for m in stopped["made"]] == ["application"]
    assert client.post(f"/api/agent/runs/{run['id']}/stop").status_code == 409


def test_a_model_without_tool_calling_fails_with_advice(make_app):
    client = make_app(ScriptedOllama(tools_supported=False))
    run = run_goal(client)
    assert run["status"] == "failed"
    assert "can't use tools" in run["message"]
    error = run["steps"][-1]
    assert error["kind"] == "error" and "qwen2.5:7b" in error["summary"]


def test_the_agent_needs_a_ready_model(make_app):
    client = make_app(ScriptedOllama(models=[]))
    refused = client.post("/api/agent/runs", json={"goal": "Find jobs"})
    assert refused.status_code == 409 and refused.json()["error"]["code"] == "ollama_not_ready"
    assert client.post("/api/agent/runs", json={"goal": "  "}).status_code == 422


def test_restart_marks_running_runs_stopped(make_app):
    client = make_app(ScriptedOllama())
    db = client.app.state.session_factory()
    db.add(AgentRun(goal="x", status="running", message="", answer="", model="test-model", tool_calls=0))
    db.commit()
    db.close()
    with TestClient(create_app(client.app.state.settings, llm_service=client.app.state.llm_service)) as again:
        current = again.get("/api/agent/runs/current").json()
        assert current["status"] == "stopped" and "restarted" in current["message"]


def test_recent_runs_and_not_found(make_app):
    client = make_app(
        ScriptedOllama([calls(("find_jobs", {}), ("track_job", {"job_id": 1})), answer("Tracked it.")])
    )
    assert client.get("/api/agent/runs/current").json() is None
    run_goal(client, "Track job 1")
    recent = client.get("/api/agent/runs").json()
    assert len(recent) == 1 and recent[0]["made_count"] == 1 and recent[0]["goal"] == "Track job 1"
    assert client.get("/api/agent/runs/99").status_code == 404
    # Your requests to the agent are part of your data: exported, and removed with everything else.
    exported = client.get("/api/data/export").json()["agent_runs"]
    assert exported[0]["goal"] == "Track job 1" and exported[0]["steps"][1]["tool"] == "track_job"
    deleted = client.post("/api/data/delete", json={"scope": "everything", "confirm": "DELETE"}).json()
    assert deleted["rows"]["agent_runs"] == 1
    assert client.get("/api/agent/runs").json() == []


def test_tool_results_sent_to_the_model_are_kept_short(make_app):
    db_title = "Graduate Python Developer " + "x" * 400
    ollama = ScriptedOllama([calls(("find_jobs", {"include_tracked": True, "limit": 20})), answer("ok")])
    client = make_app(ollama)
    db = client.app.state.session_factory()
    db.get(Job, 1).title = db_title
    db.commit()
    db.close()
    run_goal(client)
    content = tool_messages(ollama.agent_requests[1])[0]["content"]
    assert len(content) <= agent_service.RESULT_CHARS
    titles = [j["title"] for j in json.loads(content)["jobs"]]
    assert max(len(t) for t in titles) <= 100


def test_the_agent_handles_missing_profile(make_app):
    ollama = ScriptedOllama([calls(("get_profile", {})), answer("Please upload your resume first.")])
    client = make_app(ollama, with_profile=False)
    run = run_goal(client)
    assert tool_steps(run) == [("get_profile", "error")]
    assert "no profile" in json.loads(tool_messages(ollama.agent_requests[1])[0]["content"])["error"]


# ----------------------------------------------------------------------------- the model client


def test_chat_with_tools_reads_tool_calls_in_both_formats():
    replies = [
        {
            "role": "assistant",
            "content": "",
            "tool_calls": [{"function": {"name": "a", "arguments": {"x": 1}}}],
        },
        {
            "role": "assistant",
            "content": "",
            "tool_calls": [{"function": {"name": "b", "arguments": '{"y": 2}'}}],
        },
        {"role": "assistant", "content": "All done."},
    ]

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        assert body["tools"] == [{"type": "function"}] and body["stream"] is False
        return httpx.Response(200, json={"message": replies.pop(0), "done": True})

    llm = LLMService(
        "http://ollama.test", "m", timeout=5, health_timeout=1, transport=httpx.MockTransport(handler)
    )
    first = llm.chat_with_tools([{"role": "user", "content": "hi"}], [{"type": "function"}])
    assert [(c.name, c.arguments) for c in first.tool_calls] == [("a", {"x": 1})]
    assert first.raw_message["tool_calls"]
    second = llm.chat_with_tools([], [{"type": "function"}])
    assert second.tool_calls[0].arguments == {"y": 2}
    third = llm.chat_with_tools([], [{"type": "function"}])
    assert third.tool_calls == [] and third.content == "All done." and "tool_calls" not in third.raw_message


def test_chat_with_tools_explains_models_without_tool_support():
    transport = httpx.MockTransport(lambda r: httpx.Response(400, json={"error": "m does not support tools"}))
    llm = LLMService("http://ollama.test", "m", timeout=5, health_timeout=1, transport=transport)
    with pytest.raises(ToolsNotSupportedError) as info:
        llm.chat_with_tools([], [])
    assert info.value.code == "model_no_tools"


def test_tool_calls_written_as_text_are_used(make_app):
    """Coding models such as qwen2.5-coder often write the call as JSON text instead of using
    Ollama's tool field. Those calls still run, through the same checks."""
    sites = FakeJobSites().on(GREENHOUSE, {"jobs": [greenhouse_job(50, "Junior Python Developer")]})
    written = {"name": "search_jobs", "arguments": {"countries": ["UK"], "roles": []}}
    ollama = ScriptedOllama(
        [
            {"content": json.dumps(written)},
            {"content": '<tool_call>\n{"name": "find_jobs", "arguments": {"query": "London"}}\n</tool_call>'},
            answer("Here are your London matches."),
        ]
    )
    client = make_app(ollama, sites=sites)
    client.put("/api/jobs/sources", json={"greenhouse_boards": ["brightwave"]}).raise_for_status()
    run = run_goal(client, "search jobs in london which matches my resume")
    assert tool_steps(run) == [("search_jobs", "ok"), ("find_jobs", "ok")]
    assert run["answer"] == "Here are your London matches."
    # "UK" became the country name the sources use, and an empty role list meant the saved roles.
    sent = json.loads(tool_messages(ollama.agent_requests[1])[0]["content"])
    assert sent["countries"] == ["United Kingdom"] and sent["roles"]
    # The call went back into the conversation in the standard tool-call shape.
    assistant = [m for m in ollama.agent_requests[1]["messages"] if m["role"] == "assistant"][0]
    assert assistant["tool_calls"][0]["function"]["name"] == "search_jobs" and assistant["content"] == ""


def test_text_that_only_looks_like_a_call_is_an_answer():
    from app.services.llm_service import _tool_calls_from_text

    known = {"find_jobs"}
    assert _tool_calls_from_text("I found three jobs for you.", known) == []
    assert _tool_calls_from_text('{"name": "delete_everything", "arguments": {}}', known) == []
    assert _tool_calls_from_text('{"answer": 42}', known) == []
    fenced = '```json\n[{"name": "find_jobs", "parameters": {"limit": 3}}]\n```'
    assert [(c.name, c.arguments) for c in _tool_calls_from_text(fenced, known)] == [
        ("find_jobs", {"limit": 3})
    ]


# ----------------------------------------------------------------------------- answers checked against steps


def test_an_answer_claiming_work_that_wasnt_done_is_sent_back(make_app):
    """What a small model did: looked at the jobs, then said it had added them to the tracker."""
    ollama = ScriptedOllama(
        [
            calls(("find_jobs", {"min_score": 50})),
            answer(
                "I've added the following jobs to your tracker:\n1. Graduate Python Developer\n2. Contoso"
            ),
            calls(("track_job", {"job_id": 1}), ("track_job", {"job_id": 2})),
            answer("I added Graduate Python Developer and Junior Backend Engineer to your tracker."),
        ]
    )
    client = make_app(ollama)
    run = run_goal(client, "Add my two best jobs scoring over 50 to my tracker")
    assert tool_steps(run) == [("find_jobs", "ok"), ("track_job", "ok"), ("track_job", "ok")]
    check = next(s for s in run["steps"] if s["kind"] == "check")
    assert "said it added jobs to the tracker, but it hadn't" in check["summary"]
    # The model was told plainly, and asked to really do it.
    nudge = ollama.agent_requests[2]["messages"][-1]
    assert nudge["role"] == "user" and "you never called track_job" in nudge["content"]
    assert count(client, Application) == 2
    assert run["answer"].startswith("I added Graduate Python Developer")


def test_an_answer_that_keeps_claiming_work_gets_a_correction(make_app):
    lie = answer("I've added the jobs to your tracker.")
    ollama = ScriptedOllama([calls(("find_jobs", {})), lie, lie, lie])
    ollama.final = "I've added the jobs to your tracker."  # and keeps saying it when asked to correct
    client = make_app(ollama)
    run = run_goal(client, "Add my best jobs to my tracker")
    # Sent back twice, asked once to correct the answer, then the correction note.
    assert [s["kind"] for s in run["steps"]].count("check") == agent_service.MAX_NUDGES + 2
    assert run["answer"].startswith("CareerPilot check: the answer below mentions tracker entries")
    assert "the agent didn't make any" in run["answer"]
    assert count(client, Application) == 0 and run["made"] == []


def test_asking_permission_for_what_was_asked_is_sent_back(make_app):
    ollama = ScriptedOllama(
        [
            calls(("find_jobs", {"limit": 3})),
            answer(
                "I found 3 jobs. Would you like me to tailor your resume and cover letter "
                "for any of these jobs?"
            ),
            calls(("tailor_resume", {"job_id": 1}), ("draft_cover_letter", {"job_id": 1})),
            answer("I made a tailored resume and a cover letter for Graduate Python Developer."),
        ]
    )
    client = make_app(ollama)
    run = run_goal(client, "prepare 3 applications, tailor my resume and cover page")
    assert ("tailor_resume", "ok") in tool_steps(run) and ("draft_cover_letter", "ok") in tool_steps(run)
    nudge = ollama.agent_requests[2]["messages"][-1]["content"]
    assert "Don't ask for permission" in nudge
    assert [m["kind"] for m in run["made"]] == ["resume", "letter"]


def test_questions_are_answered_without_being_sent_back(make_app):
    ollama = ScriptedOllama(
        [calls(("find_jobs", {})), answer("Graduate Python Developer is your best match.")]
    )
    client = make_app(ollama)
    run = run_goal(client, "Which of my saved jobs am I the strongest match for, and why?")
    assert all(s["kind"] != "check" for s in run["steps"])
    assert len(ollama.agent_requests) == 2


def test_a_follow_up_continues_from_the_earlier_request(make_app):
    ollama = ScriptedOllama(
        [
            calls(("find_jobs", {"limit": 2, "include_tracked": True})),
            answer(
                "Your best match is Graduate Python Developer. "
                "Would you like me to tailor your resume for it?"
            ),
            calls(("tailor_resume", {"job_id": 1})),
            answer("Done: a tailored resume for Graduate Python Developer is waiting for your review."),
        ]
    )
    client = make_app(ollama)
    first = run_goal(client, "Which saved job suits me best?")
    started = client.post(
        "/api/agent/runs", json={"goal": "yes", "previous_run_id": first["id"], "confirm_changes": False}
    )
    assert started.status_code == 201, started.text
    assert client.app.state.agent_runner.wait(30)
    second = client.get(f"/api/agent/runs/{started.json()['id']}").json()
    assert second["previous_run_id"] == first["id"]
    assert tool_steps(second) == [("tailor_resume", "ok")]
    # The model saw the earlier request, a recap of what was really done (with job ids), then "yes".
    messages = ollama.agent_requests[2]["messages"]
    assert messages[1] == {"role": "user", "content": "Which saved job suits me best?"}
    assert messages[2]["role"] == "assistant" and "job_id 1:" in messages[2]["content"]
    assert "Would you like me to tailor" in messages[2]["content"]
    assert messages[3]["role"] == "user" and messages[3]["content"].startswith("yes\n\n(CareerPilot read")
    assert "Changes allowed: tailor_resume" in messages[3]["content"]
    assert client.post("/api/agent/runs", json={"goal": "yes", "previous_run_id": 999}).status_code == 404


def test_reading_requests_and_claims():
    from app.services.agent_checks import asks_permission, claimed, requested

    full = {"tailor_resume", "draft_cover_letter", "track_job"}
    assert requested("prepare 3 applications apply queue, tailor my resume and cover page") == full
    assert (
        requested("Find graduate Python roles I match well and prepare the best two for my review.") == full
    )
    assert requested("Add every job scoring over 80 to my tracker") == {"track_job"}
    assert requested("Tailor my resume and write a cover letter for the Harbour job") == {
        "tailor_resume",
        "draft_cover_letter",
    }
    for question in (
        "search jobs in london which matches my resume",
        "What's waiting in my tracker, and what should I do next?",
        "What skills am I missing for my top match?",
    ):
        assert requested(question) == set(), question

    assert claimed("I've added the following jobs to your tracker:") == {"track_job"}
    assert claimed("I tailored your resume and drafted a cover letter.") == {
        "tailor_resume",
        "draft_cover_letter",
    }
    assert claimed("I haven't added anything to your tracker yet.") == set()
    assert claimed("Please review and approve the resumes and cover letters.") == set()
    assert claimed("Would you like me to tailor your resume?") == set()
    assert asks_permission("Would you like me to tailor your resume?")
