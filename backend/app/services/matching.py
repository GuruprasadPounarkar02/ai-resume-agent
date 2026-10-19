"""Deterministic, explainable resume-to-job matching.

The score is plain arithmetic over facts that can be shown to the user. No model is
involved and no part of it is random:

    overall = Σ component_score × weight / 100      (default weights 40 / 30 / 20 / 10)

* **Skills** — each skill the listing names is looked up in your profile and resume:
  confirmed (shown in your resume) = 1, partial (you confirmed it yourself, or your resume
  shows a closely related skill) = 0.6 / 0.5, no evidence = 0. Required skills count three
  times as much as preferred or merely mentioned ones. When a listing names very few skills
  (less than the weight of two required ones), the result is pulled towards 50 in proportion,
  so one lucky match can't produce a perfect score.
* **Experience** — how strongly the matched skills are backed by your Experience or
  Projects sections (70%), and your years of work experience against the years asked
  for (30%).
* **Role fit** — the job title against your target roles (half) and the level against
  the levels you want (half).
* **Location** — the job's country / remote region against your countries (60%) and its
  work mode against your work modes (40%).

When a listing gives too little to judge a component (for example it names no skills),
that component gets a neutral 50 and is marked as such. Hard requirements — degree level,
years of experience, right to work, clearance, languages — are reported separately as
eligibility checks and never folded into the number. A missing skill is reported as "no
evidence in your profile", never as something you lack.

The score measures how well your resume lines up with the listing's stated requirements.
It is not a prediction of being hired.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import UTC, date, datetime

from app.schemas.candidate import CandidateProfileData
from app.schemas.match import (
    ComponentScore,
    EligibilityCheck,
    JobRequirements,
    MatchCounts,
    MatchOut,
    MatchWeights,
    SkillMatch,
    SkillRequirement,
)
from app.schemas.settings import JobPreferences
from app.services.job_normalizer import EARLY_CAREER_LEVELS, RoleMatcher
from app.services.job_requirements import custom_skill_patterns, education_level, find_skills, sentences
from app.services.profile_extractor import canonical_skill, skill_terms
from app.utils.text_processing import ResumeLines, normalise

SCORING_VERSION = "1"

IMPORTANCE_WEIGHT = {"required": 3, "preferred": 1, "mentioned": 1}
CREDIT = {"confirmed": 1.0, "partial_user": 0.6, "partial_related": 0.5, "no_evidence": 0.0}
SECTION_STRENGTH = {"Experience": 1.0, "Projects": 0.8}
# Total importance weight (e.g. two required skills) at which a skills result is fully trusted.
FULL_EVIDENCE_WEIGHT = 6
OTHER_SECTION_STRENGTH = 0.4
USER_ONLY_STRENGTH = 0.2

# A skill on the left proves the general skill on the right.
IMPLIES: dict[str, tuple[str, ...]] = {
    "PostgreSQL": ("SQL",),
    "MySQL": ("SQL",),
    "SQLite": ("SQL",),
    "PyTorch": ("Machine Learning", "Deep Learning"),
    "TensorFlow": ("Machine Learning", "Deep Learning"),
    "Keras": ("Machine Learning", "Deep Learning"),
    "CNN": ("Deep Learning",),
    "LSTM": ("Deep Learning",),
    "scikit-learn": ("Machine Learning",),
    "XGBoost": ("Machine Learning",),
    "Deep Learning": ("Machine Learning",),
    "LangChain": ("LLMs", "Generative AI"),
    "LlamaIndex": ("LLMs", "Generative AI"),
    "LangGraph": ("LLMs", "Generative AI"),
    "RAG": ("LLMs", "Generative AI"),
    "OpenAI API": ("LLMs", "Generative AI"),
    "Ollama": ("LLMs", "Generative AI"),
    "LLMs": ("Generative AI",),
    "GitHub": ("Git",),
    "GitLab": ("Git",),
    "GitHub Actions": ("CI/CD",),
    "Jenkins": ("CI/CD",),
    "Next.js": ("React",),
    "TypeScript": ("JavaScript",),
    "Express.js": ("Node.js",),
    "PySpark": ("ETL",),
    "Apache Airflow": ("ETL",),
    "dbt": ("ETL",),
}

# Skills in the same group are related: knowing one is useful evidence for another.
RELATED_GROUPS: list[tuple[str, ...]] = [
    ("PostgreSQL", "MySQL", "SQLite", "SQL"),
    ("MongoDB", "DynamoDB", "Redis", "Firebase", "Supabase"),
    ("AWS", "Azure", "Google Cloud"),
    ("PyTorch", "TensorFlow", "Keras"),
    (
        "LangChain",
        "LlamaIndex",
        "LangGraph",
        "Hugging Face",
        "OpenAI API",
        "Ollama",
        "LLMs",
        "RAG",
        "Generative AI",
        "Prompt Engineering",
    ),
    ("FAISS", "ChromaDB", "Pinecone"),
    ("React", "Vue.js", "Angular", "Next.js"),
    ("Django", "Flask", "FastAPI"),
    ("Node.js", "Express.js"),
    ("CI/CD", "GitHub Actions", "Jenkins"),
    ("Docker", "Kubernetes"),
    ("Tableau", "Power BI"),
    ("Matplotlib", "Seaborn", "Plotly"),
    ("Pandas", "PySpark", "Databricks", "Snowflake", "dbt", "Apache Airflow", "ETL"),
    ("Machine Learning", "Deep Learning", "scikit-learn", "XGBoost"),
    ("NLP", "spaCy", "NLTK", "Hugging Face"),
    ("Computer Vision", "OpenCV", "CNN"),
    ("JavaScript", "TypeScript"),
    ("Java", "Kotlin", "Scala"),
    ("Vercel", "Netlify", "Heroku"),
    ("Git", "GitHub", "GitLab"),
    ("Pytest", "Selenium", "Playwright"),
    ("Agile", "Scrum", "Jira"),
]

PREF_LEVEL_TO_JOB = {
    "graduate": {"graduate"},
    "fresher": {"entry_level", "graduate"},
    "junior": {"junior"},
    "entry_level": {"entry_level"},
    "internship": {"internship"},
}
LEVEL_LABEL = {
    "internship": "Internship",
    "graduate": "Graduate",
    "entry_level": "Entry-level",
    "junior": "Junior",
    "mid": "Mid-level",
    "senior": "Senior",
    "unknown": "not stated",
}
EDU_RANK = {"degree": 2, "bachelor": 2, "master": 3, "phd": 4}
EDU_LABEL = {
    "degree": "a degree",
    "bachelor": "a bachelor's degree",
    "master": "a master's degree",
    "phd": "a PhD",
}


# ----------------------------------------------------------------------------- candidate facts


@dataclass
class CandidateSkill:
    name: str
    in_resume: bool = False
    user_confirmed: bool = False
    sections: set[str] = field(default_factory=set)
    evidence: str | None = None
    evidence_section: str | None = None

    @property
    def strength(self) -> float:
        if not self.in_resume:
            return USER_ONLY_STRENGTH if self.user_confirmed else 0.0
        return max(
            (SECTION_STRENGTH.get(s, OTHER_SECTION_STRENGTH) for s in self.sections),
            default=OTHER_SECTION_STRENGTH,
        )


_SECTION_ORDER = ("Experience", "Projects", "Skills", "Summary", "Certifications", "Education")


def _best_section(sections: set[str]) -> str | None:
    for s in _SECTION_ORDER:
        if s in sections:
            return s
    return next(iter(sorted(sections)), None)


@dataclass
class Candidate:
    profile: CandidateProfileData
    lines: ResumeLines | None
    skills: dict[str, CandidateSkill]
    # Resume-text lookups already done (None = not found), so each skill is searched once.
    _searched: dict[str, CandidateSkill | None] = field(default_factory=dict)

    @classmethod
    def build(cls, profile: CandidateProfileData, resume_text: str | None) -> Candidate:
        lines = ResumeLines.from_text(resume_text) if resume_text else None
        skills: dict[str, CandidateSkill] = {}

        def entry(name: str) -> CandidateSkill:
            key = canonical_skill(name).lower()
            if key not in skills:
                skills[key] = CandidateSkill(name=canonical_skill(name))
            return skills[key]

        for s in profile.skills:
            e = entry(s.name)
            e.user_confirmed = e.user_confirmed or s.user_confirmed
            if s.verified:
                e.in_resume = True
                e.sections.update(s.found_in_sections or ([s.source_section] if s.source_section else []))
                if s.evidence and not e.evidence:
                    e.evidence, e.evidence_section = s.evidence, s.source_section
        for exp in profile.experience:
            for tech in exp.technologies:
                e = entry(tech)
                e.in_resume = e.in_resume or exp.verified
                e.sections.add("Experience")
                if not e.evidence or e.evidence_section != "Experience":
                    where = " at ".join(p for p in (exp.job_title, exp.employer) if p)
                    e.evidence, e.evidence_section = (
                        f"Used as {where}" if where else "Listed in your experience",
                        "Experience",
                    )
        for proj in profile.projects:
            for tech in proj.technologies:
                e = entry(tech)
                e.in_resume = e.in_resume or proj.verified
                e.sections.add("Projects")
                if not e.evidence:
                    e.evidence, e.evidence_section = f"Used in your project “{proj.name}”", "Projects"
        # Make section/evidence consistent with the strongest section.
        for e in skills.values():
            best = _best_section(e.sections)
            if best and e.evidence_section != best and lines is not None:
                hit = next((h for t in skill_terms(e.name) for h in lines.find_all(t) if h[1] == best), None)
                if hit:
                    e.evidence, e.evidence_section = hit
        return cls(profile=profile, lines=lines, skills=skills)

    def lookup(self, name: str) -> CandidateSkill | None:
        """Your evidence for one skill: profile first, then the resume text itself."""
        key = canonical_skill(name).lower()
        found = self.skills.get(key)
        if found and (found.in_resume or found.user_confirmed):
            return found
        if key in self._searched:
            return self._searched[key]
        self._searched[key] = None
        if self.lines is not None:
            hits = [h for t in skill_terms(name) for h in self.lines.find_all(t)]
            if hits:
                sections = {sec for _, sec in hits}
                best = _best_section(sections)
                line = next((ln for ln, sec in hits if sec == best), hits[0][0])
                found = CandidateSkill(
                    name=canonical_skill(name),
                    in_resume=True,
                    sections=sections,
                    evidence=line,
                    evidence_section=best,
                )
                self.skills[key] = found
                self._searched[key] = found
                return found
        return None

    # -- experience in months
    def experience_months(self, today: date | None = None) -> int | None:
        today = today or datetime.now(UTC).date()
        intervals: list[tuple[int, int]] = []
        for exp in self.profile.experience:
            start = _parse_month(exp.start_date, today)
            end = _parse_month(exp.end_date, today, is_end=True) if exp.end_date else None
            if start is None or end is None or end < start:
                continue
            intervals.append((start, end))
        if not intervals:
            return None
        intervals.sort()
        total, (cur_s, cur_e) = 0, intervals[0]
        for s, e in intervals[1:]:
            if s <= cur_e:
                cur_e = max(cur_e, e)
            else:
                total += cur_e - cur_s + 1
                cur_s, cur_e = s, e
        total += cur_e - cur_s + 1
        return total

    def highest_education(self) -> tuple[int, str]:
        best, label = 0, ""
        for edu in self.profile.education:
            level = education_level(f"{edu.qualification} {edu.field_of_study}")
            rank = EDU_RANK.get(level, 0)
            if rank > best:
                best, label = rank, edu.qualification
                field = edu.field_of_study
                if field and normalise(field) not in normalise(edu.qualification):
                    label = f"{label} in {field}" if label else field
        return best, label


_MONTHS = {
    m: i
    for i, m in enumerate(
        ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1
    )
}


def _parse_month(value: str, today: date, *, is_end: bool = False) -> int | None:
    """'Jun 2024', '06/2024', '2024-06', '2024', 'Present' → months since year 0."""
    text = normalise(value or "")
    if not text:
        return None
    if re.search(r"(present|current|now|ongoing|today|date)", text):
        return today.year * 12 + today.month - 1
    m = re.search(r"([a-z]{3})[a-z]*\.?\s+((?:19|20)\d{2})", text)
    if m and m.group(1) in _MONTHS:
        return int(m.group(2)) * 12 + _MONTHS[m.group(1)] - 1
    m = re.search(r"(\d{1,2})[/.-]((?:19|20)\d{2})", text) or None
    if m and 1 <= int(m.group(1)) <= 12:
        return int(m.group(2)) * 12 + int(m.group(1)) - 1
    m = re.search(r"((?:19|20)\d{2})[/.-](\d{1,2})", text)
    if m and 1 <= int(m.group(2)) <= 12:
        return int(m.group(1)) * 12 + int(m.group(2)) - 1
    m = re.search(r"((?:19|20)\d{2})", text)
    if m:
        return int(m.group(1)) * 12 + (11 if is_end else 0)
    return None


def _months_text(months: int) -> str:
    if months < 12:
        return f"about {months} month{'s' if months != 1 else ''}"
    years = months / 12
    return f"about {years:.1f} years".replace(".0 ", " ")


# ----------------------------------------------------------------------------- job facts


@dataclass
class JobFacts:
    id: int
    title: str
    description: str
    experience_level: str
    country: str
    work_mode: str
    remote_scope: str
    description_is_snippet: bool


# ----------------------------------------------------------------------------- matching


def _related(name: str) -> list[str]:
    out: list[str] = []
    for group in RELATED_GROUPS:
        if name in group:
            out.extend(g for g in group if g != name)
    return list(dict.fromkeys(out))


def match_skill(req: SkillRequirement, cand: Candidate) -> SkillMatch:
    name = req.name
    base = {"name": name, "importance": req.importance, "listing_quote": req.quote}
    own = cand.lookup(name)
    if own and own.in_resume:
        where = own.evidence_section or "your resume"
        return SkillMatch(
            **base,
            status="confirmed",
            reason=f"In your resume ({where}).",
            evidence=own.evidence,
            evidence_section=own.evidence_section,
        )
    # A more specific skill you have proves this one (PostgreSQL → SQL).
    for specific, generals in IMPLIES.items():
        if name in generals:
            other = cand.lookup(specific)
            if other and other.in_resume:
                return SkillMatch(
                    **base,
                    status="confirmed",
                    reason=f"Shown by {specific} in your resume.",
                    via=specific,
                    evidence=other.evidence,
                    evidence_section=other.evidence_section,
                )
    if own and own.user_confirmed:
        return SkillMatch(
            **base,
            status="partial",
            reason="You confirmed this skill in your profile, but it isn't in your resume yet.",
        )
    for other_name in _related(name):
        other = cand.lookup(other_name)
        if other and other.in_resume:
            return SkillMatch(
                **base,
                status="partial",
                reason=f"Related: your resume shows {other_name}.",
                via=other_name,
                evidence=other.evidence,
                evidence_section=other.evidence_section,
            )
    return SkillMatch(
        **base,
        status="no_evidence",
        reason="Not found in your profile or resume. That doesn't mean you don't have it.",
    )


def _credit(m: SkillMatch) -> float:
    if m.status == "confirmed":
        return CREDIT["confirmed"]
    if m.status == "partial":
        return CREDIT["partial_related"] if m.via else CREDIT["partial_user"]
    return 0.0


def _strength(m: SkillMatch, cand: Candidate) -> float:
    if m.status == "no_evidence":
        return 0.0
    if m.status == "partial" and not m.via:
        return USER_ONLY_STRENGTH
    source = cand.lookup(m.via or m.name)
    strength = source.strength if source else 0.0
    if m.status == "partial":
        strength *= 0.5
    return strength


def _shrink(score: int, certainty: float) -> int:
    return round(50 + (score - 50) * certainty)


def _pct(part: float, whole: float) -> int:
    return round(100 * part / whole) if whole else 0


def _list(names: list[str], limit: int = 4) -> str:
    if not names:
        return ""
    shown = names[:limit]
    extra = len(names) - len(shown)
    text = ", ".join(shown[:-1]) + (" and " if len(shown) > 1 else "") + shown[-1]
    return text + (f" and {extra} more" if extra else "")


def all_skill_requirements(reqs: JobRequirements, job: JobFacts, cand: Candidate) -> list[SkillRequirement]:
    """The listing's skills plus any of your own (non-built-in) skills the listing mentions."""
    skills = list(reqs.skills)
    known = {s.name.lower() for s in skills}
    custom = custom_skill_patterns([s.name for s in cand.profile.skills if s.category != "soft"])
    if custom:
        for extra in find_skills(sentences(job.description), custom):
            if extra.name.lower() not in known:
                skills.append(extra)
                known.add(extra.name.lower())
    return skills


def compute_match(
    job: JobFacts,
    reqs: JobRequirements,
    profile: CandidateProfileData,
    resume_text: str | None,
    prefs: JobPreferences,
    weights: MatchWeights,
    *,
    profile_updated_at: datetime | None = None,
    today: date | None = None,
    candidate: Candidate | None = None,
) -> MatchOut:
    """Score one job. Pass ``candidate`` (built once with ``Candidate.build``) when scoring many jobs."""
    cand = candidate or Candidate.build(profile, resume_text)
    skill_reqs = all_skill_requirements(reqs, job, cand)
    skills = [match_skill(r, cand) for r in skill_reqs]
    order = {"confirmed": 0, "partial": 1, "no_evidence": 2}
    imp_order = {"required": 0, "preferred": 1, "mentioned": 2}
    skills.sort(key=lambda m: (imp_order[m.importance], order[m.status], m.name.lower()))

    # -- skills component
    total_w = sum(IMPORTANCE_WEIGHT[m.importance] for m in skills)
    confirmed = [m for m in skills if m.status == "confirmed"]
    partial = [m for m in skills if m.status == "partial"]
    missing = [m for m in skills if m.status == "no_evidence"]
    required = [m for m in skills if m.importance == "required"]
    required_conf = [m for m in required if m.status == "confirmed"]
    # With very few skills to compare, one match or miss would swing the score to 0 or 100,
    # so the result is pulled towards the neutral 50 until there is enough to judge.
    certainty = min(1.0, total_w / FULL_EVIDENCE_WEIGHT)
    thin_note = (
        f" Only {len(skills)} skill{'s' if len(skills) != 1 else ''} found in the listing, so this part is "
        "pulled towards the neutral 50."
        if skills and certainty < 1
        else ""
    )
    if skills:
        raw = _pct(sum(_credit(m) * IMPORTANCE_WEIGHT[m.importance] for m in skills), total_w)
        skills_score = _shrink(raw, certainty)
        skills_expl = (
            f"You have {len(confirmed)} of the {len(skills)} skills the listing names"
            + (f" ({len(required_conf)} of {len(required)} required)" if required else "")
            + (f", and {len(partial)} partly" if partial else "")
            + ". Required skills count three times as much as preferred or mentioned ones."
            + thin_note
        )
        skills_neutral = False
    else:
        skills_score, skills_neutral = 50, True
        skills_expl = "The listing doesn't name specific skills, so this part is neutral (50)."

    # -- experience component
    months = cand.experience_months(today)
    if skills:
        evidence_score = _shrink(
            _pct(sum(_strength(m, cand) * IMPORTANCE_WEIGHT[m.importance] for m in skills), total_w),
            certainty,
        )
        in_work = [
            m.name
            for m in skills
            if m.status != "no_evidence" and (m.evidence_section in ("Experience", "Projects"))
        ]
        evidence_expl = (
            f"{len(in_work)} of the listing's skills appear in your experience or projects"
            + (f" ({_list(in_work)})" if in_work else "")
            + "."
        )
    else:
        evidence_score = 50
        evidence_expl = "No skills to look for in your experience, so that part is neutral."
    if reqs.years_required is None:
        years_score = 100
        years_expl = "The listing doesn't ask for a number of years."
    elif months is None:
        years_score = 50
        years_expl = (
            f"The listing asks for {reqs.years_required}+ years; "
            "your profile has no dated experience to compare."
        )
    else:
        years_score = min(100, _pct(months, reqs.years_required * 12))
        years_expl = (
            f"The listing asks for {reqs.years_required}+ years; your profile shows {_months_text(months)} "
            "of work experience."
        )
    experience_score = round(0.7 * evidence_score + 0.3 * years_score)
    experience_expl = f"{evidence_expl} {years_expl} (Evidence counts for 70%, years for 30%.)"

    # -- role fit component
    matcher = RoleMatcher.from_preferences(prefs.role_categories, prefs.keywords)
    kind = matcher.match_kind(job.title)
    if not prefs.role_categories and not prefs.keywords:
        title_pts, title_expl = 25, "You haven't chosen target roles, so the title part is neutral."
    elif kind == "phrase":
        title_pts, title_expl = 50, "The title matches one of your target roles."
    elif kind == "subject":
        title_pts, title_expl = 35, "The title is close to one of your target roles."
    else:
        title_pts, title_expl = 10, "The title doesn't match your target roles."
    wanted: set[str] = set()
    for lvl in prefs.role_levels:
        wanted |= PREF_LEVEL_TO_JOB.get(lvl, set())
    level = job.experience_level or "unknown"
    label = LEVEL_LABEL.get(level, level)
    if level in wanted:
        level_pts, level_expl = 50, f"The level ({label}) is one you're looking for."
    elif level in EARLY_CAREER_LEVELS:
        level_pts, level_expl = (45 if not wanted else 35), f"The level ({label}) is early-career."
    elif level == "unknown":
        level_pts, level_expl = 30, "The listing doesn't state a level."
    elif level == "mid":
        level_pts, level_expl = 15, "This is a mid-level role."
    else:
        level_pts, level_expl = 0, f"This is a {label.lower()} role."
    role_score = title_pts + level_pts
    role_expl = f"{title_expl} {level_expl}"

    # -- location component
    named = [c for c in prefs.countries if not c.lower().startswith("remote")]
    remote_prefs = [c for c in prefs.countries if c.lower().startswith("remote")]
    if (
        job.work_mode == "remote"
        and remote_prefs
        and any(
            "europe" not in r.lower() or job.remote_scope in ("europe", "worldwide") for r in remote_prefs
        )
    ):
        place_pts, place_expl = 60, "It's remote in a region you chose."
    elif job.country and job.country in named:
        place_pts, place_expl = 60, f"{job.country} is one of your countries."
    elif not prefs.countries:
        place_pts, place_expl = 40, "You haven't chosen countries."
    elif not job.country:
        place_pts, place_expl = 25, "The listing doesn't say which country."
    else:
        place_pts, place_expl = 0, f"{job.country} isn't one of your countries."
    if not prefs.work_modes:
        mode_pts, mode_expl = 30, "You haven't chosen work modes."
    elif not job.work_mode:
        mode_pts, mode_expl = 20, "The work mode isn't stated."
    elif job.work_mode in prefs.work_modes:
        mode_pts, mode_expl = (
            40,
            f"{_mode_label(job.work_mode)} is a work mode you chose.",
        )
    else:
        mode_pts, mode_expl = (
            0,
            f"{_mode_label(job.work_mode)} isn't a work mode you chose.",
        )
    location_score = place_pts + mode_pts
    location_expl = f"{place_expl} {mode_expl}"

    components = [
        _component("skills", "Skills", skills_score, weights.skills, skills_expl, skills_neutral),
        _component(
            "experience",
            "Experience and projects",
            experience_score,
            weights.experience,
            experience_expl,
            not skills and reqs.years_required is None,
        ),
        _component("role_fit", "Role and level", role_score, weights.role_fit, role_expl, False),
        _component(
            "location", "Location and work mode", location_score, weights.location, location_expl, False
        ),
    ]
    overall = round(sum(c.points for c in components))

    eligibility = eligibility_checks(reqs, cand, months)
    has_unmet = any(c.status == "unmet" for c in eligibility)
    needs_check = any(c.status == "check" for c in eligibility)

    confidence, confidence_note = _confidence(job, reqs, skills)
    reasons = _reasons(skills, confirmed, missing, required, eligibility, components)
    actions = _actions(job, reqs, skills, eligibility, confidence)

    return MatchOut(
        job_id=job.id,
        overall_score=max(0, min(100, overall)),
        components=components,
        counts=MatchCounts(
            skills_total=len(skills),
            confirmed=len(confirmed),
            partial=len(partial),
            no_evidence=len(missing),
            required_total=len(required),
            required_confirmed=len(required_conf),
        ),
        skills=skills,
        eligibility=eligibility,
        reasons=reasons,
        actions=actions,
        confidence=confidence,
        confidence_note=confidence_note,
        requirements=reqs,
        has_unmet=has_unmet,
        needs_check=needs_check,
        candidate_experience_months=months,
        profile_updated_at=profile_updated_at,
        computed_at=datetime.now(UTC),
    )


def _component(key, label, score, weight, explanation, neutral) -> ComponentScore:
    score = max(0, min(100, int(score)))
    return ComponentScore(
        key=key,
        label=label,
        score=score,
        weight=weight,
        points=round(score * weight / 100, 1),
        explanation=explanation,
        neutral=neutral,
    )


# ----------------------------------------------------------------------------- eligibility


_CHECK_NOTE = "CareerPilot doesn't know or store your right-to-work status. Read this before applying."
_CLEARANCE_NOTE = (
    "Security clearance usually has residency and nationality conditions. Check before applying."
)


def _mode_label(mode: str) -> str:
    return "On-site" if mode == "onsite" else mode.capitalize()


def eligibility_checks(reqs: JobRequirements, cand: Candidate, months: int | None) -> list[EligibilityCheck]:
    out: list[EligibilityCheck] = []

    rank, held = cand.highest_education()
    for edu in reqs.education:
        need = EDU_RANK.get(edu.level, 0)
        if not need:
            continue
        if rank == 0:
            status, detail = "unknown", "Your profile has no degree to compare with."
        elif rank >= need:
            status, detail = (
                "met",
                f"Your profile shows {held}." if held else "Your profile meets this level.",
            )
        elif edu.flexible or edu.importance != "required":
            status, detail = (
                "partial",
                f"The listing asks for {EDU_LABEL[edu.level]} but accepts alternatives or prefers it; "
                f"your profile shows {held}.",
            )
        else:
            status, detail = (
                "unmet",
                f"The listing asks for {EDU_LABEL[edu.level]}; your profile shows {held}.",
            )
        out.append(
            EligibilityCheck(
                kind="education",
                status=status,
                importance=edu.importance,
                requirement=edu.text,
                detail=detail,
            )
        )

    if reqs.years_required is not None:
        need_m = reqs.years_required * 12
        if months is None:
            status, detail = "unknown", "Your profile has no dated work experience to compare."
        elif months >= need_m:
            status, detail = "met", f"Your profile shows {_months_text(months)} of work experience."
        elif months >= need_m / 2 or reqs.years_importance != "required":
            status, detail = "partial", f"Your profile shows {_months_text(months)} of work experience."
        else:
            status, detail = "unmet", f"Your profile shows {_months_text(months)} of work experience."
        out.append(
            EligibilityCheck(
                kind="experience",
                status=status,
                importance=reqs.years_importance,
                requirement=reqs.years_quote or f"{reqs.years_required}+ years of experience",
                detail=detail,
            )
        )

    for wa in reqs.work_authorisation:
        out.append(
            EligibilityCheck(
                kind="clearance" if wa.topic == "clearance" else "work_authorisation",
                status="check",
                importance=wa.importance,
                requirement=wa.text,
                detail=_CLEARANCE_NOTE if wa.topic == "clearance" else _CHECK_NOTE,
            )
        )

    spoken = {normalise(lang.language) for lang in cand.profile.languages if lang.language}
    for lang in reqs.languages:
        name = lang.language
        if name == "English":
            status, detail = "met", "Your resume is written in English."
        elif normalise(name) in spoken:
            status, detail = "met", f"Your profile lists {name}."
        elif lang.inferred:
            status, detail = (
                "check",
                f"Your profile doesn't list {name}. Read the listing to see whether it's needed.",
            )
        else:
            status, detail = (
                "unknown",
                f"Your profile doesn't list {name}. Add it to your profile if you speak it.",
            )
        out.append(
            EligibilityCheck(
                kind="language",
                status=status,
                importance=lang.importance,
                requirement=lang.text,
                detail=detail,
            )
        )

    held_certs = [normalise(f"{c.name} {c.issuer}") for c in cand.profile.certifications if c.name]
    for cert in reqs.certifications:
        words = [
            w for w in re.findall(r"[a-z0-9+#]+", normalise(cert.text)) if len(w) > 2 and w not in _CERT_STOP
        ]
        hit = next(
            (h for h in held_certs if words and sum(w in h for w in words) >= max(1, len(words) // 3)), None
        )
        if hit:
            status, detail = (
                "met",
                "A certification in your profile looks related. Check it's the one they mean.",
            )
        else:
            status, detail = "unknown", "No matching certification in your profile."
        out.append(
            EligibilityCheck(
                kind="certification",
                status=status,
                importance=cert.importance,
                requirement=cert.text,
                detail=detail,
            )
        )

    for loc in reqs.location:
        out.append(
            EligibilityCheck(
                kind="location",
                status="check",
                importance=loc.importance,
                requirement=loc.text,
                detail="Check that this location condition works for you.",
            )
        )
    return out


_CERT_STOP = {
    "certification",
    "certifications",
    "certified",
    "certificate",
    "certificates",
    "relevant",
    "industry",
    "such",
    "the",
    "and",
    "with",
    "desirable",
    "preferred",
    "required",
    "beneficial",
    "plus",
    "accredited",
    "accreditation",
    "professional",
    "equivalent",
    "would",
    "have",
    "are",
    "any",
}


# ----------------------------------------------------------------------------- explanation


def _confidence(job: JobFacts, reqs: JobRequirements, skills: list[SkillMatch]) -> tuple[str, str]:
    if job.description_is_snippet:
        return "low", "Based on a short extract of the listing. The full listing may ask for more."
    if len(job.description) < 500:
        return "low", "The listing is very short, so there was little to compare."
    if reqs.method == "rules+ai":
        return (
            "high",
            "Requirements were read with rules and your local model, and checked against the listing.",
        )
    if len(skills) < 3:
        return "medium", "Few specific skills were found in the listing. Reading it with AI may find more."
    return "medium", "Requirements were read with rules only. Reading the listing with AI may find more."


def _reasons(skills, confirmed, missing, required, eligibility, components) -> list[str]:
    reasons: list[str] = []
    strong = [m.name for m in confirmed if m.evidence_section in ("Experience", "Projects")]
    if strong:
        reasons.append(
            f"Strength: {_list(strong)} {'appear' if len(strong) > 1 else 'appears'} "
            "in your experience or projects."
        )
    elif confirmed:
        reasons.append(f"Strength: your resume lists {_list([m.name for m in confirmed])}.")
    req_missing = [m.name for m in missing if m.importance == "required"]
    if req_missing:
        reasons.append(
            f"Gap: {_list(req_missing)} {'are' if len(req_missing) > 1 else 'is'} "
            "required and not in your profile."
        )
    pref_missing = [m.name for m in missing if m.importance != "required"]
    if pref_missing:
        reasons.append(f"Not shown in your profile: {_list(pref_missing)}.")
    for c in eligibility:
        if c.status == "unmet":
            reasons.append(f"Requirement not met: “{c.requirement}” {c.detail}")
    role = next(c for c in components if c.key == "role_fit")
    if role.score < 50:
        reasons.append(f"Role fit is low: {role.explanation}")
    loc = next(c for c in components if c.key == "location")
    if loc.score < 50:
        reasons.append(f"Location: {loc.explanation}")
    return reasons


def _actions(job, reqs, skills, eligibility, confidence) -> list[str]:
    actions: list[str] = []
    req_missing = [m.name for m in skills if m.status == "no_evidence" and m.importance == "required"]
    if req_missing:
        actions.append(
            f"If you have used {_list(req_missing)}, add {'them' if len(req_missing) > 1 else 'it'} "
            "to your profile "
            "with a resume line that shows where. Only add skills you really have."
        )
    user_only = [m.name for m in skills if m.status == "partial" and not m.via]
    if user_only:
        actions.append(f"Add a line to your resume showing where you used {_list(user_only)}.")
    related = [m for m in skills if m.status == "partial" and m.via]
    if related:
        pair = related[0]
        actions.append(
            f"Your resume shows {pair.via} rather than {pair.name}. "
            "Explain the transferable experience in your "
            "cover letter rather than claiming the exact skill."
        )
    if any(c.kind in ("work_authorisation", "clearance") for c in eligibility):
        actions.append("Read the listing's right-to-work or clearance conditions before applying.")
    if any(c.status == "unmet" for c in eligibility):
        actions.append(
            "A stated requirement isn't met. Apply only if the listing suggests flexibility, "
            "and say why you're a fit."
        )
    if any(c.kind == "language" and c.status in ("unknown", "check") for c in eligibility):
        actions.append("Check the language requirement, and add languages you speak to your profile.")
    if confidence == "low":
        actions.append("Open the full listing before deciding; this score is based on very little text.")
    elif reqs.method == "rules":
        actions.append(
            "Use “Read requirements with AI” for a more complete list of what the listing asks for."
        )
    return actions
