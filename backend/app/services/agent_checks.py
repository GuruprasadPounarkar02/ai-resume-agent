"""Checks on what the agent says against what it actually did.

Small local models sometimes stop early ("Would you like me to tailor your resume?") or claim work
they never did ("I've added these jobs to your tracker" without calling ``track_job``). These
checks compare the request and the model's answer with the tools that actually ran, so the agent
can be sent back to finish the job, and you are told plainly when its answer isn't true.

They match words, not meaning, so they err on the side of asking the model to check again; the
model can still answer if the work truly isn't needed.
"""

from __future__ import annotations

import re

# The tools that change something, how to describe them, and the words that ask for or claim them.
ACTIONS: dict[str, dict[str, str]] = {
    "tailor_resume": {
        "did": "tailored a resume",
        "made": "tailored resume was made",
        "thing": "tailored resumes",
    },
    "draft_cover_letter": {
        "did": "drafted a cover letter",
        "made": "cover letter was drafted",
        "thing": "cover letters",
    },
    "track_job": {
        "did": "added jobs to the tracker",
        "made": "job was added to your tracker",
        "thing": "tracker entries",
    },
}

_NEGATION = re.compile(
    r"\b(not|never|no|didn't|did not|haven't|have not|couldn't|could not|can't|cannot|won't|unable)\b"
)
_SENTENCES = re.compile(r"(?<=[.!?])\s+|\n+")

_CLAIMS = {
    "track_job": re.compile(
        r"\b(added|adding|put|placed|saved|tracked)\b[^.!?\n]{0,120}\b(tracker|tracking|applications? list)\b"
        r"|\b(tracker|applications)\b[^.!?\n]{0,40}\b(now (includes|has|contains)|updated)\b"
    ),
    "tailor_resume": re.compile(
        r"\b(tailored|created|made|prepared|generated|built|updated|optimi[sz]ed)\b[^.!?\n]{0,80}\b(resume|cv)s?\b"
        r"|\b(resume|cv)s?\b[^.!?\n]{0,40}\b(tailored|created|prepared|generated|ready)\b"
    ),
    "draft_cover_letter": re.compile(
        r"\b(drafted|wrote|written|created|made|prepared|generated)\b[^.!?\n]{0,80}\bcover (letter|page)s?\b"
        r"|\bcover (letter|page)s?\b[^.!?\n]{0,40}\b(drafted|written|created|prepared|ready)\b"
    ),
}

_ASKS = {
    "track_job": re.compile(
        r"\b(add|put|save|move)\b[^.!?\n]{0,80}\b(to|in|into|on)\b[^.!?\n]{0,20}\b(tracker|applications)\b"
        r"|\bshortlist\b|\btrack (them|it|these|those|the|all|every|each|my|jobs?)\b"
    ),
    "tailor_resume": re.compile(
        r"\btailor|\b(make|create|prepare|write|update|optimi[sz]e)\b[^.!?\n]{0,40}\b(resume|cv)"
    ),
    "draft_cover_letter": re.compile(
        r"\b(cover (letter|page)|motivation letter)"
        r"|\b(write|draft|prepare|create|make)\b[^.!?\n]{0,40}\bletters?\b"
    ),
}
# "Prepare (3) applications" asks for the whole package.
_PREPARE = re.compile(
    r"\bprepare\b[^.!?\n]{0,40}\b(applications?|best|top|them|these|those|it|\d+|two|three|four|five)\b"
)
_PERMISSION = re.compile(
    r"\b(would you like|do you want|shall i|should i|want me to|let me know if you(?:'d| would) like)\b"
)


def requested(goal: str) -> set[str]:
    """The changing tools the request asks for."""
    text = goal.lower()
    wanted = {name for name, pattern in _ASKS.items() if pattern.search(text)}
    if _PREPARE.search(text):
        wanted |= set(ACTIONS)
    return wanted


def claimed(answer: str) -> set[str]:
    """The changing tools the answer says were done (sentences with a negation don't count)."""
    out: set[str] = set()
    for sentence in _SENTENCES.split(answer.lower()):
        if not sentence.strip() or _NEGATION.search(sentence) or _PERMISSION.search(sentence):
            continue
        out |= {name for name, pattern in _CLAIMS.items() if pattern.search(sentence)}
    return out


def asks_permission(answer: str) -> bool:
    return bool(_PERMISSION.search(answer.lower()))


def nudge(missing: set[str], false_claims: set[str], asked: bool) -> str:
    """What to tell the model when its answer doesn't match the request or what it did."""
    parts: list[str] = []
    for name in sorted(false_claims):
        parts.append(
            f"You said you {ACTIONS[name]['did']}, but you never called {name}, so nothing was done."
        )
    todo = sorted(missing | false_claims)
    if todo:
        tools = ", ".join(todo)
        parts.append(
            f"The user asked for this, so do it now: call {tools} for the jobs that fit, using the job_id "
            "values from the earlier results. Don't ask for permission; the user already asked."
        )
    elif asked:
        parts.append(
            "Don't ask for permission: the user already told you what to do. Continue with the tools."
        )
    parts.append(
        "Only give your final summary once the work is actually done, and describe only what the tools did."
    )
    return " ".join(parts)


def correction(false_claims: set[str]) -> str:
    """The note added to an answer that still claims work that wasn't done."""
    things = " or ".join(ACTIONS[n]["thing"] for n in sorted(false_claims))
    return (
        f"CareerPilot check: the answer below mentions {things}, but the agent didn't make any. "
        "Nothing was created; only the steps listed above happened."
    )
