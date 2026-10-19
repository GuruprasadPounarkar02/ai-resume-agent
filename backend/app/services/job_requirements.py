"""Reading what a job listing asks for.

Two steps:

1. ``extract_rules`` — plain rules, always run, no model needed. The listing is split into
   sections ("Requirements", "Nice to have", "What you'll do" …) and sentences; known
   skills, years of experience, degrees, certifications, right-to-work notes, location
   conditions and spoken languages are picked out, each with the sentence it came from.
2. ``extract_with_ai`` — optional. The local model reads the listing (wrapped as untrusted
   data) and suggests requirements. Every suggestion is checked against the listing text;
   anything that cannot be found there is discarded. The results are merged with step 1.

Nothing here scores anything; see ``matching.py``.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import UTC, datetime

from app.schemas.match import (
    EducationLevel,
    Importance,
    JobRequirements,
    LLMJobRequirements,
    SkillRequirement,
    TextRequirement,
)
from app.services.job_normalizer import short
from app.services.llm_service import LLMService, untrusted_block
from app.services.profile_extractor import KNOWN_SKILLS, canonical_skill, skill_terms
from app.utils.text_processing import normalise, term_pattern

RULES_VERSION = "1"

# ----------------------------------------------------------------------------- sections

_HEADINGS: list[tuple[str, re.Pattern[str]]] = [
    (
        "preferred",
        re.compile(
            r"(nice[- ]to[- ]haves?|bonus|preferred|desirable|good to have|great to have|plus points?|"
            r"would be (a )?plus|ideally|extra credit|wünschenswert|von vorteil)"
        ),
    ),
    (
        "required",
        re.compile(
            r"(requirements?|qualifications?|what you('|’)?ll need|what we('|’)?re looking for|"
            r"what you('|’)?ll bring|what you bring|you have|you('|’)?ll have|about you|who you are|"
            r"must[- ]haves?|essential|skills( and experience)?|experience( required)?|your profile|"
            r"your skills|key skills|minimum qualifications|basic qualifications|ideal candidate|"
            r"ihr profil|dein profil|was du mitbringst|anforderungen)"
        ),
    ),
    (
        "responsibilities",
        re.compile(
            r"(responsibilities|what you('|’)?ll do|what you will do|the role|your role|role overview|"
            r"day[- ]to[- ]day|duties|your tasks|key tasks|in this role|you will|ihre aufgaben|"
            r"deine aufgaben|aufgaben)"
        ),
    ),
    (
        "benefits",
        re.compile(
            r"(benefits|perks|what we offer|why join|why you('|’)?ll love|compensation|we offer|"
            r"wir bieten|unser angebot)"
        ),
    ),
    ("about", re.compile(r"(about (us|the company|the team)|who we are|our mission|über uns)")),
]

_PREFERRED_MARK = re.compile(
    r"(nice to have|nice-to-have|bonus|preferred|desirable|a plus|is a plus|are a plus|advantage|"
    r"advantageous|ideally|beneficial|good to have|great to have|familiarity with|exposure to|"
    r"would be great|wünschenswert|von vorteil)"
)
_REQUIRED_MARK = re.compile(
    r"(must|required|requirement|essential|mandatory|strong|solid|proficien|expertise|"
    r"experience (with|in|using|of)|hands-on|knowledge of|you have|you will have|you bring|"
    r"demonstrable|proven|minimum|at least)"
)


def _heading_kind(line: str) -> str | None:
    """Classify a line as a section heading, or None if it is ordinary text."""
    stripped = line.strip()
    if not stripped or stripped.startswith("•") or len(stripped) > 70:
        return None
    text = normalise(stripped).rstrip(":").strip()
    looks_like_heading = stripped.endswith(":") or len(text.split()) <= 6
    if not looks_like_heading:
        return None
    for kind, pattern in _HEADINGS:
        if pattern.search(text):
            return kind
    return "other" if stripped.endswith(":") else None


@dataclass
class Sentence:
    text: str
    norm: str
    section: str  # required | preferred | responsibilities | benefits | about | other | intro
    is_bullet: bool


_SPLIT = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9•])")


def sentences(description: str) -> list[Sentence]:
    out: list[Sentence] = []
    section = "intro"
    for raw in description.split("\n"):
        line = raw.strip()
        if not line:
            continue
        kind = _heading_kind(line)
        if kind:
            section = kind
            continue
        is_bullet = line.startswith("•")
        body = line.lstrip("• ").strip()
        for part in _SPLIT.split(body):
            part = part.strip()
            if part:
                out.append(Sentence(part, normalise(part), section, is_bullet))
    return out


def importance_of(sentence: Sentence) -> Importance | None:
    """required / preferred / mentioned, or None for text that isn't about the candidate."""
    if _PREFERRED_MARK.search(sentence.norm):
        return "preferred"
    if sentence.section == "preferred":
        return "preferred"
    if sentence.section == "benefits":
        return None
    if sentence.section == "required" or _REQUIRED_MARK.search(sentence.norm):
        return "required"
    return "mentioned"


_RANK = {"required": 3, "preferred": 2, "mentioned": 1}


def _stronger(a: Importance, b: Importance) -> Importance:
    return a if _RANK[a] >= _RANK[b] else b


# ----------------------------------------------------------------------------- skills

# Skill names that are also everyday words; they only count when written with a capital.
CASE_SENSITIVE_SKILLS = {
    "React",
    "Swift",
    "Rust",
    "Ruby",
    "Excel",
    "Bootstrap",
    "Angular",
    "Agile",
    "Scrum",
    "Spring Boot",
}


@dataclass(frozen=True)
class _SkillPattern:
    name: str
    patterns: tuple[re.Pattern[str], ...]
    case_sensitive: bool
    # Cheap substring pre-check: at least one of these must occur in the listing.
    probes: tuple[str, ...]


def _skill_patterns(names: list[str]) -> list[_SkillPattern]:
    out = []
    for name in names:
        if name in CASE_SENSITIVE_SKILLS:
            pats = tuple(
                re.compile(rf"(?<![A-Za-z0-9]){re.escape(t)}(?![A-Za-z0-9])") for t in skill_terms(name)
            )
            out.append(_SkillPattern(name, pats, True, tuple(skill_terms(name))))
        else:
            terms = skill_terms(name)
            probes = tuple(normalise(t).split()[0] for t in terms if normalise(t))
            out.append(_SkillPattern(name, tuple(term_pattern(t) for t in terms), False, probes))
    return out


_KNOWN_PATTERNS = _skill_patterns([n for n, (cat, _) in KNOWN_SKILLS.items() if cat != "soft"])


def find_skills(sents: list[Sentence], patterns: list[_SkillPattern] | None = None) -> list[SkillRequirement]:
    found: dict[str, SkillRequirement] = {}
    full_text = "\n".join(s.text for s in sents)
    full_norm = "\n".join(s.norm for s in sents)
    for pattern in patterns if patterns is not None else _KNOWN_PATTERNS:
        hay_all = full_text if pattern.case_sensitive else full_norm
        if not any(probe in hay_all for probe in pattern.probes):
            continue
        for s in sents:
            hay = s.text if pattern.case_sensitive else s.norm
            if not any(p.search(hay) for p in pattern.patterns):
                continue
            importance = importance_of(s)
            if importance is None:
                continue
            current = found.get(pattern.name)
            if current is None or _RANK[importance] > _RANK[current.importance]:
                found[pattern.name] = SkillRequirement(
                    name=pattern.name, importance=importance, quote=short(s.text, 300)
                )
    order = sorted(found.values(), key=lambda r: (-_RANK[r.importance], r.name.lower()))
    return order


def custom_skill_patterns(names: list[str]) -> list[_SkillPattern]:
    """Patterns for the candidate's own skills that aren't in the built-in list."""
    extra = [n for n in dict.fromkeys(names) if canonical_skill(n) not in KNOWN_SKILLS and 1 < len(n) <= 60]
    return _skill_patterns(extra)


# ----------------------------------------------------------------------------- other requirements

_YEARS = re.compile(
    r"(?<![\d.])(\d{1,2})\s*\+?\s*(?:(?:-|to|–)\s*\d{1,2}\s*\+?\s*)?(?:years?|yrs?)(?:’|')?\s+"
    r"(?:of\s+)?(?:[a-z+#./-]+\s+){0,5}?(?:experience|exp\b)"
)
_EDU = re.compile(
    r"(?<![a-z])(bachelor'?s?|master'?s?|ph\.?\s?d|doctorate|doctoral|b\.?sc|m\.?sc|b\.?tech|m\.?tech|"
    r"b\.?eng|m\.?eng|mba|undergraduate degree|university degree|degree|hochschulabschluss|studium)(?![a-z])"
)
_FLEXIBLE = re.compile(
    r"(or equivalent|equivalent (practical |professional |work )?experience|or similar|or related experience)"
)
_CERT = re.compile(r"(?<![a-z])(certif\w*|accredit\w*)(?![a-z])")
_NOT_CERT = re.compile(r"certificate of sponsorship")
_WORK_AUTH = re.compile(
    r"(right to work|eligible to work|eligibility to work|authori[sz]ed to work|work permit|visa|sponsor\w*|"
    r"security clearance|sc clearance|dv clearance|(?<![a-z])bpss(?![a-z])|(?<![a-z])nppv|citizenship|"
    r"(?<![a-z])citizen(?![a-z])|permanent resident|settled status|arbeitserlaubnis)"
)
_CLEARANCE = re.compile(r"(clearance|bpss|nppv)")
_SPONSOR = re.compile(r"(sponsor|visa)")
_LOCATION = re.compile(
    r"(based in|must be located|located in|relocat\w+|on-?site|in the office|in-office|office-based|"
    r"days? (a|per) week|commut\w+|within \d+ (miles|km)|must live)"
)

LANGUAGES: dict[str, tuple[str, ...]] = {
    "English": ("english", "englisch"),
    "German": ("german", "deutsch", "deutschkenntnisse"),
    "French": ("french", "französisch"),
    "Dutch": ("dutch", "niederländisch"),
    "Spanish": ("spanish", "spanisch"),
    "Italian": ("italian",),
    "Polish": ("polish",),
    "Portuguese": ("portuguese",),
    "Swedish": ("swedish",),
    "Danish": ("danish",),
    "Norwegian": ("norwegian",),
    "Finnish": ("finnish",),
    "Hindi": ("hindi",),
    "Mandarin": ("mandarin", "chinese"),
    "Japanese": ("japanese",),
    "Arabic": ("arabic",),
}
_LANG_CONTEXT = re.compile(
    r"(fluent|fluency|native|proficien|business[- ]level|working knowledge|written and (spoken|verbal)|"
    r"spoken|speak|speaking|(?<![a-z])[abc][12](?![a-z0-9])|level|language|kenntnisse|sprach)"
)
_GERMAN_WORDS = {
    "und",
    "der",
    "die",
    "das",
    "mit",
    "für",
    "wir",
    "sie",
    "ist",
    "auf",
    "ein",
    "eine",
    "zu",
    "von",
    "du",
    "dich",
}
_ENGLISH_WORDS = {"and", "the", "with", "for", "we", "you", "is", "on", "a", "an", "to", "of", "your", "our"}


def education_level(text: str) -> EducationLevel:
    norm = normalise(text)
    if re.search(r"(ph\.?\s?d|doctorate|doctoral|(?<![a-z])dphil)", norm):
        return "phd"
    if re.search(
        r"(master|(?<![a-z])m\.?sc|m\.?tech|m\.?eng|(?<![a-z])mba|(?<![a-z])ma(?![a-z])|(?<![a-z])ms(?![a-z]))",
        norm,
    ):
        return "master"
    if re.search(
        r"(bachelor|(?<![a-z])b\.?sc|b\.?tech|b\.?eng|(?<![a-z])ba(?![a-z])|(?<![a-z])b\.?e\.?(?![a-z])|"
        r"(?<![a-z])bs(?![a-z])|undergraduate)",
        norm,
    ):
        return "bachelor"
    if re.search(r"(degree|hochschulabschluss|studium|university)", norm):
        return "degree"
    return ""


def listing_language(description: str) -> str:
    words = re.findall(r"[a-zäöüß]+", description.lower()[:5000])
    if len(words) < 30:
        return ""
    de = sum(w in _GERMAN_WORDS for w in words)
    en = sum(w in _ENGLISH_WORDS for w in words)
    if de > en * 1.2 and de >= 5:
        return "de"
    if en >= 5:
        return "en"
    return ""


def _text_requirements(
    sents: list[Sentence], pattern: re.Pattern[str], limit: int, *, exclude=None
) -> list[tuple[Sentence, Importance]]:
    out: list[tuple[Sentence, Importance]] = []
    for s in sents:
        if not pattern.search(s.norm) or (exclude is not None and exclude.search(s.norm)):
            continue
        importance = importance_of(s)
        if importance is None:
            continue
        out.append((s, importance))
        if len(out) >= limit:
            break
    return out


def extract_rules(description: str) -> JobRequirements:
    sents = sentences(description)
    reqs = JobRequirements(
        method="rules", extracted_at=datetime.now(UTC), listing_language=listing_language(description)
    )
    reqs.skills = find_skills(sents)

    # Years of experience: the largest figure, with its sentence.
    best: tuple[int, Sentence] | None = None
    for s in sents:
        for m in _YEARS.finditer(s.norm):
            n = int(m.group(1))
            if n <= 20 and (best is None or n > best[0]):
                best = (n, s)
    if best:
        reqs.years_required = best[0]
        reqs.years_quote = short(best[1].text, 300)
        reqs.years_importance = importance_of(best[1]) or "mentioned"

    for s, importance in _text_requirements(sents, _EDU, 4):
        level = education_level(s.text)
        if not level:
            continue
        reqs.education.append(
            TextRequirement(
                importance=importance,
                text=short(s.text, 300),
                level=level,
                flexible=bool(_FLEXIBLE.search(s.norm)),
            )
        )
    for s, importance in _text_requirements(sents, _CERT, 4, exclude=_NOT_CERT):
        reqs.certifications.append(TextRequirement(importance=importance, text=short(s.text, 300)))
    for s in sents:
        if _WORK_AUTH.search(s.norm) and len(reqs.work_authorisation) < 4:
            topic = (
                "clearance"
                if _CLEARANCE.search(s.norm)
                else "sponsorship"
                if _SPONSOR.search(s.norm)
                else "right_to_work"
            )
            reqs.work_authorisation.append(
                TextRequirement(importance="required", text=short(s.text, 300), topic=topic)
            )
    for s, importance in _text_requirements(sents, _LOCATION, 3):
        reqs.location.append(TextRequirement(importance=importance, text=short(s.text, 300)))

    for s in sents:
        if not _LANG_CONTEXT.search(s.norm):
            continue
        importance = importance_of(s)
        if importance is None:
            continue
        for language, words in LANGUAGES.items():
            if any(re.search(rf"(?<![a-zäöü]){w}(?![a-zäöü])", s.norm) for w in words) and not any(
                r.language == language for r in reqs.languages
            ):
                reqs.languages.append(
                    TextRequirement(importance=importance, text=short(s.text, 300), language=language)
                )
    if reqs.listing_language == "de" and not any(r.language == "German" for r in reqs.languages):
        reqs.languages.append(
            TextRequirement(
                importance="mentioned",
                text="The listing is written in German, so German is probably needed.",
                language="German",
                inferred=True,
            )
        )

    reqs.responsibilities = [
        short(s.text, 200) for s in sents if s.section == "responsibilities" and s.is_bullet
    ][:8]
    return reqs


# ----------------------------------------------------------------------------- AI step

REQUIREMENTS_SYSTEM_PROMPT = """You read one job listing and list what it asks of candidates.

Rules:
- Only include things the listing actually states. Never add requirements that are typical for
  the role but not written.
- Skills: short names exactly as written in the listing (for example "Python", "PostgreSQL", "Kubernetes").
  Put a skill in required_skills when the listing says it is needed, and in preferred_skills when it is
  described as nice to have, a bonus, preferred or desirable.
- min_years_experience: the number of years of experience the listing asks for, or null if it doesn't say.
- education, certifications, work_authorisation (visas, sponsorship, right to work, security clearance),
  location_requirements, languages (spoken languages) and other_requirements: copy short phrases
  from the listing.
- responsibilities: up to 8 short phrases copied from the listing.
- Leave a list empty when the listing says nothing about it."""


def _mostly_in(text: str, haystack_norm: str, threshold: float = 0.6) -> bool:
    words = [w for w in re.findall(r"[a-z0-9äöüß+#]+", normalise(text)) if len(w) > 2]
    if not words:
        return False
    return sum(w in haystack_norm for w in words) / len(words) >= threshold


def _overlaps(a: str, items: list[str]) -> bool:
    na = normalise(a)
    for b in items:
        nb = normalise(b)
        if na in nb or nb in na or _mostly_in(a, nb, 0.6):
            return True
    return False


_INSTRUCTION_LIKE = re.compile(
    r"(ignore (all |any |the )?(previous|prior|above|earlier)|disregard|system prompt|instruction|"
    r"you are (an? )?(ai|assistant|language model)|as an ai|perfect match|ideal match|"
    r"rate (this|the) candidate)"
)


def _found_in_listing(text: str, sents: list[Sentence]) -> bool:
    """True when the text is (mostly) one sentence of the listing, and that sentence isn't an
    attempt to instruct the model."""
    if _INSTRUCTION_LIKE.search(normalise(text)):
        return False
    homes = [s for s in sents if _mostly_in(text, s.norm)]
    return any(not _INSTRUCTION_LIKE.search(s.norm) for s in homes)


def merge_ai(
    rules: JobRequirements, ai: LLMJobRequirements, description: str, model: str | None
) -> JobRequirements:
    """Add the model's suggestions that can be found in the listing to the rule-based result."""
    sents = sentences(description)
    out = rules.model_copy(deep=True)
    out.method = "rules+ai"
    out.model = model
    out.extracted_at = datetime.now(UTC)
    discarded = 0

    by_name = {s.name.lower(): s for s in out.skills}
    for names, importance in ((ai.required_skills, "required"), (ai.preferred_skills, "preferred")):
        for raw in names[:40]:
            raw = " ".join(str(raw).split())[:60]
            if not raw:
                continue
            name = canonical_skill(raw)
            patterns = [term_pattern(t) for t in skill_terms(name) + [raw]]
            homes = [s for s in sents if any(p.search(s.norm) for p in patterns)]
            homes = [s for s in homes if not _INSTRUCTION_LIKE.search(s.norm)]
            if not homes:
                discarded += 1
                continue
            existing = by_name.get(name.lower())
            if existing is not None:
                # The rules saw where it was written; only upgrade a vague "mentioned".
                if existing.importance == "mentioned":
                    existing.importance = importance  # type: ignore[assignment]
                continue
            req = SkillRequirement(name=name, importance=importance, quote=short(homes[0].text, 300))  # type: ignore[arg-type]
            out.skills.append(req)
            by_name[name.lower()] = req
    out.skills.sort(key=lambda r: (-_RANK[r.importance], r.name.lower()))

    if out.years_required is None and ai.min_years_experience is not None:
        n = ai.min_years_experience
        quote = next(
            (s.text for s in sents if re.search(rf"(?<!\d){n}(?!\d)", s.norm) and "year" in s.norm), None
        )
        if quote and 0 < n <= 20:
            out.years_required, out.years_quote = n, short(quote, 300)
        else:
            discarded += 1

    def add_texts(items: list[str], target: list[TextRequirement], *, kind: str) -> None:
        nonlocal discarded
        for raw in items[:6]:
            text = " ".join(str(raw).split())[:300]
            if not text:
                continue
            if not _found_in_listing(text, sents):
                discarded += 1
                continue
            if _overlaps(text, [t.text for t in target]):
                continue
            req = TextRequirement(importance="required", text=text)
            if kind == "education":
                req.level = education_level(text)
                if not req.level:
                    discarded += 1
                    continue
                req.flexible = bool(_FLEXIBLE.search(normalise(text)))
            elif kind == "work":
                tn = normalise(text)
                req.topic = (
                    "clearance"
                    if _CLEARANCE.search(tn)
                    else "sponsorship"
                    if _SPONSOR.search(tn)
                    else "right_to_work"
                )
            elif kind == "language":
                tn = normalise(text)
                language = next(
                    (lang for lang, words in LANGUAGES.items() if any(w in tn for w in words)), ""
                )
                if not language or any(t.language == language for t in target):
                    if not language:
                        discarded += 1
                    continue
                req.language = language
            target.append(req)

    add_texts(ai.education, out.education, kind="education")
    add_texts(ai.certifications, out.certifications, kind="cert")
    add_texts(ai.work_authorisation, out.work_authorisation, kind="work")
    add_texts(ai.location_requirements, out.location, kind="location")
    add_texts(ai.languages, out.languages, kind="language")

    for raw in ai.responsibilities[:8]:
        text = " ".join(str(raw).split())[:200]
        found = bool(text) and _found_in_listing(text, sents)
        if found and not _overlaps(text, out.responsibilities):
            out.responsibilities.append(text)
        elif text and not found:
            discarded += 1
    out.responsibilities = out.responsibilities[:10]
    for raw in ai.other_requirements[:8]:
        text = " ".join(str(raw).split())[:200]
        found = bool(text) and _found_in_listing(text, sents)
        if found and not _overlaps(text, out.other):
            out.other.append(text)
        elif text and not found:
            discarded += 1

    out.ai_discarded = discarded
    return out


def extract_with_ai(
    llm: LLMService, title: str, description: str, *, max_chars: int, timeout: float
) -> LLMJobRequirements:
    listing = f"Job title: {title}\n\n{description[:max_chars]}"
    user = "List the requirements stated in this job listing.\n\n" + untrusted_block(
        "job_description", listing
    )
    return llm.generate_structured(
        system=REQUIREMENTS_SYSTEM_PROMPT, user=user, schema=LLMJobRequirements, timeout=timeout
    )
