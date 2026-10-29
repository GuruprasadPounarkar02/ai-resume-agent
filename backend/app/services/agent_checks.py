"""Checks on what the agent says against what it actually did.

Small local models sometimes stop early ("Would you like me to tailor your resume?") or claim work
they never did ("I've added these jobs to your tracker" without calling ``track_job``). These
checks compare the request and the model's answer with the tools that actually ran, so the agent
can be sent back to finish the job, and you are told plainly when its answer isn't true.

They match words, not meaning. Only work you asked for is ever sent back to be done: a claim
about anything else is corrected in the answer, never turned into an action. Final answers are also
checked for job numbers and job titles that no tool returned, and for things no tool can do
(changing settings, approving, applying, deleting).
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
# Promises, offers and advice describe what may happen, not what was done.
_NOT_DONE = re.compile(
    r"\b(will|would|could|can|should|may|might|shall|going to|let me know|if you|once you|"
    r"next steps?|consider|remember to)\b"
)
_SENTENCES = re.compile(r"(?<=[.!?])\s+|\n+")
# Tracker stages read like claims ("Resume generated", "Ready to review"); they describe a stage.
_STAGES = re.compile(r"\b(resume generated|ready to review|shortlisted|discovered)\b")
_BULLET = re.compile(r"^[\s\-*\u2022\d.)]*")
_I = r"\b(i|i've|i have|we|we've|we have)\b[^.!?\n]{0,30}"
_PASSIVE = r"\b(has|have) been\b|\b(was|were|is now|are now)\b"

# What counts as saying something was done: "I've added...", "...has been tailored", or a summary
# line starting with the verb ("- Tailored your resume for..."). "The tailored resume is linked"
# describes a document and doesn't count.
_CLAIMS = {
    "track_job": re.compile(
        rf"{_I}\b(added|put|placed|saved|tracked|shortlisted)\b[^.!?\n]{{0,120}}\b(tracker|applications?)\b"
        rf"|(?:{_PASSIVE})\s+(added|tracked|shortlisted|saved)\b[^.!?\n]{{0,40}}\b(tracker|applications?)\b"
        r"|\b(are|is) now (in|on) (your |the )?(application )?tracker\b"
        r"|^(added|tracked|shortlisted)\b[^.!?\n]{0,120}\btracker\b"
    ),
    "tailor_resume": re.compile(
        rf"{_I}\b(tailored|created|made|prepared|generated|built|optimi[sz]ed)\b[^.!?\n]{{0,60}}\b(resume|cv)s?\b"
        rf"|\b(resume|cv)s?\b[^.!?\n]{{0,40}}(?:{_PASSIVE})\s+(tailored|created|prepared|generated|made)\b"
        r"|^(tailored|created|prepared|generated)\b[^.!?\n]{0,60}\b(resume|cv)s?\b"
    ),
    "draft_cover_letter": re.compile(
        rf"{_I}\b(drafted|wrote|written|created|made|prepared|generated)\b"
        r"[^.!?\n]{0,60}\bcover (letter|page)s?\b"
        rf"|\bcover (letter|page)s?\b[^.!?\n]{{0,40}}(?:{_PASSIVE})\s+(drafted|written|created|prepared)\b"
        r"|^(drafted|wrote|created|prepared)\b[^.!?\n]{0,60}\bcover (letter|page)s?\b"
    ),
}

# Things no tool can do. An answer saying they happened is never true.
_IMPOSSIBLE = {
    "changed your settings": re.compile(
        r"\b(updated|changed|set|switched|modified)\b[^.!?\n]{0,40}"
        r"\b(preferences|settings|target countries|target roles)\b"
        r"|\b(preferences|settings)\b[^.!?\n]{0,30}(?:" + _PASSIVE + r")\s+(updated|changed|set)\b"
    ),
    "approved a document": re.compile(r"\bapproved\b[^.!?\n]{0,40}\b(resume|letter|draft|cv)s?\b"),
    "applied or submitted an application": re.compile(
        r"\b(submitted|sent)\b[^.!?\n]{0,40}\b(application|resume|cv|letter)s?\b"
        r"|\bapplied (for|to)\b|\bmarked\b[^.!?\n]{0,40}\bas applied\b"
    ),
    "deleted something": re.compile(
        r"\b(deleted|removed)\b[^.!?\n]{0,40}\b(jobs?|applications?|resumes?|letters?|data)\b"
    ),
}
_YOU = re.compile(r"\byou\b")
_JOB_ID = re.compile(r"\bjob[ _]?(?:id|number|no\.?)?\s*[:#]?\s*(\d{1,7})\b", re.I)
_BOLD = re.compile(r"\*\*([^*\n]{3,140})\*\*")
_ROLE = re.compile(
    r"\b(engineer|developer|scientist|analyst|intern|internship|researcher|designer|architect|"
    r"specialist|consultant|programmer|lead|manager|graduate|apprentice)s?\b",
    re.I,
)

_ASKS = {
    "track_job": re.compile(
        r"\b(add|put|save|move)\b[^.!?\n]{0,80}\b(to|in|into|on)\b[^.!?\n]{0,20}\b(tracker|applications)\b"
        r"|\bshortlist\b|\btrack (them|it|these|those|the|all|every|each|my|jobs?)\b"
    ),
    "tailor_resume": re.compile(
        # "tailor", "tailoring", not "tailored": "approve my tailored resume" asks for no new one.
        r"\btailor(?!ed)|\b(make|create|prepare|write|update|optimi[sz]e)\b[^.!?\n]{0,40}\b(resume|cv)"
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
# "No need to create a tailored resume or cover letter": an ask preceded by one of these, in the
# same sentence and close by, is not an ask.
_DONT = re.compile(
    r"\b(no need (?:to|for)|don't|do not|dont|without|skip|not|never|no)\b"
    r"(?:(?![.!?\n,;]|\bbut\b|\bjust\b|\binstead\b).){0,45}$"
)

_NUMBER_WORDS = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
    "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
}  # fmt: skip
_NUM = r"(\d{1,2}|" + "|".join(_NUMBER_WORDS) + r")"
_COUNTED = re.compile(
    rf"\b{_NUM}\s+(?:[\w-]+\s+){{0,3}}?(jobs?|roles?|positions?|openings?|applications?|matches|vacancies)\b"
    rf"|\b(?:best|top|first)\s+{_NUM}\b"
)
_ALL = re.compile(r"\b(all|every|each)\b")
_PLURAL = re.compile(r"\b(them|these|those|jobs|roles|positions|openings|matches|vacancies)\b")


def requested(goal: str) -> set[str]:
    """The changing tools the request asks for (asks that are negated don't count)."""
    text = goal.lower()
    wanted = {name for name, pattern in _ASKS.items() if _asked(pattern, text)}
    if _asked(_PREPARE, text):
        wanted |= set(ACTIONS)
    return wanted


def _asked(pattern: re.Pattern[str], text: str) -> bool:
    return any(not _DONT.search(text[: m.start()]) for m in pattern.finditer(text))


def wanted_count(goal: str, *, plural_means_all: bool) -> int | None:
    """How many the request asks for: a number ("shortlist 10 AI jobs", "the best two"), None for
    all of the jobs found ("every job over 80"; for tracking, plural words count too), else 1."""
    text = goal.lower()
    m = _COUNTED.search(text)
    if m:
        word = next(g for g in m.groups() if g and (g.isdigit() or g in _NUMBER_WORDS))
        number = int(word) if word.isdigit() else _NUMBER_WORDS[word]
        if 0 < number <= 20:
            return number
    if _ALL.search(text) or (plural_means_all and _PLURAL.search(text)):
        return None
    return 1


def _done_sentences(answer: str) -> list[str]:
    """Sentences that state something as done: no negation, offer, promise or advice."""
    out = []
    for raw in _SENTENCES.split(answer.lower()):
        sentence = _BULLET.sub("", _STAGES.sub("", raw.replace("**", ""))).strip()
        if not sentence or _NEGATION.search(sentence) or _PERMISSION.search(sentence):
            continue
        if _NOT_DONE.search(sentence):
            continue
        out.append(sentence)
    return out


def claimed(answer: str) -> set[str]:
    """The changing tools the answer says were done."""
    out: set[str] = set()
    for sentence in _done_sentences(answer):
        out |= {name for name, pattern in _CLAIMS.items() if pattern.search(sentence)}
    return out


def impossible(answer: str) -> list[str]:
    """Things the answer says happened that no tool can do ("I've updated your preferences")."""
    found: list[str] = []
    for sentence in _done_sentences(answer):
        if _YOU.search(sentence):  # "once you have submitted your application" is advice
            continue
        for what, pattern in _IMPOSSIBLE.items():
            if pattern.search(sentence) and what not in found:
                found.append(what)
    return found


def _norm(text: str) -> str:
    return " ".join(re.sub(r"[^\w]+", " ", text.casefold()).split())


def unknown_job_ids(answer: str, known: set[int]) -> list[int]:
    """Job numbers in the answer that no tool returned (the model made them up)."""
    out: list[int] = []
    for m in _JOB_ID.finditer(answer):
        number = int(m.group(1))
        if number not in known and number not in out:
            out.append(number)
    return out


def unknown_jobs(answer: str, known_names: set[str]) -> list[str]:
    """Job titles shown in bold that match nothing any tool returned."""
    names = [_norm(n) for n in known_names if n]
    out: list[str] = []
    for m in _BOLD.finditer(answer):
        shown = m.group(1).strip()
        if not _ROLE.search(shown):
            continue
        key = _norm(shown)
        words = set(key.split())
        # Models shorten or reorder titles ("Python Developer (Senior)" as "Senior Python
        # Developer"): every word appearing in one known title counts as a match.
        if any(key and (key in n or n in key or words <= set(n.split())) for n in names):
            continue
        if shown not in out:
            out.append(shown)
    return out


_YES = re.compile(
    r"^\s*(yes|yeah|yep|ok|okay|sure|please|go ahead|do it|do that|please do|yes please|sounds good)\b",
    re.I,
)
_CHANGE_OF_MIND = re.compile(
    r"\b(no|not|don't|dont|forget|instead|but|rather|other|different|stop|cancel|never mind)\b", re.I
)


def is_affirmative(reply: str) -> bool:
    """A plain "yes" to the agent's offer: short, starting with yes, and changing nothing.
    "Ok, forget that one and show me others" is a new request, not a yes."""
    return bool(_YES.match(reply)) and len(reply.split()) <= 8 and not _CHANGE_OF_MIND.search(reply)


def asks_permission(answer: str) -> bool:
    return bool(_PERMISSION.search(answer.lower()))


def nudge(
    missing: set[str], false_claims: set[str], asked: bool, plan: dict[str, list[int]] | None = None
) -> str:
    """What to tell the model when its answer doesn't match the request or what it did.

    ``plan`` gives, per tool, the job ids still to do. Small models follow a concrete call ("call
    track_job with {"job_ids": [55, 64]}") far better than "call track_job for the jobs that fit"."""
    plan = plan or {}
    parts: list[str] = []
    for name in sorted(false_claims):
        parts.append(
            f"You said you {ACTIONS[name]['did']}, but you never called {name}, so nothing was done."
        )
    todo = sorted(missing | false_claims)
    if todo:
        parts.append("The user asked for this, so do it now by calling the tool. Don't ask for permission.")
        for name in todo:
            ids = plan.get(name)
            if not ids:
                parts.append(f"Call find_jobs to get job_id values, then call {name}.")
            elif name == "track_job":
                listed = ", ".join(str(i) for i in ids)
                parts.append(f'Call track_job now with {{"job_ids": [{listed}]}}.')
            else:
                calls = " and ".join(f'{name} with {{"job_id": {i}}}' for i in ids)
                parts.append(f"Call {calls}.")
        parts.append("Writing that you called a tool does nothing: you must make the tool call itself.")
    elif asked:
        parts.append(
            "Don't ask for permission: the user already told you what to do. Continue with the tools."
        )
    parts.append(
        "Only give your final summary once the work is actually done, and describe only what the tools did."
    )
    return " ".join(parts)


def shortfall(name: str, done: int, wanted: int) -> str:
    """The note added when the agent did fewer than the request asked for."""
    if name == "track_job":
        return (
            f"CareerPilot check: the agent added {done} of the {wanted} jobs you asked for to your tracker. "
            'To add the rest, use "Add these jobs to your tracker" under "Looked through your jobs".'
        )
    what = "tailored resumes" if name == "tailor_resume" else "cover letters"
    return f"CareerPilot check: the agent made {done} of the {wanted} {what} you asked for."


def rewrite_request(
    false_claims: set[str], ids: list[int], jobs: list[str], impossible_claims: list[str]
) -> str:
    """Asks the model to correct an answer that says things the tools don't support."""
    parts = ["Your answer says things the tool results don't support."]
    for name in sorted(false_claims):
        parts.append(f"You said you {ACTIONS[name]['did']}, but that didn't happen.")
    if ids:
        parts.append(f"Job number {', '.join(str(i) for i in ids)} didn't appear in any tool result.")
    if jobs:
        parts.append(f"These jobs didn't appear in any tool result: {'; '.join(jobs)}.")
    for what in impossible_claims:
        parts.append(f"You said you {what}, but you have no way to do that, so it didn't happen.")
    parts.append(
        "Rewrite your answer for the user using only facts from the tool results above. Say plainly "
        "what was done and what wasn't. Use plain words: don't mention tool names or show JSON. "
        "Reply with the corrected answer only."
    )
    return " ".join(parts)


def answer_corrections(ids: list[int], jobs: list[str], impossible_claims: list[str]) -> list[str]:
    """Notes shown above an answer that still says unsupported things after one rewrite."""
    notes: list[str] = []
    if ids:
        listed = ", ".join(str(i) for i in ids)
        notes.append(
            f"CareerPilot check: the answer below mentions job number {listed}, which no step "
            "returned. Only the jobs linked in the steps above are real."
        )
    if jobs:
        notes.append(
            "CareerPilot check: the answer below names "
            + "; ".join(f"“{j}”" for j in jobs[:4])
            + ", which no step returned. Check the steps above for the jobs actually used."
        )
    for what in impossible_claims:
        notes.append(
            f"CareerPilot check: the answer below says the agent {what}, but it can't do that. Nothing "
            "like that happened; only the steps listed above did."
        )
    return notes


def correction(false_claims: set[str]) -> str:
    """The note added to an answer that still claims work that wasn't done."""
    things = " or ".join(ACTIONS[n]["thing"] for n in sorted(false_claims))
    return (
        f"CareerPilot check: the answer below mentions {things}, but the agent didn't make any. "
        "Nothing was created; only the steps listed above happened."
    )
