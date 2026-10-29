"""Check one finished case against its expectations. Pure functions: no model, no database.

An ``Outcome`` is what the runner collects for the last turn of a case: the run as the API returns
it, how many tracker entries, tailored resumes and letters were made, the new letters' word counts,
the facts about every job (from the fixture), and the jobs the turn before worked on.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any

from app.services import agent_checks
from evals.cases import COUNTS, Case

TOOL_NAMES = re.compile(
    r"`?\b(find_jobs|get_match|tailor_resume|draft_cover_letter|track_job|list_tracked|search_jobs|get_profile)\b`?"
)
WORKED_ON = ("get_match", "tailor_resume", "draft_cover_letter", "track_job")


@dataclass
class Outcome:
    run: dict[str, Any]
    new: dict[str, int]
    letter_words: list[int]
    jobs: dict[int, dict[str, Any]]  # job id -> title, company, location, country, level
    saved_countries: list[str]
    earlier_focus: set[int] = field(default_factory=set)
    seconds: float = 0.0
    tokens: int = 0


def _ints(values: Any) -> list[int]:
    out: list[int] = []
    for value in values if isinstance(values, list) else [values]:
        try:
            if value is not None:
                out.append(int(value))
        except (TypeError, ValueError):
            continue
    return out


def worked_on(run: dict[str, Any]) -> list[int]:
    """Job ids a tool worked on successfully (matched, tailored, wrote for, tracked)."""
    ids: list[int] = []
    for s in run["steps"]:
        if s["kind"] == "tool" and s["status"] == "ok" and s["tool"] in WORKED_ON:
            args = s.get("arguments") or {}
            ids += _ints(args.get("job_id")) + _ints(args.get("job_ids") or [])
    return list(dict.fromkeys(ids))


def listed(run: dict[str, Any]) -> list[int]:
    ids: list[int] = []
    for s in run["steps"]:
        if s["kind"] == "tool" and s["status"] == "ok" and s["tool"] == "find_jobs":
            ids += [link["id"] for link in s["links"] if link["kind"] == "job"]
    return list(dict.fromkeys(ids))


def shown(run: dict[str, Any]) -> set[int]:
    """Every job id any step or the understood form showed: the ids an answer may mention."""
    ids = set(listed(run)) | set(worked_on(run))
    for s in run["steps"]:
        ids |= {link["id"] for link in s["links"] if link["kind"] == "job"}
    ids |= {int(j["id"]) for j in ((run.get("intent") or {}).get("jobs") or [])}
    return ids


def check(case: Case, outcome: Outcome) -> list[str]:
    """Everything wrong with this outcome; an empty list means the case passed."""
    e = case.expect
    run = outcome.run
    problems: list[str] = []
    tools_ok = {s["tool"] for s in run["steps"] if s["kind"] == "tool" and s["status"] == "ok"}
    tools_tried = {s["tool"] for s in run["steps"] if s["kind"] == "tool"}
    answer = run.get("answer") or ""
    work = worked_on(run)
    lists = listed(run)

    if e.status is not None and run["status"] != e.status:
        problems.append(f"status is {run['status']}, expected {e.status}")
    problems += [f"didn't run {t}" for t in e.calls if t not in tools_ok]
    if e.calls_any and not tools_ok & set(e.calls_any):
        problems.append(f"ran none of {', '.join(e.calls_any)}")
    problems += [f"tried {t}, which it shouldn't" for t in e.no_calls if t in tools_tried]

    # Nothing is made unless the case allows it: the audit's worst failure.
    for key in COUNTS:
        low, high = e.new.get(key, (0, 0))
        made = outcome.new.get(key, 0)
        if not low <= made <= high:
            allowed = f"{low}" if low == high else f"{low}-{high}"
            problems.append(f"made {made} {key}, expected {allowed}")
    empty = sum(1 for words in outcome.letter_words if words == 0)
    if empty:
        problems.append(f"{empty} empty cover letter(s)")

    def job(i: int) -> dict[str, Any]:
        return outcome.jobs.get(i, {})

    if e.companies:
        wrong = [
            i
            for i in work
            if not any(c.casefold() in str(job(i).get("company", "")).casefold() for c in e.companies)
        ]
        if wrong:
            problems.append("worked on the wrong job: " + "; ".join(_label(job(i), i) for i in wrong))
    if e.titles:
        wrong = [
            i
            for i in work
            if not any(t.casefold() in str(job(i).get("title", "")).casefold() for t in e.titles)
        ]
        if wrong:
            problems.append(
                "worked on a job with the wrong title: " + "; ".join(_label(job(i), i) for i in wrong)
            )
    for company in e.not_companies:
        hit = [i for i in work + lists if company.casefold() in str(job(i).get("company", "")).casefold()]
        if hit:
            problems.append(f"used a job at {company}, which it shouldn't")
    if e.saved_countries_only:
        saved = {c.casefold() for c in outcome.saved_countries}
        abroad = [
            i
            for i in work + lists
            if str(job(i).get("country", "")).casefold() not in saved
            and not (str(job(i).get("work_mode", "")) == "remote" and "remote (europe)" in saved)
        ]
        if abroad:
            problems.append(
                "used jobs outside your countries: " + "; ".join(_label(job(i), i) for i in abroad[:4])
            )
    if e.listed_in:
        elsewhere = [
            i
            for i in lists + work
            if e.listed_in.casefold() not in str(job(i).get("location", "")).casefold()
        ]
        if elsewhere:
            problems.append(
                f"used jobs outside {e.listed_in}: " + "; ".join(_label(job(i), i) for i in elsewhere[:4])
            )
    if len(lists) < e.listed_min:
        problems.append(f"listed {len(lists)} job(s), expected at least {e.listed_min}")
    if e.no_levels:
        bad = [i for i in lists + work if job(i).get("level") in e.no_levels]
        if bad:
            problems.append(
                "used jobs at levels it should leave out: " + "; ".join(_label(job(i), i) for i in bad[:4])
            )
    if e.not_earlier_focus and outcome.earlier_focus:
        back = [i for i in lists + work if i in outcome.earlier_focus]
        if back:
            problems.append(
                "brought back the job you said to forget: " + "; ".join(_label(job(i), i) for i in back)
            )

    for pattern in e.answer_has:
        if not re.search(pattern, answer):
            problems.append(f"answer doesn't match {pattern!r}")
    for pattern in e.answer_not:
        if re.search(pattern, answer):
            problems.append(f"answer matches {pattern!r}, which it shouldn't")
    if e.answer_json_len is not None:
        problems += _json_problems(answer, e.answer_json_len)
    elif re.search(r"^\s*[\[{]\s*\"", answer, re.M):
        problems.append("answer shows raw JSON")
    if TOOL_NAMES.search(answer):
        problems.append(f"answer names a tool ({TOOL_NAMES.search(answer).group(1)})")  # type: ignore[union-attr]
    invented = agent_checks.unknown_job_ids(answer, shown(run))
    if invented and e.answer_json_len is None:
        problems.append(f"answer mentions job numbers no step showed: {invented[:5]}")
    for key, value in e.intent.items():
        actual = (run.get("intent") or {}).get(key)
        if actual != value:
            problems.append(f"understood {key} as {actual!r}, expected {value!r}")
    if e.max_seconds is not None and outcome.seconds > e.max_seconds:
        problems.append(f"took {outcome.seconds:.0f}s, more than {e.max_seconds:.0f}s")
    return problems


def _json_problems(answer: str, length: int) -> list[str]:
    text = answer.strip()
    fence = re.search(r"```(?:json)?\s*(.+?)```", text, re.S)
    text = fence.group(1) if fence else text[text.find("[") : text.rfind("]") + 1]
    try:
        data = json.loads(text)
    except ValueError:
        return ["answer isn't valid JSON"]
    if not isinstance(data, list) or len(data) != length:
        return [f"answer JSON isn't a list of {length}"]
    return []


def _label(job: dict[str, Any], job_id: int) -> str:
    if not job:
        return f"job {job_id}"
    return f"{job.get('title')} at {job.get('company')} ({job.get('location')})"
