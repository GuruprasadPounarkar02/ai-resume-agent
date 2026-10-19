"""Sentence-by-sentence checks for cover letters.

A cover letter talks about two things: you, and the job. Sentences in the first person
("I", "my", "me") are claims about you and are checked against your resume and profile:

* skills and technologies must be ones you have (unless the sentence is about learning
  them: "I'm keen to learn Kubernetes");
* leadership or ownership claims must appear in your resume;
* degree levels can't be higher than your profile shows.

Every sentence is checked for numbers and names, which must come from your resume, your
profile or the job listing. Text in [square brackets] is a placeholder still to be filled
in. Common filler phrases and very short or long letters get style notes.
"""

from __future__ import annotations

import re

from app.schemas.cover_letter import LetterIssue
from app.services.claim_validator import (
    _CAPITALISED,
    _COMMON_CAPS,
    _EXPANSIONS,
    _LEADERSHIP,
    _NUMBER_WORDS,
    SkillVocabulary,
    _numbers,
    _words,
)
from app.services.job_requirements import education_level
from app.services.profile_extractor import skill_terms
from app.utils.text_processing import normalise

_FIRST_PERSON = re.compile(r"(?<![a-z’'])(i|i'm|i’m|i've|i’ve|i'd|i’d|my|me|myself)(?![a-z])")
# "I'm keen to learn Kubernetes" is not a claim to know it. ("machine learning" must not count.)
_LEARNING = re.compile(
    r"\b(?:learn|learning (?:more|about|how)|(?:to|in) (?:develop|gain|grow|build up) (?:my |some )?"
    r"(?:knowledge|experience|skills)|new to|not yet|haven'?t|have not|no experience)\b"
)
_PLACEHOLDER = re.compile(r"\[[^\]]{2,}\]")
_SENTENCES = re.compile(r"(?:(?<=[.!?])|(?<=[.!?][\])”\"']))\s+(?=[A-Z\[“\"'])")
CLICHES = [
    "i am writing to express my interest",
    "i am writing to apply",
    "passionate about",
    "team player",
    "hard-working",
    "hardworking",
    "go-getter",
    "think outside the box",
    "results-driven",
    "results driven",
    "self-starter",
    "dynamic",
    "synergy",
    "perfect fit",
    "ideal candidate",
    "best candidate",
    "detail-oriented",
    "fast-paced environment",
    "wear many hats",
]
_EXTRA_COMMON = {"Dear", "Hiring", "Manager", "Team", "Kind", "Regards", "Yours", "Sincerely", "Faithfully",
                 "Thank", "Best", "Hello", "Hi"}  # fmt: skip


def split_sentences(text: str) -> list[str]:
    out: list[str] = []
    for para in re.split(r"\n\s*\n|\n", text):
        para = para.strip()
        if para:
            out.extend(s.strip() for s in _SENTENCES.split(para) if s.strip())
    return out


def check_sentence(
    sentence: str,
    *,
    source: str,
    listing: str,
    vocab: SkillVocabulary,
    candidate_skills: set[str],
    allowed_names: list[str],
    edu_rank: int,
) -> list[str]:
    """Reasons a sentence isn't supported (empty list = fine)."""
    problems: list[str] = []
    norm = normalise(sentence)
    source_norm = normalise(source)
    listing_norm = normalise(listing)
    first_person = bool(_FIRST_PERSON.search(norm))
    learning = bool(_LEARNING.search(norm))

    known_numbers = _numbers(source) | _numbers(listing)
    new_numbers = sorted(n for n in _numbers(sentence) if n not in known_numbers and n != "%")
    if new_numbers:
        problems.append(f"Uses a number that isn't in your resume or the listing: {', '.join(new_numbers)}.")
    if first_person:
        words = (_words(sentence) & _NUMBER_WORDS) - _words(source) - _words(listing)
        if words:
            problems.append(f"Uses an amount that isn't in your resume: {', '.join(sorted(words))}.")

    if first_person and not learning:
        allowed = {s.lower() for s in candidate_skills}
        claimed = sorted(
            s
            for s in vocab.found_in(sentence)
            if s.lower() not in allowed and not vocab.in_source(s, source, source_norm)
        )
        if claimed:
            problems.append(
                f"Says you have {', '.join(claimed)}, which "
                f"{'isn’t' if len(claimed) == 1 else 'aren’t'} in your resume."
            )
        lead = _LEADERSHIP.findall(norm)
        if lead and not _LEADERSHIP.search(source_norm):
            problems.append(f"Claims leadership (“{lead[0]}”) that your resume doesn't mention.")
        rank = {"degree": 2, "bachelor": 2, "master": 3, "phd": 4}.get(education_level(sentence), 0)
        if rank > edu_rank:
            problems.append("Mentions a degree level higher than your profile shows.")

    allowed_text = normalise(" ".join(allowed_names))
    skill_words = {w for s in vocab.found_in(sentence) for t in skill_terms(s) for w in _words(t)}
    unknown: list[str] = []
    for m in _CAPITALISED.finditer(sentence):
        token = m.group(1)
        if not sentence[: m.start(1)].strip():
            continue  # first word of the sentence
        low = token.lower()
        if token in _COMMON_CAPS or token in _EXTRA_COMMON or low in skill_words:
            continue
        if low in source_norm or low in listing_norm or low in allowed_text:
            continue
        if low in _EXPANSIONS and any(e in source_norm or e in listing_norm for e in _EXPANSIONS[low]):
            continue
        unknown.append(token)
    if unknown:
        problems.append(
            f"Mentions {', '.join(dict.fromkeys(unknown))}, which isn't in your resume or the listing."
        )
    return problems


def check_letter(
    greeting: str,
    body: str,
    closing: str,
    *,
    source: str,
    listing: str,
    vocab: SkillVocabulary,
    candidate_skills: set[str],
    allowed_names: list[str],
    edu_rank: int,
) -> list[LetterIssue]:
    issues: list[LetterIssue] = []
    for part in (greeting, body, closing):
        for sentence in split_sentences(part):
            if _PLACEHOLDER.search(sentence):
                issues.append(
                    LetterIssue(
                        sentence=sentence, kind="placeholder", message="Fill in the text in [brackets]."
                    )
                )
                continue
            for problem in check_sentence(
                sentence,
                source=source,
                listing=listing,
                vocab=vocab,
                candidate_skills=candidate_skills,
                allowed_names=allowed_names,
                edu_rank=edu_rank,
            ):
                issues.append(LetterIssue(sentence=sentence, kind="unsupported", message=problem))
            norm = normalise(sentence)
            for cliche in CLICHES:
                if cliche in norm:
                    issues.append(
                        LetterIssue(
                            sentence=sentence,
                            kind="style",
                            message=f"“{cliche}” is common filler; say something specific instead.",
                        )
                    )
                    break
    words = len(body.split())
    if body.strip() and words < 150:
        issues.append(
            LetterIssue(
                sentence="",
                kind="style",
                message=f"Quite short ({words} words). Most cover letters are 250–400 words.",
            )
        )
    elif words > 450:
        issues.append(
            LetterIssue(
                sentence="",
                kind="style",
                message=f"Quite long ({words} words). Most cover letters are 250–400 words.",
            )
        )
    return issues
