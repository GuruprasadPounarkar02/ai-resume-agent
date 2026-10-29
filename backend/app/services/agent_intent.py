"""Understand the request before doing anything.

The audit of 29 Oct 2026 showed a 7B model doing badly when asked to understand a request, plan the
steps, remember job ids and report back, all at once in free text. The same model is much better at
filling in a form. So a request is first turned into a small structured form (``LLMIntent``), then
checked and completed by code:

* what to do (tasks) and which changes that allows (tracker entries, tailored resumes, letters),
* the filters (title words, company, place, score, how recent, levels to include or leave out),
* how many,
* which job is meant: a named one ("the ML Engineer job at Sanderson") or one from the earlier
  list ("the top two"), looked up in your saved jobs by code, never guessed,
* whether a question has to be asked first ("add jobs to tracker": which ones?).

The form is shown to you as "Here's what I understood" before anything changes. Numbers the code
can read straight from your words (a score, a count, "this week") override the model's reading,
and a change is only allowed when your own words ask for it.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AgentRun, Application, Job
from app.services import agent_checks
from app.services.agent_tools import _COUNTRY_ALIASES, _countries, _short
from app.services.llm_service import LLMResponseError, LLMTimeoutError, untrusted_block
from app.services.preferences import load_job_preferences

logger = logging.getLogger("careerpilot.agent")

Task = Literal[
    "find_jobs",
    "explain_match",
    "tailor_resume",
    "cover_letter",
    "track_jobs",
    "prepare_applications",
    "show_tracker",
    "search_new_jobs",
    "chat",
]
TASK_WORDS: dict[str, str] = {
    "find_jobs": "look through your saved jobs",
    "explain_match": "explain a match",
    "tailor_resume": "tailor your resume",
    "cover_letter": "write a cover letter",
    "track_jobs": "add jobs to your tracker",
    "prepare_applications": "prepare applications",
    "show_tracker": "show your tracker",
    "search_new_jobs": "search job sites for new jobs",
    "chat": "answer a question",
}
# The changes each task allows, as the tools that make them.
CHANGES: dict[str, set[str]] = {
    "tailor_resume": {"tailor_resume"},
    "cover_letter": {"draft_cover_letter"},
    "track_jobs": {"track_job"},
    "prepare_applications": {"tailor_resume", "draft_cover_letter", "track_job"},
}
# A change from the form is only allowed when your own words point at it, so a model that misreads
# "what's in my tracker?" as "add to tracker" changes nothing.
_SUPPORTS = {
    # "\btrack\b", not "track": "what's in my tracker?" asks for nothing to be added.
    "track_job": re.compile(r"\btrack\b|\btracking\b|shortlist|\badd\b|\bsave\b|prepar", re.I),
    "tailor_resume": re.compile(r"tailor|resume|\bcv\b|prepar", re.I),
    "draft_cover_letter": re.compile(r"letter|prepar", re.I),
}
# The levels jobs are labelled with (lead, staff and principal roles count as senior).
LEVELS = ("internship", "graduate", "entry_level", "junior", "mid", "senior")
_LEVEL_WORDS = {
    "intern": "internship",
    "internships": "internship",
    "grad": "graduate",
    "graduates": "graduate",
    "entry": "entry_level",
    "entry level": "entry_level",
    "entry-level": "entry_level",
    "mid level": "mid",
    "mid-level": "mid",
    "midlevel": "mid",
    "staff": "senior",
    "principal": "senior",
    "lead": "senior",
}


class LLMIntent(BaseModel):
    """The form the model fills in. Everything is optional; code checks and completes it."""

    model_config = ConfigDict(extra="ignore")

    summary: str = Field(default="", max_length=300)
    tasks: list[Task] = Field(default_factory=list, max_length=5)
    title_words: list[str] = Field(default_factory=list, max_length=8)
    company: str = Field(default="", max_length=100)
    job_title: str = Field(default="", max_length=150)
    location: str = Field(default="", max_length=100)
    countries: list[str] = Field(default_factory=list, max_length=8)
    min_score: int | None = Field(default=None, ge=0, le=100)
    posted_within_days: int | None = Field(default=None, ge=1, le=90)
    levels: list[str] = Field(default_factory=list, max_length=7)
    exclude_levels: list[str] = Field(default_factory=list, max_length=7)
    how_many: int | None = Field(default=None, ge=1, le=20)
    all_matching: bool = False
    earlier_positions: list[int] = Field(default_factory=list, max_length=10)
    # Working memory for replies: what to leave out from now on, and what you said to keep in mind.
    exclude_earlier_positions: list[int] = Field(default_factory=list, max_length=10)
    exclude_title_words: list[str] = Field(default_factory=list, max_length=6)
    remember: list[str] = Field(default_factory=list, max_length=3)

    @field_validator("tasks", mode="before")
    @classmethod
    def _known_tasks(cls, value: Any) -> Any:
        # A small model may write a task that isn't on the list; drop it rather than fail.
        if isinstance(value, list):
            return [v for v in value if v in TASK_WORDS]
        return value


SYSTEM_PROMPT = """You read a job seeker's request to CareerPilot, a local job search app, and fill \
in a form describing it. Don't do the task and don't answer it: only describe what is asked.

Fields:
- summary: the request restated in one short plain sentence, addressed to the user ("Add 10 AI jobs ...").
- tasks: what is asked, from: find_jobs (list or recommend saved jobs), explain_match (how well the \
user fits a job), tailor_resume, cover_letter, track_jobs (add to the tracker; "shortlist" means \
this), prepare_applications (resume, letter and tracker together), show_tracker (what is already \
tracked), search_new_jobs (search job sites for new listings), chat (anything else).
- title_words: words the job title must contain ("AI", "Python", "machine learning").
- company, job_title: when the user names a specific job or employer.
- location: a city or region ("London", "Cardiff"). countries: countries named.
- min_score: lowest match score asked for. posted_within_days: how recent ("this week" = 7).
- levels / exclude_levels: from internship, graduate, entry_level, junior, mid, senior.
- how_many: a number of jobs asked for. all_matching: true for "all", "every", "each".
- earlier_positions: for a reply, the positions in the earlier list it refers to ("the top two" = \
[1, 2], "the second one" = [2]).
- exclude_earlier_positions: jobs in the earlier list the user rules out ("forget that one" means \
the job just discussed, the first in the list: [1]).
- exclude_title_words: title words to leave out from now on ("no internships" = ["intern"]).
- remember: short facts the user states about themselves to keep in mind ("Not a student any more").
Leave out anything the request doesn't say. Never invent filters.

Examples:
"shortlist 10 AI jobs in the UK which score above 60% and add them to my tracker" ->
{"summary": "Add 10 AI jobs in the UK scoring 60 or more to your tracker", "tasks": ["find_jobs", \
"track_jobs"], "title_words": ["AI"], "countries": ["United Kingdom"], "min_score": 60, "how_many": 10}
"What's in my tracker?" -> {"summary": "Show what's in your tracker", "tasks": ["show_tracker"]}
"tailor my resume for the ML Engineer job at Sanderson" -> {"summary": "Tailor your resume for the \
ML Engineer job at Sanderson", "tasks": ["tailor_resume"], "company": "Sanderson", "job_title": "ML Engineer"}
"find junior python roles in London posted this week, not senior" -> {"summary": "Find junior Python \
roles in London posted in the last 7 days", "tasks": ["find_jobs"], "title_words": ["Python"], \
"location": "London", "posted_within_days": 7, "levels": ["junior"], "exclude_levels": ["senior"]}
A reply "do that for the top two" after a list -> {"summary": "Do that for the first two jobs in the \
list", "tasks": [...the earlier tasks...], "earlier_positions": [1, 2]}
A reply "ok forget that one since I'm not a student any more, show my top 3 other matches as a table" \
-> {"summary": "Show your top 3 other matches as a table", "tasks": ["find_jobs"], "how_many": 3, \
"exclude_earlier_positions": [1], "remember": ["Not a student any more"]}"""


# ----------------------------------------------------------------------------- result


@dataclass
class Understood:
    """The checked form: what's shown to you and what the agent works from."""

    summary: str = ""
    tasks: list[str] = field(default_factory=list)
    changes: list[str] = field(default_factory=list)
    filters: dict[str, Any] = field(default_factory=dict)
    how_many: int | None = None
    all_matching: bool = False
    jobs: list[dict[str, Any]] = field(default_factory=list)  # [{id, label}] the jobs meant
    question: str = ""
    options: list[str] = field(default_factory=list)
    answer: str = ""  # an answer code can give without the model (a named job that isn't saved)
    source: str = "model"  # "model", or "words" when the model couldn't fill the form
    direct: bool = False  # CareerPilot answered itself, without the model
    # Working memory across replies: jobs left out ({id, label}), title words and levels left out,
    # and what you said to keep in mind. Carried from the request you reply to.
    memory: dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return {
            "summary": self.summary,
            "tasks": self.tasks,
            "changes": self.changes,
            "filters": self.filters,
            "how_many": self.how_many,
            "all_matching": self.all_matching,
            "jobs": self.jobs,
            "question": self.question,
            "options": self.options,
            "source": self.source,
            "direct": bool(self.answer),
            "memory": self.memory,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> Understood | None:
        if not data:
            return None
        known = {k: v for k, v in data.items() if k in cls.__dataclass_fields__}
        return cls(**known)

    def brief(self) -> str:
        """What the model is told CareerPilot understood, to work from."""
        parts = [f"CareerPilot read this request as: {self.summary or 'see the request'}."]
        if self.tasks:
            parts.append("Tasks: " + ", ".join(TASK_WORDS.get(t, t) for t in self.tasks) + ".")
        if self.filters:
            parts.append(f"Use these find_jobs filters: {_filters_json(self.filters)}.")
        if self.how_many:
            parts.append(f"How many jobs: {self.how_many}.")
        elif self.all_matching:
            parts.append("How many jobs: all that match.")
        if self.jobs:
            listed = "; ".join(f"job_id {j['id']}: {j['label']}" for j in self.jobs)
            parts.append(f"The job(s) the user means: {listed}. Use these job_id values.")
        memory = self.memory or {}
        if memory.get("excluded"):
            left = "; ".join(f"job_id {j['id']} ({j['label']})" for j in memory["excluded"])
            parts.append(f"The user ruled these out, so leave them out: {left}.")
        if memory.get("exclude_words") or memory.get("exclude_levels"):
            words = ", ".join([*memory.get("exclude_words", []), *memory.get("exclude_levels", [])])
            parts.append(f"Leave out jobs with these in the title or level: {words}.")
        if memory.get("notes"):
            parts.append("The user has told you: " + "; ".join(memory["notes"]) + ".")
        if self.changes:
            parts.append("Changes allowed: " + ", ".join(sorted(self.changes)) + ".")
        else:
            parts.append("The user asked for no changes: don't tailor, write letters or add tracker entries.")
        return " ".join(parts)


def _filters_json(filters: dict[str, Any]) -> str:
    import json

    return json.dumps(filters, ensure_ascii=False)


# ----------------------------------------------------------------------------- reading the words


_PERCENT = re.compile(r"\b(\d{2,3})\s*%")
_SCORE = re.compile(
    r"\b(?:scor\w*|match\w*)\s+(?:of\s+)?(?:over|above|at least|more than|>=?|of)\s*(\d{2,3})\b"
    r"|\b(?:over|above|at least|more than)\s+(\d{2,3})\b",
    re.I,
)
_DAYS = re.compile(r"\b(?:last|past|within)\s+(\d{1,2})\s+days?\b", re.I)
_RECENT = {
    r"\btoday\b|\bposted (?:in the last )?(?:24 hours|1 day|a day)\b|\b1 day ago\b": 1,
    r"\byesterday\b|\b2 days ago\b": 2,
    r"\bthis week\b|\blast week\b|\bpast week\b|\blast 7 days\b": 7,
    r"\bthis month\b|\blast month\b|\bpast month\b": 30,
}


def score_from_words(goal: str) -> int | None:
    for pattern in (_PERCENT, _SCORE):
        m = pattern.search(goal)
        if m:
            value = int(next(g for g in m.groups() if g))
            if 0 < value <= 100:
                return value
    return None


def days_from_words(goal: str) -> int | None:
    m = _DAYS.search(goal)
    if m and 1 <= int(m.group(1)) <= 90:
        return int(m.group(1))
    for pattern, days in _RECENT.items():
        if re.search(pattern, goal, re.I):
            return days
    return None


def _levels(values: list[str]) -> list[str]:
    out: list[str] = []
    for value in values:
        key = " ".join(value.casefold().replace("_", " ").split())
        level = _LEVEL_WORDS.get(key) or key.replace(" ", "_")
        if level in LEVELS and level not in out:
            out.append(level)
    return out


def _places(form: LLMIntent) -> tuple[str, list[str]]:
    """Cities named as countries become the location; countries use the names job sources know."""
    location = form.location.strip()
    countries: list[str] = []
    for value in form.countries:
        key = " ".join(value.casefold().split())
        mapped = _COUNTRY_ALIASES.get(key)
        if mapped and key not in {"uk", "u.k.", "gb", "us", "usa", "u.s.", "u.s.a.", "america"} | {
            "great britain",
            "britain",
            "england",
            "scotland",
            "wales",
            "united states of america",
            "remote",
        }:
            location = location or value.strip()  # "London" given as a country
            continue
        countries += _countries([value]) or []
    return location, list(dict.fromkeys(countries))


# ----------------------------------------------------------------------------- understanding


def understand(
    db: Session,
    llm: Any,
    goal: str,
    previous: AgentRun | None,
    earlier_jobs: list[dict[str, Any]],
    timeout: float,
) -> Understood:
    """Turn the request into the checked form. Never raises: if the model can't fill the form,
    the request is read from its words alone."""
    prefs = load_job_preferences(db)
    context = [f"Today is {date.today().isoformat()}."]
    context.append(
        f"The user's saved target roles: {', '.join(prefs.role_categories) or 'none'}; "
        f"saved countries: {', '.join(prefs.countries) or 'none'}."
    )
    if previous is not None:
        context.append(f"This is a reply. The earlier request was: {_short(previous.goal, 300)}")
        if earlier_jobs:
            listed = "\n".join(f"{n}. {j['label']}" for n, j in enumerate(earlier_jobs, start=1))
            context.append(f"The earlier list of jobs, in order:\n{listed}")
        if previous.answer:
            context.append(f"The earlier answer: {_short(previous.answer, 600)}")
    user = (
        "\n".join(context)
        + "\n\n"
        + untrusted_block("request", goal)
        + "\n\nFill in the form for this request."
    )
    form: LLMIntent | None
    try:
        form = llm.generate_structured(system=SYSTEM_PROMPT, user=user, schema=LLMIntent, timeout=timeout)
    except (LLMResponseError, LLMTimeoutError) as exc:
        logger.info("agent_intent_fallback reason=%s", type(exc).__name__)
        form = None
    result = complete(db, goal, form, previous, earlier_jobs)
    return result


def complete(
    db: Session,
    goal: str,
    form: LLMIntent | None,
    previous: AgentRun | None,
    earlier_jobs: list[dict[str, Any]],
) -> Understood:
    """Check the model's form against your words and the saved jobs, and fill in what code can."""
    # "model" only when the model actually said what is asked: fixed plans are used only then.
    out = Understood(source="model" if form is not None and form.tasks else "words")
    form = form or LLMIntent()
    affirmative = previous is not None and agent_checks.is_affirmative(goal)

    tasks = list(dict.fromkeys(form.tasks))
    # Changes: what your words ask for, plus what the form says when your words support it.
    changes = set(agent_checks.requested(goal))
    for task in tasks:
        for tool in CHANGES.get(task, set()):
            if _SUPPORTS[tool].search(goal):
                changes.add(tool)
    if affirmative and previous is not None:
        changes |= agent_checks.requested(previous.answer) | agent_checks.requested(previous.goal)
    earlier = Understood.from_dict(previous.intent) if previous is not None else None
    if earlier is not None and previous is not None and not previous.steps:
        # Answering the agent's question ("which jobs?"), or changing a request that hadn't run
        # yet ("only 3"): the earlier request's tasks and changes still apply.
        changes |= set(earlier.changes)
        tasks += [t for t in earlier.tasks if t not in tasks and t != "chat"]
    out.changes = sorted(changes)
    # A task that makes something you didn't ask for is dropped ("what's in my tracker?" read as
    # "add to tracker"), so the request is planned as what it is.
    needs = {
        "track_jobs": {"track_job"},
        "tailor_resume": {"tailor_resume"},
        "cover_letter": {"draft_cover_letter"},
    }
    tasks = [t for t in tasks if not (needs.get(t) and not needs[t] & changes)]
    if "prepare_applications" in tasks and not changes:
        tasks.remove("prepare_applications")
    for tool, task in (("track_job", "track_jobs"), ("tailor_resume", "tailor_resume")):
        if tool in changes and task not in tasks and "prepare_applications" not in tasks:
            tasks.append(task)
    if (
        "draft_cover_letter" in changes
        and "cover_letter" not in tasks
        and "prepare_applications" not in tasks
    ):
        tasks.append("cover_letter")
    if not tasks:
        tasks = ["chat"]
    out.tasks = tasks

    # Filters: numbers read straight from your words win over the model's reading.
    location, countries = _places(form)
    filters: dict[str, Any] = {}
    words = [w.strip() for w in form.title_words if w.strip()]
    if words:
        filters["roles"] = words
    if location:
        filters["location"] = location
    if countries:
        filters["countries"] = countries
    score = score_from_words(goal) or form.min_score
    if score is not None:
        filters["min_score"] = score
    days = days_from_words(goal) or form.posted_within_days
    if days is not None:
        filters["posted_within_days"] = days
    levels, excluded = _levels(form.levels), _levels(form.exclude_levels)
    if levels:
        filters["levels"] = [lv for lv in levels if lv not in excluded]
    # Levels left out ("not senior") aren't turned into a list of levels to include: that dropped
    # every job whose level isn't stated (run 26 found nothing). They go into the memory instead,
    # and CareerPilot leaves out only jobs at those levels.
    out.filters = filters

    if not words and not (form.company.strip() or form.job_title.strip()):
        # The model gave no title words (or couldn't fill the form): take them from "AI jobs".
        words = _title_words_from(goal)
        if words:
            filters["roles"] = words

    counted = agent_checks.wanted_count(goal, plural_means_all=False)
    number_in_words = counted if counted != 1 or re.search(r"\b(1|one)\b", goal, re.I) else None
    out.how_many = number_in_words or form.how_many
    out.all_matching = out.how_many is None and (
        form.all_matching or bool(re.search(r"\b(all|every|each)\b", goal, re.I))
    )
    out.summary = _short(form.summary, 300) or _short(goal, 200)

    if earlier is not None and previous is not None and not previous.steps:
        # Changing a request that hadn't run yet ("only 3", "in London"): keep the rest of it.
        for key, value in earlier.filters.items():
            out.filters.setdefault(key, value)
        if not out.how_many and not out.all_matching:
            out.how_many, out.all_matching = earlier.how_many, earlier.all_matching

    # Which job is meant: from the earlier list, or named.
    if form.earlier_positions and earlier_jobs:
        out.jobs = [
            earlier_jobs[p - 1] for p in dict.fromkeys(form.earlier_positions) if 1 <= p <= len(earlier_jobs)
        ]
    elif form.company.strip() or form.job_title.strip():
        _resolve_named(db, out, form.company.strip(), form.job_title.strip())
    else:
        # The model didn't name a company or job: look for "at Sanderson" or "the Sanderson job".
        company, name = _named_from(goal)
        if company:
            _resolve_named(db, out, company, "")
        elif name:
            _resolve_named(db, out, name, "")
            if not out.jobs and not out.question:
                out.answer = ""
                _resolve_named(db, out, "", name)
    if (
        not out.jobs
        and earlier_jobs
        and previous is not None
        and previous.steps
        and _THEM.search(goal)
        and not words
    ):
        # "Now add them to my tracker": the jobs the earlier request showed.
        out.jobs = list(earlier_jobs)
    _remember(out, form, goal, earlier, earlier_jobs)
    numbered = [int(n) for n in _JOB_NUMBER.findall(goal)]
    if numbered and not out.jobs:
        # "Track job 55": a job number from the Jobs page.
        rows = {j.id: j for j in db.scalars(select(Job).where(Job.id.in_(numbered)))}
        out.jobs = [
            {"id": n, "label": f"{_short(rows[n].title, 70)} at {_short(rows[n].company, 40)}"}
            for n in numbered
            if n in rows
        ]

    # A change with nothing to say which jobs: ask rather than guess (run 27 added 8 random jobs).
    has_criteria = bool(
        words
        or location
        or score is not None
        or days is not None
        or levels
        or excluded
        or out.how_many
        or out.all_matching
        or out.jobs
        or form.company.strip()
        or form.job_title.strip()
        or (affirmative and earlier_jobs)
        or "prepare_applications" in tasks
        or _RANKED.search(goal)
        or _ONE_JOB.search(goal)
    )
    if changes and not has_criteria and not out.question and not out.answer:
        verb = "add to your tracker" if changes == {"track_job"} else "prepare"
        out.question = f"Which jobs should I {verb}?"
        out.options = ["My 5 best matches", "Jobs scoring over 80", "AI jobs in the UK posted this week"]
    return out


def _resolve_named(db: Session, out: Understood, company: str, title: str) -> None:
    """Look a named job up in your saved jobs (tracked ones included). One clear match is used;
    several similar ones become a question; none becomes a plain answer when the task needs it."""
    stmt = select(Job).where(Job.duplicate_of_id.is_(None), Job.status != "closed")
    if company:
        stmt = stmt.where(Job.company.ilike(f"%{re.sub(r'[%_]', ' ', company)}%"))
    candidates = list(db.scalars(stmt.limit(200)))
    if title:
        wanted = _title_tokens(title)
        scored = sorted(
            ((_overlap(wanted, _title_tokens(j.title)), j) for j in candidates),
            key=lambda pair: (-pair[0], pair[1].id),
        )
        candidates = [j for s, j in scored if s >= 0.5]
        best = scored[0][0] if scored else 0
        candidates = [j for s, j in scored if s >= max(0.5, best - 0.01)] or candidates
    tracked = {
        a.job_id
        for a in db.scalars(select(Application).where(Application.job_id.in_([j.id for j in candidates])))
    }

    def label(j: Job) -> str:
        where = f" ({_short(j.location, 30)})" if j.location else ""
        mark = " (in your tracker)" if j.id in tracked else ""
        return f"{_short(j.title, 70)} at {_short(j.company, 40)}{where}{mark}"

    named = " at ".join(p for p in (title, company) if p) or "that job"
    if len(candidates) == 1:
        out.jobs = [{"id": candidates[0].id, "label": label(candidates[0])}]
    elif not candidates:
        needs_job = any(t in out.tasks for t in ("tailor_resume", "cover_letter", "explain_match"))
        if needs_job and "search_new_jobs" not in out.tasks:
            out.answer = (
                f"I couldn't find a saved job matching “{_short(named, 80)}”. Search for new jobs on the "
                "Jobs page, or add it on the Applications page (Add a job found elsewhere), then ask again."
            )
    elif any(t in out.tasks for t in ("tailor_resume", "cover_letter", "explain_match")):
        out.question = (
            f"I found {len(candidates)} saved jobs matching “{_short(named, 80)}”. Which one do you mean?"
        )
        out.options = [label(j) for j in candidates[:4]]
        out.jobs = [{"id": j.id, "label": label(j)} for j in candidates[:4]]
    else:
        out.jobs = [{"id": j.id, "label": label(j)} for j in candidates[:10]]


_THEM = re.compile(r"\b(them|these|those|all of them|the same jobs?)\b", re.I)
_FORGET = re.compile(
    r"\b(forget|skip|drop|ignore|leave out|not|except|without|remove)\b"
    r"[^.?!,\n]{0,15}\b(that one|this one|that job|it)\b",
    re.I,
)
_NO_WORDS = re.compile(
    r"\b(?:no|not|without|exclude|excluding|except|skip)\s+(internships?|interns?|contracts?|part[- ]time|"
    r"temporary|senior|lead|graduate|apprenticeships?)\b",
    re.I,
)
_WORD_LEVELS = {
    "internship": "internship",
    "internships": "internship",
    "intern": "internship",
    "interns": "internship",
    "senior": "senior",
    "lead": "senior",
    "graduate": "graduate",
}


def _remember(
    out: Understood,
    form: LLMIntent,
    goal: str,
    earlier: Understood | None,
    earlier_jobs: list[dict[str, Any]],
) -> None:
    """Working memory for a conversation: start from what the request you reply to remembered, and
    add what this reply rules out or says. A fresh request starts with an empty memory."""
    before = (earlier.memory if earlier is not None else None) or {}
    excluded = list(before.get("excluded", []))
    words = list(before.get("exclude_words", []))
    levels = list(before.get("exclude_levels", []))
    notes = list(before.get("notes", []))

    positions = list(form.exclude_earlier_positions)
    if not positions and earlier_jobs and _FORGET.search(goal):
        positions = [1]  # "forget that one": the job just discussed
    for p in positions:
        if 1 <= p <= len(earlier_jobs) and all(j["id"] != earlier_jobs[p - 1]["id"] for j in excluded):
            excluded.append(earlier_jobs[p - 1])
    for word in [*form.exclude_title_words, *(m.group(1) for m in _NO_WORDS.finditer(goal))]:
        key = word.casefold().strip()
        level = _WORD_LEVELS.get(key)
        if level:
            if level not in levels:
                levels.append(level)
        elif key:
            stem = re.sub(r"(ships?|s)$", "", key) or key
            if stem not in words:
                words.append(stem)
    for level in _levels(form.exclude_levels):
        if level not in levels:
            levels.append(level)
    for note in form.remember:
        note = _short(" ".join(note.split()), 120)
        if note and note.casefold() not in {n.casefold() for n in notes}:
            notes.append(note)

    out.memory = {
        k: v
        for k, v in {
            "excluded": excluded[-10:],
            "exclude_words": words[-6:],
            "exclude_levels": levels,
            "notes": notes[-6:],
        }.items()
        if v
    }
    gone = {j["id"] for j in excluded}
    out.jobs = [j for j in out.jobs if j["id"] not in gone]


# "the ML Engineer job", "this role": one job is meant, so there's no need to ask which.
_ONE_JOB = re.compile(r"\b(the|this|that)\b[^.?!\n]{0,60}\b(job|role|position|vacancy)\b(?!s)", re.I)
_AT_COMPANY = re.compile(r"\bat ([A-Z][\w&.'-]*(?:\s+[A-Z][\w&.'-]*){0,3})")
_THE_NAMED = re.compile(r"\bthe ([A-Z][\w&.'/-]*(?:\s+[A-Z][\w&.'/-]*){0,4}) (?:job|role|position)\b")


def _named_from(goal: str) -> tuple[str, str]:
    """A company ("at Sanderson") or a name ("the Harbour Analytics job") in the words."""
    m = _AT_COMPANY.search(goal)
    if m:
        return m.group(1).strip(), ""
    m = _THE_NAMED.search(goal)
    return ("", m.group(1).strip()) if m else ("", "")


_JOB_NUMBER = re.compile(r"\bjob\s*(?:id\s*|number\s*|no\.?\s*)?#?(\d{1,7})\b", re.I)
# "my top jobs", "the best two": ranked by match, which is a way of choosing.
_RANKED = re.compile(r"\b(top|best|highest|strongest|most suitable)\b", re.I)
_NOT_TITLE = {
    "my", "the", "these", "those", "all", "every", "each", "new", "saved", "some", "sum", "best", "top",
    "them", "any", "more", "other", "good", "matching", "suitable", "find", "search", "add", "track",
    "shortlist", "for", "of", "remote", "uk", "london", "local", "few", "many", "most", "great",
}  # fmt: skip
_BEFORE_JOBS = re.compile(
    r"\b([A-Za-z][\w/+#.-]{1,30})\s+(?:jobs|roles|positions|openings|vacancies)\b", re.I
)


def _title_words_from(goal: str) -> list[str]:
    out: list[str] = []
    for m in _BEFORE_JOBS.finditer(goal):
        word = m.group(1)
        if word.casefold() in _NOT_TITLE or word.isdigit():
            continue
        word = word.upper() if word.casefold() in ("ai", "ml") else word
        if word not in out:
            out.append(word)
    return out[:3]


_ABBREVIATIONS = {"ml": ["machine", "learning"], "swe": ["software", "engineer"], "dev": ["developer"]}
_STOP = {"the", "a", "an", "job", "role", "position", "at", "for", "of", "and", "in"}


def _title_tokens(text: str) -> set[str]:
    out: set[str] = set()
    for token in re.sub(r"[^\w]+", " ", text.casefold()).split():
        if token in _STOP:
            continue
        out |= set(_ABBREVIATIONS.get(token, [token]))
    return out


def _overlap(wanted: set[str], title: set[str]) -> float:
    return len(wanted & title) / len(wanted) if wanted else 0.0
