"""Checks that generated resume text doesn't claim anything your resume doesn't support.

Every sentence the local model writes for a tailored resume goes through these checks
before it can be used. A change with a *problem* is never applied (the original wording is
kept); *warnings* are shown so you can judge.

Problems:
* a number, percentage or number word that isn't in the source text;
* a skill or technology that isn't in the source (for a bullet: that resume entry,
  including its listed technologies; for the summary: your confirmed skills);
* a leadership or ownership claim ("led", "managed", "spearheaded"…) that the source
  doesn't make;
* a name (company, product, place) that isn't in the source;
* a higher degree than your profile shows.

Warnings: wording that keeps little of the original, or bullets that got much longer.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from app.services.job_requirements import CASE_SENSITIVE_SKILLS, education_level
from app.services.profile_extractor import KNOWN_SKILLS, canonical_skill, skill_terms
from app.utils.text_processing import normalise, term_pattern

_NUMBER = re.compile(r"(?<![A-Za-z])\d+(?:[.,]\d+)*\s*%?|(?<![A-Za-z])%")
_NUMBER_WORDS = {
    "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve", "fifteen",
    "twenty", "thirty", "fifty", "hundred", "hundreds", "thousand", "thousands", "million", "millions",
    "billion", "dozen", "dozens", "double", "doubled", "tripled", "halved",
}  # fmt: skip
_LEADERSHIP = re.compile(
    r"(?<![a-z])(led|lead|leading|leader|managed|manage|managing|manager|headed|spearheaded|directed|"
    r"supervised|mentored|mentoring|owned|ownership|architected|founded|founder|co-founded|pioneered|"
    r"oversaw|oversee|overseeing|chaired)(?![a-z])"
)
_CAPITALISED = re.compile(r"(?<![\w.])([A-Z][A-Za-z0-9&+#.\-]*[A-Za-z0-9+#])")
_COMMON_CAPS = {
    "I", "A", "An", "The", "API", "APIs", "UI", "UX", "UK", "EU", "US", "CV", "IT", "QA", "CI", "CD", "OOP",
    "SaaS", "B2B", "B2C", "KPI", "KPIs", "MVP", "PoC", "POC", "JSON", "CSV", "PDF", "HTTP", "HTTPS", "SDK",
    "CLI", "GUI", "OS", "DB", "ORM", "MSc", "BSc", "BEng", "MEng", "PhD", "BA", "MA", "Bachelor", "Master",
    "Masters", "Computer", "Science", "Engineering", "Engineer", "Developer", "Graduate", "Intern",
}  # fmt: skip
# Abbreviations allowed when the source spells them out.
_EXPANSIONS = {
    "ml": ("machine learning",),
    "ai": ("artificial intelligence", "ai "),
    "dl": ("deep learning",),
    "cv": ("computer vision",),
    "nlp": ("natural language",),
    "llm": ("large language model", "llm"),
    "llms": ("large language model", "llm"),
}


@dataclass
class ClaimCheck:
    problems: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.problems


# ----------------------------------------------------------------------------- vocabulary


@dataclass
class SkillVocabulary:
    """Skill names worth checking for, with their search patterns. Names that are also everyday
    words (React, Swift, Excel…) only count when capitalised."""

    patterns: dict[str, list[re.Pattern[str]]]
    case_sensitive: set[str]

    @classmethod
    def build(cls, extra: list[str]) -> SkillVocabulary:
        names = [n for n, (cat, _) in KNOWN_SKILLS.items() if cat != "soft"]
        names += [canonical_skill(e) for e in extra if e and len(e) <= 60]
        patterns: dict[str, list[re.Pattern[str]]] = {}
        sensitive: set[str] = set()
        for name in dict.fromkeys(names):
            terms = [t for t in skill_terms(name) if t.strip()]
            if name in CASE_SENSITIVE_SKILLS:
                sensitive.add(name)
                patterns[name] = [
                    re.compile(rf"(?<![A-Za-z0-9]){re.escape(t)}(?![A-Za-z0-9])") for t in terms
                ]
            else:
                patterns[name] = [term_pattern(t) for t in terms]
        return cls(patterns, sensitive)

    def found_in(self, text: str) -> set[str]:
        norm = normalise(text)
        return {
            name
            for name, pats in self.patterns.items()
            if any(p.search(text if name in self.case_sensitive else norm) for p in pats)
        }

    def in_source(self, name: str, source: str, source_norm: str) -> bool:
        hay = source if name in self.case_sensitive else source_norm
        return any(p.search(hay) for p in self.patterns.get(name, []))


def _numbers(text: str) -> set[str]:
    return {re.sub(r"[\s,]", "", m.group(0)) for m in _NUMBER.finditer(text)}


def _words(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", normalise(text)))


def _content_words(text: str) -> set[str]:
    stop = {
        "the",
        "and",
        "with",
        "for",
        "from",
        "into",
        "that",
        "this",
        "using",
        "used",
        "use",
        "of",
        "to",
        "in",
        "on",
        "a",
        "an",
    }
    return {w for w in _words(text) if len(w) > 2 and w not in stop}


def _check_common(
    proposed: str,
    source: str,
    vocab: SkillVocabulary,
    allowed_skills: set[str],
    allowed_names: list[str],
    where: str,
) -> ClaimCheck:
    check = ClaimCheck()
    if not proposed.strip():
        check.problems.append("The suggestion is empty.")
        return check
    source_norm = normalise(source)

    source_numbers = _numbers(source)
    new_numbers = [n for n in _numbers(proposed) if n not in source_numbers and n != "%"]
    if new_numbers:
        check.problems.append(f"Adds a number that isn't in {where}: {', '.join(sorted(set(new_numbers)))}.")
    source_words = _words(source)
    new_number_words = sorted((_words(proposed) & _NUMBER_WORDS) - source_words)
    if new_number_words:
        check.problems.append(f"Adds an amount that isn't in {where}: {', '.join(new_number_words)}.")

    allowed = {s.lower() for s in allowed_skills}
    new_skills = sorted(
        s
        for s in vocab.found_in(proposed)
        if s.lower() not in allowed and not vocab.in_source(s, source, source_norm)
    )
    if new_skills:
        check.problems.append(
            f"Mentions {', '.join(new_skills)}, which "
            f"{'isn’t' if len(new_skills) == 1 else 'aren’t'} in {where}."
        )

    lead = _LEADERSHIP.findall(normalise(proposed))
    if lead and not _LEADERSHIP.search(source_norm):
        check.problems.append(f"Adds a leadership claim (“{lead[0]}”) that {where} doesn't make.")

    allowed_name_text = normalise(" ".join(allowed_names))
    skill_words = {w for s in vocab.found_in(proposed) for t in skill_terms(s) for w in _words(t)}
    unknown_names: list[str] = []
    for m in _CAPITALISED.finditer(proposed):
        token = m.group(1)
        start = m.start(1)
        before = proposed[:start].rstrip()
        if not before or before.endswith((".", ":", ";", "•", "-", "–")):
            continue  # first word of a sentence
        low = token.lower()
        if token in _COMMON_CAPS or low in skill_words:
            continue
        if low in source_norm or low in allowed_name_text:
            continue
        if low in _EXPANSIONS and any(e in source_norm for e in _EXPANSIONS[low]):
            continue
        unknown_names.append(token)
    if unknown_names:
        check.problems.append(
            f"Adds a name that isn't in {where}: {', '.join(dict.fromkeys(unknown_names))}."
        )
    return check


def check_bullet(proposed: str, original: str, entry_evidence: str, vocab: SkillVocabulary) -> ClaimCheck:
    """A rewritten bullet may use facts from the original bullet, plus skills listed for the same
    resume entry. Numbers must come from the original bullet itself."""
    check = _check_common(
        proposed, f"{original}\n{entry_evidence}", vocab, set(), [], "this part of your resume"
    )
    # Numbers are stricter: they must come from the same bullet, not another one in the entry.
    extra = [n for n in _numbers(proposed) if n not in _numbers(original) and n != "%"]
    if extra and not any("Adds a number" in p for p in check.problems):
        check.problems.append(f"Uses a number from elsewhere in the entry: {', '.join(sorted(set(extra)))}.")

    kept = _content_words(original)
    if kept:
        share = len(kept & _content_words(proposed)) / len(kept)
        if share < 0.5:
            check.warnings.append(
                "Keeps less than half of your original words. Check it still says the same thing."
            )
    if len(proposed) > max(2 * len(original), len(original) + 80):
        check.warnings.append("Much longer than the original.")
    if len(proposed.split()) > 40:
        check.warnings.append("Long for a bullet point (over 40 words).")
    return check


def check_summary(
    proposed: str,
    resume_text: str,
    vocab: SkillVocabulary,
    candidate_skills: set[str],
    allowed_names: list[str],
    highest_degree_rank: int,
) -> ClaimCheck:
    """A generated summary may only use your confirmed skills, numbers and names from your resume,
    and degree levels you hold."""
    check = _check_common(proposed, resume_text, vocab, candidate_skills, allowed_names, "your resume")
    level = education_level(proposed)
    rank = {"degree": 2, "bachelor": 2, "master": 3, "phd": 4}.get(level, 0)
    if rank > highest_degree_rank:
        check.problems.append("Mentions a degree level higher than your profile shows.")
    if re.search(r"(?<![a-z])(i|my|me)(?![a-z])", normalise(proposed)):
        check.warnings.append("Written in the first person; resumes usually leave out “I”.")
    if len(proposed.split()) > 80:
        check.warnings.append("Long for a summary (over 80 words).")
    return check
