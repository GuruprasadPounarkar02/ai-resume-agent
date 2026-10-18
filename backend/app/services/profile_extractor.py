"""Turn resume text into a structured, evidence-annotated candidate profile.

Pipeline:

1. ``basic_extract`` — rule-based, no AI: contact details by pattern, a likely name,
   and skills from a curated keyword list. Always runs, so something useful is
   produced even when Ollama is unavailable.
2. ``ai_extract`` — the local model fills ``LLMResumeExtraction`` from the text.
3. ``merge`` — combine both, preferring explicit text matches.
4. ``annotate`` — check every item against the resume text. Skills, employers,
   institutions, projects and certifications are marked ``verified`` only when they
   appear in the text, with the matching line and section recorded as evidence.
   Highlights containing numbers that are not in the resume are flagged.

Nothing is ever added that the text does not support without being marked as such,
and the user reviews the result before it is used.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Iterable
from dataclasses import dataclass, field

from pydantic import BaseModel

from app.schemas.candidate import (
    CandidateProfileData,
    Certification,
    Contact,
    Education,
    Experience,
    Language,
    LLMEducationSection,
    LLMExperienceSection,
    LLMOtherSections,
    LLMProjectSection,
    LLMResumeExtraction,
    Project,
    Skill,
)
from app.services import resume_sections as rs
from app.services.llm_service import (
    LLMError,
    LLMService,
    LLMTimeoutError,
    ModelNotConfiguredError,
    ModelNotFoundError,
    OllamaUnavailableError,
    untrusted_block,
)
from app.utils.text_processing import ResumeLines, contains_term, normalise

logger = logging.getLogger("careerpilot.resume")

# --------------------------------------------------------------------------- keyword skills

# Canonical name -> (category, aliases). Ambiguous English words ("Go", "R", "C",
# "Spark", "Express") are left to the AI step, which sees them in context.
KNOWN_SKILLS: dict[str, tuple[str, tuple[str, ...]]] = {
    # languages
    "Python": ("programming_language", ()),
    "Java": ("programming_language", ()),
    "JavaScript": ("programming_language", ()),
    "TypeScript": ("programming_language", ()),
    "C++": ("programming_language", ()),
    "C#": ("programming_language", ()),
    "Golang": ("programming_language", ()),
    "Rust": ("programming_language", ()),
    "Kotlin": ("programming_language", ()),
    "Swift": ("programming_language", ()),
    "PHP": ("programming_language", ()),
    "Ruby": ("programming_language", ()),
    "Scala": ("programming_language", ()),
    "MATLAB": ("programming_language", ()),
    "SQL": ("programming_language", ()),
    "Bash": ("programming_language", ("shell scripting",)),
    "HTML": ("programming_language", ("html5",)),
    "CSS": ("programming_language", ("css3",)),
    # frameworks / libraries
    "React": ("framework", ("react.js", "reactjs")),
    "Next.js": ("framework", ("nextjs",)),
    "Vue.js": ("framework", ("vuejs",)),
    "Angular": ("framework", ()),
    "Node.js": ("framework", ("nodejs",)),
    "Express.js": ("framework", ("expressjs",)),
    "Django": ("framework", ()),
    "Flask": ("framework", ()),
    "FastAPI": ("framework", ()),
    "Spring Boot": ("framework", ()),
    "Tailwind CSS": ("framework", ("tailwind", "tailwindcss")),
    "Bootstrap": ("framework", ()),
    "Streamlit": ("framework", ()),
    "Gradio": ("framework", ()),
    "Pydantic": ("framework", ()),
    "SQLAlchemy": ("framework", ()),
    # ML / AI
    "Machine Learning": ("ml_ai", ()),
    "Deep Learning": ("ml_ai", ()),
    "NLP": ("ml_ai", ("natural language processing",)),
    "Computer Vision": ("ml_ai", ()),
    "Generative AI": ("ml_ai", ("genai", "gen ai")),
    "LLMs": ("ml_ai", ("llm", "large language models", "large language model")),
    "RAG": ("ml_ai", ("retrieval-augmented generation", "retrieval augmented generation")),
    "Prompt Engineering": ("ml_ai", ()),
    "PyTorch": ("ml_ai", ()),
    "TensorFlow": ("ml_ai", ()),
    "Keras": ("ml_ai", ()),
    "scikit-learn": ("ml_ai", ("sklearn", "scikit learn")),
    "Hugging Face": ("ml_ai", ("huggingface", "hugging face transformers")),
    "LangChain": ("ml_ai", ()),
    "LlamaIndex": ("ml_ai", ()),
    "LangGraph": ("ml_ai", ()),
    "OpenCV": ("ml_ai", ()),
    "XGBoost": ("ml_ai", ()),
    "CNN": ("ml_ai", ("cnns", "convolutional neural networks")),
    "LSTM": ("ml_ai", ("lstms",)),
    "OpenAI API": ("ml_ai", ()),
    "spaCy": ("ml_ai", ()),
    "NLTK": ("ml_ai", ()),
    "Ollama": ("ml_ai", ()),
    "MLflow": ("ml_ai", ()),
    "FAISS": ("ml_ai", ()),
    "ChromaDB": ("ml_ai", ("chroma db",)),
    "Pinecone": ("ml_ai", ()),
    # data
    "Pandas": ("data", ()),
    "NumPy": ("data", ()),
    "Matplotlib": ("data", ()),
    "Seaborn": ("data", ()),
    "Plotly": ("data", ()),
    "Jupyter": ("data", ("jupyter notebook", "jupyter notebooks")),
    "Google Colab": ("data", ("colab",)),
    "PySpark": ("data", ("apache spark",)),
    "Apache Airflow": ("data", ("airflow",)),
    "Apache Kafka": ("data", ("kafka",)),
    "Hadoop": ("data", ()),
    "Databricks": ("data", ()),
    "Snowflake": ("data", ()),
    "dbt": ("data", ()),
    "Tableau": ("data", ()),
    "Power BI": ("data", ("powerbi",)),
    "Excel": ("data", ("microsoft excel", "ms excel")),
    "ETL": ("data", ()),
    # cloud / devops
    "AWS": ("cloud_devops", ("amazon web services",)),
    "Azure": ("cloud_devops", ("microsoft azure",)),
    "Google Cloud": ("cloud_devops", ("gcp", "google cloud platform")),
    "Docker": ("cloud_devops", ()),
    "Kubernetes": ("cloud_devops", ("k8s",)),
    "Terraform": ("cloud_devops", ()),
    "Linux": ("cloud_devops", ()),
    "CI/CD": ("cloud_devops", ("ci cd",)),
    "GitHub Actions": ("cloud_devops", ()),
    "Jenkins": ("cloud_devops", ()),
    "Nginx": ("cloud_devops", ()),
    "Vercel": ("cloud_devops", ()),
    "Netlify": ("cloud_devops", ()),
    "Heroku": ("cloud_devops", ()),
    "Firebase": ("cloud_devops", ()),
    # databases
    "PostgreSQL": ("database", ("postgres",)),
    "MySQL": ("database", ()),
    "SQLite": ("database", ()),
    "MongoDB": ("database", ("mongodb atlas",)),
    "Redis": ("database", ()),
    "Supabase": ("database", ()),
    "DynamoDB": ("database", ()),
    "Elasticsearch": ("database", ()),
    # tools / practices
    "Git": ("tool", ()),
    "GitHub": ("tool", ()),
    "GitLab": ("tool", ()),
    "Jira": ("tool", ()),
    "Figma": ("tool", ()),
    "Postman": ("tool", ()),
    "VS Code": ("tool", ("visual studio code", "vscode")),
    "REST APIs": ("tool", ("rest api", "restful", "restful apis", "restful api")),
    "GraphQL": ("tool", ()),
    "Microservices": ("tool", ()),
    "Pytest": ("tool", ()),
    "Selenium": ("tool", ()),
    "Playwright": ("tool", ()),
    "Agile": ("tool", ()),
    "Scrum": ("tool", ()),
}

_ALIAS_TO_CANONICAL: dict[str, str] = {}
for _name, (_cat, _aliases) in KNOWN_SKILLS.items():
    _ALIAS_TO_CANONICAL[normalise(_name)] = _name
    for _alias in _aliases:
        _ALIAS_TO_CANONICAL[normalise(_alias)] = _name


def canonical_skill(name: str) -> str:
    key = normalise(name)
    if key in _ALIAS_TO_CANONICAL:
        return _ALIAS_TO_CANONICAL[key]
    # "Next.js 14" -> "Next.js", "Python 3" -> "Python"
    unversioned = re.sub(r"\s+v?\d+(?:\.\d+)*$", "", key)
    return _ALIAS_TO_CANONICAL.get(unversioned, name.strip())


def skill_terms(name: str) -> list[str]:
    """All spellings worth searching for when looking for evidence of a skill."""
    canonical = canonical_skill(name)
    terms = [name.strip(), canonical]
    if canonical in KNOWN_SKILLS:
        terms.extend(KNOWN_SKILLS[canonical][1])
    return list(dict.fromkeys(t for t in terms if t))


# --------------------------------------------------------------------------- basic extraction

_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
_PHONE_RE = re.compile(r"(?<![\w/])(\+?\(?\d[\d\s().\-]{7,}\d)(?![\w/])")
_LINKEDIN_RE = re.compile(r"(?:https?://)?(?:[\w-]+\.)?linkedin\.com/in/[\w\-%.]+/?", re.I)
_GITHUB_RE = re.compile(r"(?:https?://)?(?:www\.)?github\.com/[\w\-]+(?:/[\w\-.]+)?/?", re.I)
_URL_RE = re.compile(r"https?://[^\s|,;()<>]+", re.I)
_PORTFOLIO_RE = re.compile(
    r"(?<![@\w.])[\w-]+(?:\.[\w-]+)*\.(?:vercel\.app|netlify\.app|github\.io|pages\.dev)(?:/[^\s|,;]*)?",
    re.I,
)
_YEAR_RANGE_RE = re.compile(r"^(19|20)\d{2}\s*[-–]\s*((19|20)\d{2}|present)$", re.I)


def extract_contact(text: str) -> Contact:
    email = _first(_EMAIL_RE.findall(text))
    phone = ""
    for match in _PHONE_RE.findall(text):
        digits = re.sub(r"\D", "", match)
        if 10 <= len(digits) <= 15 and not _YEAR_RANGE_RE.match(match.strip()):
            phone = match.strip()
            break
    linkedin = _first(_LINKEDIN_RE.findall(text))
    github = _first(m for m in _GITHUB_RE.findall(text))
    website = ""
    for url in _URL_RE.findall(text):
        if not re.search(r"linkedin\.com|github\.com", url, re.I):
            website = url.rstrip(".")
            break
    if not website:
        website = _first(_PORTFOLIO_RE.findall(text))
    return Contact(email=email, phone=phone, linkedin=linkedin, github=github, website=website)


def _strip_contact_tokens(line: str) -> str:
    for pattern in (_EMAIL_RE, _LINKEDIN_RE, _GITHUB_RE, _URL_RE, _PORTFOLIO_RE):
        line = pattern.sub(" ", line)
    line = _PHONE_RE.sub(" ", line)
    return " ".join(re.sub(r"[|•·]", " ", line).split())


def guess_name(text: str) -> str:
    """The first short line that looks like a person's name, or "" if unsure.
    Contact details on the same line (common in PDF headers) are ignored."""
    for raw in text.split("\n")[:5]:
        line = _strip_contact_tokens(raw)
        words = line.split()
        if (
            2 <= len(words) <= 5
            and len(line) <= 50
            and all(re.fullmatch(r"[^\W\d_][\w'.\-]*", w) for w in words)
            and not any(w.lower() in {"resume", "cv", "curriculum", "vitae"} for w in words)
        ):
            return line
    return ""


_LOCATION_RE = re.compile(r"^[A-Za-z][A-Za-z .'\-]+(?:,\s*[A-Za-z][A-Za-z .'\-]+){1,2}$")


def guess_location(header_lines: list[str], name: str) -> str:
    """A "City, Country" fragment from the resume header, or ""."""
    for raw in header_lines[:6]:
        line = _strip_contact_tokens(raw)
        if name:
            line = line.replace(name, " ")
        for fragment in re.split(r"\s{2,}|[|•·]", line):
            fragment = fragment.strip(" ,")
            if fragment and len(fragment) <= 60 and _LOCATION_RE.match(fragment):
                return fragment
    return ""


def keyword_skills(lines: ResumeLines) -> list[Skill]:
    found: list[Skill] = []
    for name, (category, aliases) in KNOWN_SKILLS.items():
        for term in (name, *aliases):
            if contains_term(lines.full_normalised, term):
                found.append(Skill(name=name, category=category, origin="keyword"))  # type: ignore[arg-type]
                break
    return found


def section_skills(sections: dict[str, list[str]]) -> list[Skill]:
    """Skills written explicitly in the resume: the Skills section plus technologies lines."""
    skills = [
        Skill(name=item[:80], category=category, origin="resume")  # type: ignore[arg-type]
        for item, category in rs.skills_from_section(sections.get("Skills", []))
    ]
    for section in ("Experience", "Projects"):
        for item in rs.technologies_from_lines(sections.get(section, [])):
            skills.append(Skill(name=item[:80], origin="resume"))
    return skills


def basic_extract(text: str) -> CandidateProfileData:
    """Everything that can be read without the model."""
    sections = rs.split_sections(text)
    lines = ResumeLines.from_text(text)
    name = guess_name(text)
    contact = extract_contact(text)
    contact.location = guess_location(sections.get("Header", []), name)
    return CandidateProfileData(
        full_name=name,
        summary=rs.reflow_paragraph(sections.get("Summary", []))[:2000],
        contact=contact,
        skills=dedupe_skills([*section_skills(sections), *keyword_skills(lines)]),
        certifications=[
            Certification(name=c["name"][:200], date=c["date"][:40])
            for c in rs.heuristic_certifications(sections.get("Certifications", []))[:30]
        ],
    )


# --------------------------------------------------------------------------- AI extraction

EXTRACTION_SYSTEM_PROMPT = """You extract structured information from one candidate's resume.

Rules:
- Copy facts exactly as written in the resume. Never infer, guess, embellish or add anything.
- Leave a field empty ("" or []) when the resume does not state it.
- Dates: copy them as written (for example "Jan 2025", "2023 - Present").
- Highlights: copy each bullet point as close to the original wording as possible.
- Skills: list only skills, tools and technologies explicitly named in the resume.
- Do not include contact details other than location; they are handled separately."""


def ai_extract(llm: LLMService, text: str, *, max_chars: int, timeout: float) -> LLMResumeExtraction:
    clipped = text[:max_chars]
    note = "" if len(text) <= max_chars else "\n(The resume was cut short to fit; extract what is shown.)"
    user = f"Extract the candidate profile from this resume.{note}\n\n{untrusted_block('resume', clipped)}"
    return llm.generate_structured(
        system=EXTRACTION_SYSTEM_PROMPT, user=user, schema=LLMResumeExtraction, timeout=timeout
    )


SECTION_SYSTEM_PROMPT = """You copy information from one section of a candidate's resume into JSON.

Rules:
- Copy facts exactly as written. Never infer, guess, summarise, embellish or add anything.
- The section may contain several entries. Include every entry, in order.
- Leave a field empty ("" or []) when the text does not state it.
- Dates: copy them as written (for example "Jan 2025", "Present").
- Highlights: copy each bullet point word for word. Lines starting with "•" are bullet points."""

SECTION_GUIDES: dict[str, tuple[str, type[BaseModel]]] = {
    "Education": (
        "Each entry is one course of study. institution: the university or school name only. "
        "qualification: the degree or award exactly as written (for example 'MSc in Data Science'). "
        "field_of_study: the subject, if stated. location, start_date, end_date, grade. "
        "highlights: other lines such as coursework or dissertation, copied as written.",
        LLMEducationSection,
    ),
    "Experience": (
        "Each entry is one role. employer: the organisation name only, without the location. "
        "job_title: the role title. location, start_date, end_date. "
        "technologies: the items on a 'Technologies' or 'Key technologies' line, if there is one. "
        "highlights: every bullet point, word for word.",
        LLMExperienceSection,
    ),
    "Projects": (
        "Each entry is one project. name: the project title without dates. start_date, end_date. "
        "technologies: the items on a 'Technologies' line, if there is one. "
        "description: a non-bullet description sentence, only if there is one. "
        "highlights: every bullet point, word for word. link: a URL, only if one is given.",
        LLMProjectSection,
    ),
}

# Errors that will repeat for every section, so stop asking the model after the first.
_STOP_ERRORS = (OllamaUnavailableError, ModelNotConfiguredError, ModelNotFoundError, LLMTimeoutError)


def ai_extract_section(llm: LLMService, section: str, text: str, *, timeout: float) -> BaseModel:
    guide, schema = SECTION_GUIDES[section]
    user = f"This is the {section} section of a resume. {guide}\n\n{untrusted_block('resume_section', text)}"
    return llm.generate_structured(system=SECTION_SYSTEM_PROMPT, user=user, schema=schema, timeout=timeout)


def ai_extract_other(llm: LLMService, text: str, *, timeout: float) -> LLMOtherSections:
    user = (
        "These are the Achievements and/or Languages sections of a resume. achievements: each achievement or "
        "award, copied as written. languages: spoken languages with proficiency if stated.\n\n"
        f"{untrusted_block('resume_section', text)}"
    )
    return llm.generate_structured(
        system=SECTION_SYSTEM_PROMPT, user=user, schema=LLMOtherSections, timeout=timeout
    )


@dataclass
class ExtractionResult:
    profile: CandidateProfileData
    # One readable message per section the model couldn't read.
    errors: list[str] = field(default_factory=list)
    model_used: bool = False


def extract_profile(llm: LLMService, text: str, *, max_chars: int, timeout: float) -> ExtractionResult:
    """Rules first, then the model one section at a time, then reconcile the two.

    Resumes without recognisable section headings fall back to a single model call
    over the whole text.
    """
    sections = rs.split_sections(text)
    basic = basic_extract(text)
    result = ExtractionResult(profile=basic)
    focus = [name for name in ("Education", "Experience", "Projects") if sections.get(name)]

    if not focus:
        try:
            ai = from_llm(ai_extract(llm, text, max_chars=max_chars, timeout=timeout))
            result.model_used = True
        except LLMError as exc:
            result.errors.append(_describe(exc))
            ai = None
        result.profile = _finish(merge(basic, ai, text), sections, text)
        return result

    raw = LLMResumeExtraction()
    stopped: LLMError | None = None
    for name in focus:
        if stopped:
            continue
        try:
            part = ai_extract_section(llm, name, rs.section_text(sections[name])[:max_chars], timeout=timeout)
            setattr(raw, name.lower(), getattr(part, name.lower()))
            result.model_used = True
        except LLMError as exc:
            logger.warning("resume_section_failed section=%s code=%s", name, exc.code)
            result.errors.append(f"{name}: {_describe(exc)}")
            if isinstance(exc, _STOP_ERRORS):
                stopped = exc
    other_text = "\n".join(
        rs.section_text(sections[name]) for name in ("Achievements", "Languages") if sections.get(name)
    )
    if other_text and not stopped:
        try:
            other = ai_extract_other(llm, other_text[:max_chars], timeout=timeout)
            raw.achievements, raw.languages = other.achievements, other.languages
            result.model_used = True
        except LLMError as exc:
            result.errors.append(f"Achievements/Languages: {_describe(exc)}")

    ai = from_llm(raw)
    ai.full_name = ""  # identity comes from the rules
    result.profile = _finish(merge(basic, ai, text), sections, text)
    return result


def _describe(exc: LLMError) -> str:
    return exc.message + (f" {exc.hint}" if exc.hint else "")


def _finish(profile: CandidateProfileData, sections: dict[str, list[str]], text: str) -> CandidateProfileData:
    """Reconcile model output with the layout rules and drop unsupported AI claims."""
    data = profile.model_copy(deep=True)
    norm = normalise(text)

    data.experience = _reconcile(
        data.experience,
        [Experience(**e) for e in rs.heuristic_experience(sections.get("Experience", []))],
        key=lambda x: x.employer or x.job_title,
        fill=("job_title", "location", "start_date", "end_date", "technologies"),
    )
    data.projects = _reconcile(
        data.projects,
        [Project(**p) for p in rs.heuristic_projects(sections.get("Projects", []))],
        key=lambda x: x.name,
        fill=("start_date", "end_date", "technologies", "description"),
    )
    data.education = _reconcile(
        data.education,
        [Education(**e) for e in rs.heuristic_education(sections.get("Education", []))],
        key=lambda x: x.institution or x.qualification,
        fill=("qualification", "location", "start_date", "end_date"),
    )
    for edu in data.education:
        if not edu.qualification:
            edu.qualification = rs.degree_after(sections.get("Education", []), edu.institution)
        if edu.qualification:
            edu.highlights = [h for h in edu.highlights if normalise(h) != normalise(edu.qualification)]
            if not edu.field_of_study:
                subject = re.search(r"\bin\s+(.+)$", edu.qualification) or re.search(
                    r"\bof\s+(.+)$", edu.qualification
                )
                edu.field_of_study = subject.group(1).strip() if subject else ""

    # The model must not add spoken languages or achievements that aren't in the text.
    data.languages = [lang for lang in data.languages if contains_term(norm, lang.language)]
    data.achievements = [a for a in data.achievements if _mostly_present(a, norm)]

    tech = [
        Skill(name=t[:80], origin="resume")
        for x in [*data.experience, *data.projects]
        for t in x.technologies
    ]
    data.skills = [
        s
        for s in dedupe_skills([*data.skills, *tech])
        if s.user_confirmed or normalise(s.name) not in rs.SKILL_LABEL_WORDS
    ]
    return data


def _matches(a: str, b: str) -> bool:
    a, b = normalise(a), normalise(b)
    return bool(a and b) and (a in b or b in a)


def _reconcile(ai_items: list, rule_items: list, *, key, fill: tuple[str, ...]) -> list:
    """Keep the model's entries, complete them from the layout rules, and add entries
    the model missed. Bullet points always come from the rules when available, because
    they are the resume text itself."""
    out = [item.model_copy(deep=True) for item in ai_items]
    for rule in rule_items:
        match = next((item for item in out if _matches(key(item), key(rule))), None)
        if match is None:
            out.append(rule)
            continue
        for name in fill:
            if not getattr(match, name):
                setattr(match, name, getattr(rule, name))
        if getattr(rule, "highlights", None):
            match.highlights = rule.highlights
    return out


def _mostly_present(sentence: str, text_normalised: str, threshold: float = 0.7) -> bool:
    words = [w for w in re.findall(r"[a-z0-9]+", normalise(sentence)) if len(w) > 3]
    if not words:
        return False
    return sum(w in text_normalised for w in words) / len(words) >= threshold


def _clip(value: str, limit: int) -> str:
    return value.strip()[:limit]


def _clip_list(values: Iterable[str], limit: int, item_limit: int) -> list[str]:
    out = [v.strip()[:item_limit] for v in values if v and v.strip()]
    return list(dict.fromkeys(out))[:limit]


def from_llm(result: LLMResumeExtraction) -> CandidateProfileData:
    """Convert raw model output into the stored shape, applying length limits."""
    return CandidateProfileData(
        full_name=_clip(result.full_name, 200),
        headline=_clip(result.headline, 200),
        summary=_clip(result.summary, 2000),
        contact=Contact(location=_clip(result.location, 200)),
        skills=[
            Skill(name=_clip(s.name, 80), category=s.category) for s in result.skills[:200] if s.name.strip()
        ],
        education=[
            Education(
                institution=_clip(e.institution, 200),
                qualification=_clip(e.qualification, 200),
                field_of_study=_clip(e.field_of_study, 200),
                location=_clip(e.location, 200),
                start_date=_clip(e.start_date, 40),
                end_date=_clip(e.end_date, 40),
                grade=_clip(e.grade, 100),
                highlights=_clip_list(e.highlights, 20, 500),
            )
            for e in result.education[:20]
            if e.institution.strip() or e.qualification.strip()
        ],
        experience=[
            Experience(
                employer=_clip(x.employer, 200),
                job_title=_clip(x.job_title, 200),
                location=_clip(x.location, 200),
                start_date=_clip(x.start_date, 40),
                end_date=_clip(x.end_date, 40),
                technologies=_clip_list(x.technologies, 40, 80),
                highlights=_clip_list(x.highlights, 20, 500),
            )
            for x in result.experience[:30]
            if x.employer.strip() or x.job_title.strip()
        ],
        projects=[
            Project(
                name=_clip(p.name, 200),
                start_date=_clip(p.start_date, 40),
                end_date=_clip(p.end_date, 40),
                description=_clip(p.description, 2000),
                technologies=_clip_list(p.technologies, 30, 80),
                highlights=_clip_list(p.highlights, 20, 500),
                link=_clip(p.link, 200),
            )
            for p in result.projects[:30]
            if p.name.strip() or p.description.strip()
        ],
        certifications=[
            Certification(name=_clip(c.name, 200), issuer=_clip(c.issuer, 200), date=_clip(c.date, 40))
            for c in result.certifications[:30]
            if c.name.strip()
        ],
        achievements=_clip_list(result.achievements, 30, 500),
        languages=[
            Language(language=_clip(lang.language, 60), proficiency=_clip(lang.proficiency, 60))
            for lang in result.languages[:20]
            if lang.language.strip()
        ],
    )


# --------------------------------------------------------------------------- merge + annotate


def merge(
    basic: CandidateProfileData, ai: CandidateProfileData | None, resume_text: str
) -> CandidateProfileData:
    if ai is None:
        return basic
    norm = normalise(resume_text)
    merged = ai.model_copy(deep=True)
    # Only accept the model's name and location if they actually appear in the resume.
    ai_name_ok = bool(ai.full_name) and contains_term(norm, ai.full_name)
    merged.full_name = ai.full_name if ai_name_ok else basic.full_name
    contact = basic.contact.model_copy()
    if ai.contact.location and contains_term(norm, ai.contact.location):
        contact.location = contact.location or ai.contact.location
    merged.contact = contact
    # The summary is copied verbatim from the resume when it has a summary section.
    merged.summary = basic.summary or ai.summary
    merged.skills = dedupe_skills([*basic.skills, *ai.skills])
    merged.certifications = _reconcile(
        ai.certifications, basic.certifications, key=lambda c: c.name, fill=("date", "issuer")
    )
    return merged


def dedupe_skills(skills: Iterable[Skill]) -> list[Skill]:
    seen: dict[str, Skill] = {}
    for skill in skills:
        key = normalise(canonical_skill(skill.name))
        if not key:
            continue
        if key not in seen:
            seen[key] = skill
        elif skill.user_confirmed and not seen[key].user_confirmed:
            seen[key] = seen[key].model_copy(update={"user_confirmed": True})
    return list(seen.values())


_NUMBER_RE = re.compile(r"\d+(?:[.,]\d+)*%?")


def _numbers_missing(text: str, lines: ResumeLines) -> list[str]:
    """Numbers (metrics, percentages) in ``text`` that never appear in the resume."""
    missing = []
    for number in _NUMBER_RE.findall(text):
        pattern = rf"(?<![\d.,]){re.escape(number)}(?![\d])"
        if not re.search(pattern, lines.full_normalised):
            missing.append(number)
    return missing


def _check_highlights(highlights: list[str], lines: ResumeLines) -> list[str]:
    warnings: list[str] = []
    numbers = sorted({n for h in highlights for n in _numbers_missing(h, lines)})
    if numbers:
        warnings.append(f"Contains numbers not found in the resume: {', '.join(numbers[:5])}")
    return warnings


def _anchor(lines: ResumeLines, *candidates: str) -> tuple[bool, str | None, str | None]:
    for term in candidates:
        if term and term.strip():
            hit = lines.find(term)
            if hit:
                return True, hit[0], hit[1]
    return False, None, None


# Where evidence of a skill is strongest: used in real work first, merely listed last.
_SECTION_PRIORITY = {
    "Experience": 0,
    "Projects": 1,
    "Skills": 2,
    "Education": 3,
    "Certifications": 4,
    "Achievements": 5,
    "Summary": 6,
}


def annotate(profile: CandidateProfileData, resume_text: str | None) -> CandidateProfileData:
    """Recompute evidence for every item. Without resume text nothing is verified."""
    data = profile.model_copy(deep=True)
    lines = ResumeLines.from_text(resume_text or "")

    skills: list[Skill] = []
    for skill in dedupe_skills(data.skills):
        canonical = canonical_skill(skill.name)
        hits: list[tuple[str, str]] = []
        for term in skill_terms(skill.name):
            hits.extend(h for h in lines.find_all(term) if h not in hits)
        found = min(hits, key=lambda h: _SECTION_PRIORITY.get(h[1], 99)) if hits else None
        category = KNOWN_SKILLS[canonical][0] if canonical in KNOWN_SKILLS else skill.category
        skills.append(
            skill.model_copy(
                update={
                    "category": category,
                    "verified": found is not None,
                    "evidence": found[0] if found else None,
                    "source_section": found[1] if found else None,
                    "found_in_sections": list(dict.fromkeys(section for _, section in hits)),
                    "warnings": [] if found or skill.user_confirmed else ["Not found in the resume text"],
                }
            )
        )
    data.skills = skills

    for edu in data.education:
        edu.verified, edu.evidence, edu.source_section = _anchor(lines, edu.institution, edu.qualification)
        edu.warnings = ([] if edu.verified else ["Institution not found in the resume text"]) + (
            _check_highlights(edu.highlights, lines)
        )
    for job in data.experience:
        job.verified, job.evidence, job.source_section = _anchor(lines, job.employer, job.job_title)
        job.warnings = ([] if job.verified else ["Employer not found in the resume text"]) + (
            _check_highlights(job.highlights, lines)
        )
    for project in data.projects:
        project.verified, project.evidence, project.source_section = _anchor(lines, project.name)
        project.warnings = ([] if project.verified else ["Project name not found in the resume text"]) + (
            _check_highlights([project.description, *project.highlights], lines)
        )
    for cert in data.certifications:
        cert.verified, cert.evidence, cert.source_section = _anchor(lines, cert.name)
        cert.warnings = [] if cert.verified else ["Not found in the resume text"]
    return data


def _first(values: Iterable[str]) -> str:
    for value in values:
        if value:
            return value.strip()
    return ""
