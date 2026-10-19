"""Tailoring a resume to one job — truthfully.

Steps (each produces a reviewable *change*, never a silent edit):

1. **Relevance** — the job's skills (from the requirements and the match) are weighted
   (required 3, preferred/mentioned 1) and every experience entry, project and bullet is
   scored by which of them it actually shows.
2. **Emphasis** — skills the job asks for move to the front of their group, groups and
   projects are reordered by relevance, the most relevant bullet of each entry moves first,
   and sections are reordered (projects before experience when they show more of the job's
   skills; education earlier for graduate roles). Experience stays in date order and dates
   never change.
3. **Wording** — the local model rewrites bullets of relevant entries for clarity and may
   bring forward skills *that the same entry already shows*. A short summary is drafted from
   your profile facts. Every suggestion goes through ``claim_validator``; anything adding a
   number, skill, name, leadership claim or degree not in your resume is blocked.
4. **Omissions** — skills in your profile that aren't in your resume and that you haven't
   confirmed are left out, with the reason.

``assemble`` builds the final document from the profile snapshot and the accepted changes.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field

from app.schemas.candidate import CandidateProfileData
from app.schemas.match import MatchOut
from app.schemas.tailoring import (
    DEFAULT_SECTION_ORDER,
    Change,
    DocEntry,
    DocSection,
    LLMBulletRewrite,
    LLMSummary,
    Omission,
    ResumeDocument,
    SkillGroup,
)
from app.services.claim_validator import SkillVocabulary, check_bullet, check_summary
from app.services.job_normalizer import EARLY_CAREER_LEVELS
from app.services.job_requirements import education_level
from app.services.llm_service import (
    LLMError,
    LLMService,
    LLMTimeoutError,
    ModelNotConfiguredError,
    ModelNotFoundError,
    OllamaUnavailableError,
)
from app.services.matching import EDU_RANK
from app.services.profile_extractor import canonical_skill, skill_terms
from app.utils.text_processing import ResumeLines, normalise, term_pattern

logger = logging.getLogger("careerpilot.tailoring")

IMPORTANCE_WEIGHT = {"required": 3, "preferred": 1, "mentioned": 1}
MAX_BULLETS_TO_REWRITE = 24
_STOP = (OllamaUnavailableError, ModelNotConfiguredError, ModelNotFoundError, LLMTimeoutError)

CATEGORY_LABELS = {
    "programming_language": "Languages",
    "framework": "Frameworks and libraries",
    "ml_ai": "AI and machine learning",
    "data": "Data",
    "cloud_devops": "Cloud and DevOps",
    "database": "Databases",
    "tool": "Tools and practices",
    "soft": "Professional skills",
    "other": "Other",
}
SECTION_HEADINGS = {
    "summary": "Summary",
    "skills": "Skills",
    "experience": "Experience",
    "projects": "Projects",
    "education": "Education",
    "certifications": "Certifications",
    "achievements": "Achievements",
    "languages": "Languages",
}
_RESUME_HEADING_TO_KEY = {v: k for k, v in SECTION_HEADINGS.items()}


# ----------------------------------------------------------------------------- job keywords


@dataclass
class JobKeyword:
    name: str
    weight: int
    importance: str
    quote: str
    patterns: list[re.Pattern[str]]


def job_keywords(match: MatchOut) -> list[JobKeyword]:
    """The job's skills that you have evidence for (directly or through a related skill),
    plus the rest — all with weights. Related skills you have (PostgreSQL for SQL) count too."""
    out: dict[str, JobKeyword] = {}
    for s in match.skills:
        weight = IMPORTANCE_WEIGHT[s.importance]
        for name in [s.name] + ([s.via] if s.via else []):
            key = canonical_skill(name).lower()
            if key in out and out[key].weight >= weight:
                continue
            out[key] = JobKeyword(
                name=canonical_skill(name),
                weight=weight,
                importance=s.importance,
                quote=s.listing_quote,
                patterns=[term_pattern(t) for t in skill_terms(name) if t.strip()],
            )
    return list(out.values())


def keywords_in(text: str, keywords: list[JobKeyword]) -> list[JobKeyword]:
    norm = normalise(text)
    return [k for k in keywords if any(p.search(norm) for p in k.patterns)]


def relevance(text: str, keywords: list[JobKeyword]) -> int:
    return sum(k.weight for k in keywords_in(text, keywords))


def _names(items: list[JobKeyword], limit: int = 4) -> str:
    names = [k.name for k in sorted(items, key=lambda k: -k.weight)][:limit]
    if not names:
        return ""
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def _requirement(items: list[JobKeyword]) -> str:
    if not items:
        return ""
    top = max(items, key=lambda k: k.weight)
    label = {"required": "Required", "preferred": "Preferred", "mentioned": "Mentioned"}[top.importance]
    others = [k.name for k in items if k is not top]
    text = f"{label}: {top.name}"
    if others:
        text += f" (also {', '.join(others[:3])})"
    if top.quote:
        text += f" — “{top.quote}”"
    return text


# ----------------------------------------------------------------------------- building blocks


def included_skills(profile: CandidateProfileData) -> tuple[list, list[Omission]]:
    keep, omitted = [], []
    for s in profile.skills:
        if s.verified or s.user_confirmed:
            keep.append(s)
        else:
            omitted.append(
                Omission(
                    item=s.name, reason="Not found in your resume and not confirmed by you in your profile."
                )
            )
    return keep, omitted


def original_groups(profile: CandidateProfileData) -> list[SkillGroup]:
    skills, _ = included_skills(profile)
    groups: dict[str, list[str]] = {}
    for s in skills:
        groups.setdefault(s.category, []).append(s.name)
    return [SkillGroup(label=CATEGORY_LABELS.get(c, "Other"), skills=names) for c, names in groups.items()]


def tailored_groups(groups: list[SkillGroup], keywords: list[JobKeyword]) -> list[SkillGroup]:
    weight = {k.name.lower(): k.weight for k in keywords}

    def w(name: str) -> int:
        return weight.get(canonical_skill(name).lower(), 0)

    out = []
    for g in groups:
        ordered = sorted(g.skills, key=lambda n: -w(n))  # stable: keeps original order among equals
        out.append(SkillGroup(label=g.label, skills=ordered))
    return sorted(out, key=lambda g: -sum(w(n) for n in g.skills))


def _entry_text(entry) -> str:
    parts = [getattr(entry, a, "") for a in ("job_title", "employer", "name", "description")]
    parts += list(getattr(entry, "technologies", []) or [])
    parts += list(entry.highlights)
    return "\n".join(p for p in parts if p)


def _entry_label(kind: str, entry) -> str:
    if kind == "experience":
        return ", ".join(p for p in (entry.job_title, entry.employer) if p) or "Experience entry"
    return entry.name or "Project"


def master_section_order(profile: CandidateProfileData, resume_text: str | None) -> list[str]:
    present = [k for k in DEFAULT_SECTION_ORDER if _has_section(profile, k)]
    if resume_text:
        seen: list[str] = []
        for section in ResumeLines.from_text(resume_text).sections:
            key = _RESUME_HEADING_TO_KEY.get(section)
            if key and key not in seen:
                seen.append(key)
        ordered = [k for k in seen if k in present]
        rest = [k for k in present if k not in ordered]
        # Keep the summary on top even if the resume had it later.
        out = ordered + rest
        if "summary" in out:
            out.remove("summary")
            out.insert(0, "summary")
        return out
    return present


def _has_section(profile: CandidateProfileData, key: str, summary_override: str | None = None) -> bool:
    if key == "summary":
        return bool(summary_override or profile.summary)
    if key == "skills":
        return bool(included_skills(profile)[0])
    if key == "languages":
        return bool(profile.languages)
    return bool(getattr(profile, key))


# ----------------------------------------------------------------------------- planning


@dataclass
class TailoringPlan:
    changes: list[Change] = field(default_factory=list)
    omissions: list[Omission] = field(default_factory=list)
    model: str | None = None
    generation: str = "complete"
    notes: list[str] = field(default_factory=list)


def plan_changes(
    profile: CandidateProfileData,
    resume_text: str | None,
    match: MatchOut,
    *,
    job_title: str,
    company: str,
    job_level: str,
    llm: LLMService | None,
    timeout: float,
) -> TailoringPlan:
    keywords = job_keywords(match)
    relevant = [k for k in keywords if k.weight]
    plan = TailoringPlan()
    _, plan.omissions = included_skills(profile)
    counter = iter(range(1, 10_000))

    def new_id(prefix: str) -> str:
        return f"{prefix}-{next(counter)}"

    # -- skills order
    original = original_groups(profile)
    proposed = tailored_groups(original, relevant)
    if [g.model_dump() for g in original] != [g.model_dump() for g in proposed]:
        listed = [
            k
            for k in relevant
            if any(canonical_skill(n).lower() == k.name.lower() for g in original for n in g.skills)
        ]
        plan.changes.append(
            Change(
                id=new_id("skills"),
                kind="skills_order",
                section="Skills",
                original_order=[g.model_dump() for g in original],
                proposed_order=[g.model_dump() for g in proposed],
                original=_groups_text(original),
                proposed=_groups_text(proposed),
                reason=f"Puts the skills this job asks for first ({_names(listed, 6)}).",
                requirement=_requirement(listed),
                evidence="Every skill listed is in your resume or confirmed by you in your profile.",
            )
        )

    # -- projects order
    if len(profile.projects) > 1:
        scores = [relevance(_entry_text(p), relevant) for p in profile.projects]
        order = sorted(range(len(profile.projects)), key=lambda i: -scores[i])
        if order != list(range(len(profile.projects))):
            top = profile.projects[order[0]]
            shown = keywords_in(_entry_text(top), relevant)
            plan.changes.append(
                Change(
                    id=new_id("projects"),
                    kind="projects_order",
                    section="Projects",
                    original_order=list(range(len(profile.projects))),
                    proposed_order=order,
                    original=" → ".join(p.name or "Project" for p in profile.projects),
                    proposed=" → ".join(profile.projects[i].name or "Project" for i in order),
                    reason=f"Moves “{top.name}” to the top because it shows {_names(shown)}.",
                    requirement=_requirement(shown),
                    evidence=_entry_evidence(top),
                )
            )

    # -- bullet order inside each entry
    for kind in ("experience", "projects"):
        for i, entry in enumerate(getattr(profile, kind)):
            if len(entry.highlights) < 2:
                continue
            scores = [relevance(b, relevant) for b in entry.highlights]
            order = sorted(range(len(entry.highlights)), key=lambda j: -scores[j])
            if order != list(range(len(entry.highlights))):
                shown = keywords_in(entry.highlights[order[0]], relevant)
                plan.changes.append(
                    Change(
                        id=new_id("order"),
                        kind="bullet_order",
                        section=f"{SECTION_HEADINGS[kind]} · {_entry_label(kind, entry)}",
                        target=[kind, i],
                        original_order=list(range(len(entry.highlights))),
                        proposed_order=order,
                        original="\n".join(entry.highlights),
                        proposed="\n".join(entry.highlights[j] for j in order),
                        reason=f"Puts the point that shows {_names(shown)} first.",
                        requirement=_requirement(shown),
                        evidence=entry.highlights[order[0]],
                    )
                )

    # -- section order
    master = master_section_order(profile, resume_text)
    tailored = _tailored_section_order(profile, master, relevant, job_level)
    if tailored != master:
        plan.changes.append(
            Change(
                id=new_id("sections"),
                kind="section_order",
                section="Section order",
                original_order=master,
                proposed_order=tailored,
                original=" → ".join(SECTION_HEADINGS[k] for k in master),
                proposed=" → ".join(SECTION_HEADINGS[k] for k in tailored),
                reason=_section_reason(profile, relevant, job_level, tailored),
            )
        )

    # -- wording (local model)
    if llm is None:
        plan.generation = "partial"
        plan.notes.append("Wording wasn't changed: tailoring was run without the local model.")
        return plan
    plan.model = llm.model
    vocab = SkillVocabulary.build(
        [s.name for s in profile.skills]
        + [k.name for k in keywords]
        + [t for e in profile.experience for t in e.technologies]
        + [t for p in profile.projects for t in p.technologies]
    )
    try:
        _rewrite_bullets(plan, profile, relevant, vocab, llm, job_title, timeout, new_id)
        _rewrite_summary(
            plan, profile, resume_text, relevant, vocab, llm, job_title, company, timeout, new_id
        )
    except _STOP as exc:
        plan.generation = "partial"
        plan.notes.append(f"Wording was only partly improved: {exc.message}")
        logger.info("tailoring_stopped code=%s", exc.code)
    return plan


def _groups_text(groups: list[SkillGroup]) -> str:
    return "\n".join(f"{g.label}: {', '.join(g.skills)}" for g in groups)


def _entry_evidence(entry) -> str:
    techs = getattr(entry, "technologies", []) or []
    head = f"Technologies: {', '.join(techs)}" if techs else ""
    first = entry.highlights[0] if entry.highlights else getattr(entry, "description", "")
    return "\n".join(p for p in (head, first) if p)


def _tailored_section_order(profile, master: list[str], keywords, job_level: str) -> list[str]:
    exp_score = sum(relevance(_entry_text(e), keywords) for e in profile.experience)
    proj_score = sum(relevance(_entry_text(p), keywords) for p in profile.projects)
    early = job_level in EARLY_CAREER_LEVELS
    order = [k for k in ("summary", "skills") if k in master]
    body = [k for k in ("experience", "projects") if k in master]
    if len(body) == 2 and proj_score > exp_score * 1.2:
        body = ["projects", "experience"]
    if early and "education" in master:
        order.append("education")
    order += body
    order += [k for k in master if k not in order]
    return order


def _section_reason(profile, keywords, job_level: str, tailored: list[str]) -> str:
    parts = []
    both = {"projects", "experience"} <= set(tailored)
    if both and tailored.index("projects") < tailored.index("experience"):
        parts.append(
            "your projects show more of this job's skills than your work experience, so they come first"
        )
    if job_level in EARLY_CAREER_LEVELS and "education" in tailored:
        parts.append("for an early-career role your education goes near the top")
    if not parts:
        parts.append("the summary and skills come first so the most relevant information is seen early")
    text = "; ".join(parts)
    return text[0].upper() + text[1:] + "."


# ----------------------------------------------------------------------------- model steps

BULLET_SYSTEM_PROMPT = """You improve the wording of resume bullet points for one job application.

Rules:
- Keep every fact exactly as in the original bullet. Never add tools, technologies, numbers, percentages,
  team sizes, durations, results, employers or responsibilities that the original bullet doesn't state.
- You may mention a skill from "Skills this entry already shows" if it fits naturally; mention no other skill.
- Don't claim leadership or ownership ("led", "managed", "owned") unless the original says so.
- Start with a clear past-tense action verb when the bullet describes past work. One sentence, under 30 words.
- If a bullet is already clear, return it unchanged.
- Return every bullet, with its original index."""

SUMMARY_SYSTEM_PROMPT = """You write a short professional summary for the top of a resume,
for one job application.

Rules:
- Use only the facts given. Never add skills, employers, numbers, years of experience, achievements or
  qualifications that aren't listed.
- 2 or 3 sentences, at most 60 words. No "I", "me" or "my".
- Plain, specific language; no clichés such as "passionate", "results-driven" or "team player"."""


def _rewrite_bullets(plan, profile, keywords, vocab, llm, job_title, timeout, new_id) -> None:
    budget = MAX_BULLETS_TO_REWRITE
    entries = [("experience", i, e) for i, e in enumerate(profile.experience)] + [
        ("projects", i, p) for i, p in enumerate(profile.projects)
    ]
    for kind, i, entry in entries:
        if not entry.highlights or budget <= 0:
            continue
        text = _entry_text(entry)
        shown = keywords_in(text, keywords)
        if not shown:
            continue  # nothing in this entry is relevant to the job; leave it as written
        bullets = entry.highlights[:budget]
        budget -= len(bullets)
        evidence = "\n".join(
            p
            for p in (
                getattr(entry, "job_title", ""),
                getattr(entry, "employer", ""),
                getattr(entry, "name", ""),
                getattr(entry, "description", ""),
                ", ".join(getattr(entry, "technologies", []) or []),
                *entry.highlights,
            )
            if p
        )
        listed = "\n".join(f"{j}. {b}" for j, b in enumerate(bullets))
        user = (
            f"Target role: {job_title}\n"
            f"Resume entry: {_entry_label(kind, entry)}\n"
            f"Skills this entry already shows: {', '.join(k.name for k in shown)}\n\n"
            f"Bullets:\n{listed}"
        )
        try:
            result = llm.generate_structured(
                system=BULLET_SYSTEM_PROMPT, user=user, schema=LLMBulletRewrite, timeout=timeout
            )
        except _STOP:
            raise
        except LLMError as exc:
            plan.notes.append(f"Couldn't improve the wording for {_entry_label(kind, entry)}: {exc.message}")
            continue
        suggestions = {
            b.index: " ".join(b.text.split()) for b in result.bullets if 0 <= b.index < len(bullets)
        }
        for j, original in enumerate(bullets):
            proposed = suggestions.get(j, "").strip().lstrip("•-* ").strip()
            if not proposed or _same(proposed, original):
                continue
            check = check_bullet(proposed, original, evidence, vocab)
            shown_names = {k.name for k in shown}
            in_new = [k for k in keywords_in(proposed, keywords) if k.name in shown_names]
            in_old = keywords_in(original, keywords)
            brought = [k for k in in_new if k not in in_old]
            if check.problems:
                reason = (
                    "Suggested by your local model, but blocked: it claims something this entry doesn't show."
                )
            elif brought:
                reason = f"Brings out {_names(brought)}, which the job asks for and this entry already shows."
            elif in_new:
                reason = f"Clearer wording that keeps {_names(in_new)} prominent."
            else:
                reason = "Clearer, more direct wording."
            listed = [k for k in brought if not _mentions(original, k)]
            plan.changes.append(
                Change(
                    id=new_id("bullet"),
                    kind="bullet",
                    section=f"{SECTION_HEADINGS[kind]} · {_entry_label(kind, entry)}",
                    target=[kind, i, j],
                    original=original,
                    proposed=proposed,
                    reason=reason,
                    requirement=_requirement(in_new),
                    evidence=original
                    + (f"\nListed for this entry: {', '.join(k.name for k in listed)}" if listed else ""),
                    accepted=check.ok,
                    problems=check.problems,
                    warnings=check.warnings,
                )
            )


def _mentions(text: str, keyword: JobKeyword) -> bool:
    norm = normalise(text)
    return any(p.search(norm) for p in keyword.patterns)


def _same(a: str, b: str) -> bool:
    simplify = lambda s: re.sub(r"[^a-z0-9]+", " ", s.lower()).strip()  # noqa: E731
    return simplify(a) == simplify(b)


def _rewrite_summary(
    plan, profile, resume_text, keywords, vocab, llm, job_title, company, timeout, new_id
) -> None:
    skills, _ = included_skills(profile)
    candidate_skills = {canonical_skill(s.name) for s in skills}
    relevant_skills = [
        k.name for k in sorted(keywords, key=lambda k: -k.weight) if k.name in candidate_skills
    ][:8]
    other_skills = [s.name for s in skills if s.verified and s.name not in relevant_skills][:6]
    edu_rank, edu_lines = 0, []
    for e in profile.education:
        label = " ".join(p for p in (e.qualification, e.field_of_study and f"in {e.field_of_study}") if p)
        if label:
            edu_lines.append(f"{label}{f', {e.institution}' if e.institution else ''}")
        edu_rank = max(edu_rank, EDU_RANK.get(education_level(f"{e.qualification} {e.field_of_study}"), 0))
    facts = [
        f"Current headline: {profile.headline}" if profile.headline else "",
        f"Current summary: {profile.summary}" if profile.summary else "",
        "Education: " + "; ".join(edu_lines) if edu_lines else "",
        "Experience: "
        + "; ".join(", ".join(p for p in (e.job_title, e.employer) if p) for e in profile.experience)
        if profile.experience
        else "",
        "Projects: " + "; ".join(p.name for p in profile.projects if p.name) if profile.projects else "",
        f"Skills relevant to this job: {', '.join(relevant_skills)}" if relevant_skills else "",
        f"Other skills: {', '.join(other_skills)}" if other_skills else "",
    ]
    user = (
        f"Target role: {job_title}{f' at {company}' if company else ''}\n\nFacts about the candidate:\n"
        + "\n".join(f"- {f}" for f in facts if f)
    )
    try:
        result = llm.generate_structured(
            system=SUMMARY_SYSTEM_PROMPT, user=user, schema=LLMSummary, timeout=timeout
        )
    except _STOP:
        raise
    except LLMError as exc:
        plan.notes.append(f"Couldn't draft a summary: {exc.message}")
        return
    proposed = " ".join(result.summary.split())
    if not proposed or _same(proposed, profile.summary):
        return
    source = "\n".join([resume_text or "", profile.summary, profile.headline, *edu_lines])
    names = (
        [company, job_title]
        + [e.employer for e in profile.experience]
        + [e.institution for e in profile.education]
    )
    check = check_summary(proposed, source, vocab, candidate_skills, names, edu_rank)
    shown = keywords_in(proposed, keywords)
    plan.changes.append(
        Change(
            id=new_id("summary"),
            kind="summary",
            section="Summary",
            original=profile.summary,
            proposed=proposed,
            reason=(
                f"A summary aimed at this role that leads with {_names(shown)}."
                if shown
                else "A summary aimed at this role."
            )
            + ("" if profile.summary else " Your resume didn't have a summary."),
            requirement=_requirement(shown),
            evidence="Uses only your profile: " + "; ".join(f for f in facts if f)[:400],
            accepted=check.ok,
            problems=check.problems,
            warnings=check.warnings,
        )
    )


# ----------------------------------------------------------------------------- assembling


def active_changes(changes: list[Change]) -> list[Change]:
    return [c for c in changes if c.accepted and not c.problems]


def assemble(
    profile: CandidateProfileData, changes: list[Change], master_order: list[str], *, apply: bool = True
) -> ResumeDocument:
    """Build the document from the profile snapshot, applying accepted changes (or none)."""
    active = active_changes(changes) if apply else []
    by_kind: dict[str, list[Change]] = {}
    for c in active:
        by_kind.setdefault(c.kind, []).append(c)

    summary = profile.summary
    for c in by_kind.get("summary", []):
        summary = c.proposed

    bullets = {("experience", i): list(e.highlights) for i, e in enumerate(profile.experience)} | {
        ("projects", i): list(p.highlights) for i, p in enumerate(profile.projects)
    }
    for c in by_kind.get("bullet", []):
        kind, i, j = c.target
        key = (str(kind), int(i))
        if key in bullets and int(j) < len(bullets[key]):
            bullets[key][int(j)] = c.proposed
    for c in by_kind.get("bullet_order", []):
        kind, i = c.target
        key = (str(kind), int(i))
        if key in bullets and sorted(c.proposed_order) == list(range(len(bullets[key]))):
            bullets[key] = [bullets[key][j] for j in c.proposed_order]

    project_order = list(range(len(profile.projects)))
    for c in by_kind.get("projects_order", []):
        if sorted(c.proposed_order) == project_order:
            project_order = list(c.proposed_order)

    groups = original_groups(profile)
    for c in by_kind.get("skills_order", []):
        groups = [SkillGroup.model_validate(g) for g in c.proposed_order]

    section_order = list(master_order)
    if summary and "summary" not in section_order:
        section_order.insert(0, "summary")
    for c in by_kind.get("section_order", []):
        section_order = [k for k in c.proposed_order if k in SECTION_HEADINGS]
        if summary and "summary" not in section_order:
            section_order.insert(0, "summary")

    contact = profile.contact
    doc = ResumeDocument(
        name=profile.full_name or "Your name",
        headline=profile.headline,
        contact=[
            v
            for v in (
                contact.location,
                contact.email,
                contact.phone,
                contact.linkedin,
                contact.github,
                contact.website,
            )
            if v
        ],
    )
    for key in section_order:
        section = DocSection(key=key, heading=SECTION_HEADINGS[key])
        if key == "summary":
            if not summary:
                continue
            section.text = summary
        elif key == "skills":
            section.groups = [g for g in groups if g.skills]
        elif key == "experience":
            for i, e in enumerate(profile.experience):
                lines = [f"Technologies: {', '.join(e.technologies)}"] if e.technologies else []
                section.entries.append(
                    DocEntry(
                        title=e.job_title or e.employer,
                        subtitle=e.employer if e.job_title else "",
                        dates=_dates(e.start_date, e.end_date),
                        location=e.location,
                        lines=lines,
                        bullets=bullets[("experience", i)],
                    )
                )
        elif key == "projects":
            for i in project_order:
                p = profile.projects[i]
                lines = [
                    ln
                    for ln in (
                        p.description,
                        f"Technologies: {', '.join(p.technologies)}" if p.technologies else "",
                        p.link,
                    )
                    if ln
                ]
                section.entries.append(
                    DocEntry(
                        title=p.name or "Project",
                        dates=_dates(p.start_date, p.end_date),
                        lines=lines,
                        bullets=bullets[("projects", i)],
                    )
                )
        elif key == "education":
            for e in profile.education:
                title = e.qualification
                if e.field_of_study and normalise(e.field_of_study) not in normalise(title):
                    title = f"{title} in {e.field_of_study}" if title else e.field_of_study
                section.entries.append(
                    DocEntry(
                        title=title or e.institution,
                        subtitle=e.institution if title else "",
                        dates=_dates(e.start_date, e.end_date),
                        location=e.location,
                        lines=[f"Grade: {e.grade}"] if e.grade else [],
                        bullets=list(e.highlights),
                    )
                )
        elif key == "certifications":
            section.items = [
                " — ".join(p for p in (c.name, c.issuer) if p) + (f" ({c.date})" if c.date else "")
                for c in profile.certifications
                if c.name
            ]
        elif key == "achievements":
            section.items = list(profile.achievements)
        elif key == "languages":
            section.items = [
                f"{lang.language} ({lang.proficiency})" if lang.proficiency else lang.language
                for lang in profile.languages
                if lang.language
            ]
        if section.text or section.groups or section.entries or section.items:
            doc.sections.append(section)
    return doc


def _dates(start: str, end: str) -> str:
    if start and end:
        return f"{start} – {end}"
    return start or end
