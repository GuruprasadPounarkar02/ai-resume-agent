"""Deciding what to put in each field of an application form. No AI and no browser here.

Fields are matched by their label, name and placeholder with plain rules, and filled only with
facts from your saved profile (name, contact details, links, most recent role, education) and
the documents you approved. Everything else is left for you:

* questions about right to work, visas, salary, notice period, start date, relocation,
  clearance, how you heard about the job, and every equal-opportunities question are **never**
  filled, even when CareerPilot might know an answer;
* check boxes, radio buttons and drop-downs are never touched (consents and choices are yours);
* fields that already have something in them are left alone;
* anything required that isn't recognised is listed for you to answer.

Nothing here clicks buttons or submits forms; the browser assistant only types into fields and
attaches files.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

TEXT_TYPES = {"text", "email", "tel", "url", "textarea", "search", "number", ""}

# Never answered for you, whatever the form says.
SENSITIVE = re.compile(
    r"authori[sz]|right to work|eligib|work permit|visa|sponsor|citizen|nationality|immigra|residen"
    r"|salary|compensation|pay expect|expected pay|pay range|\brate\b|notice|start date|availab"
    r"|when can you start"
    r"|gender|\bsex\b|race\b|racial|ethnic|veteran|military|disab|pronoun|\bage\b|date of birth|birth"
    r"|criminal|convict|religio|orientation|hispanic|latin|transgender|marital"
    r"|how did you (?:hear|find|learn)|referr|clearance|relocat|willing to|consent|privacy|terms"
)

Action = Literal["fill", "upload", "flag", "skip"]


@dataclass
class FormField:
    key: str
    tag: str  # input | textarea | select
    type: str  # text, email, file, checkbox, … (for textarea/select: the tag name)
    name: str = ""
    id: str = ""
    label: str = ""
    placeholder: str = ""
    required: bool = False
    has_value: bool = False
    accept: str = ""

    @property
    def text(self) -> str:
        raw = " ".join([self.label, self.name.replace("_", " "), self.id.replace("_", " "), self.placeholder])
        return re.sub(r"\s+", " ", raw.replace("[", " ").replace("]", " ")).strip().lower()

    @property
    def display(self) -> str:
        label = re.sub(r"[*✱]", "", self.label).strip()
        return label or self.placeholder or self.name or self.id or "Unlabelled field"


@dataclass
class ApplyPack:
    """What CareerPilot may put in a form: verified profile facts and approved files."""

    first_name: str = ""
    last_name: str = ""
    full_name: str = ""
    email: str = ""
    phone: str = ""
    location: str = ""
    linkedin: str = ""
    github: str = ""
    website: str = ""
    current_company: str = ""
    current_title: str = ""
    school: str = ""
    degree: str = ""
    discipline: str = ""
    resume_path: Path | None = None
    resume_filename: str = ""
    letter_path: Path | None = None
    letter_filename: str = ""
    letter_text: str = ""


@dataclass
class FieldAction:
    field: FormField
    action: Action
    what: str = ""  # e.g. "Email", "Resume"
    value: str = ""
    path: Path | None = None
    reason: str = ""


@dataclass
class FillPlan:
    actions: list[FieldAction] = field(default_factory=list)

    def of(self, kind: Action) -> list[FieldAction]:
        return [a for a in self.actions if a.action == kind]


# (pattern on the field's text, pack attribute, label shown in the report)
TEXT_RULES: list[tuple[re.Pattern[str], str, str]] = [
    (re.compile(r"e-?mail"), "email", "Email"),
    (re.compile(r"first name|given name|forename|firstname"), "first_name", "First name"),
    (re.compile(r"last name|surname|family name|lastname"), "last_name", "Last name"),
    (re.compile(r"linkedin"), "linkedin", "LinkedIn"),
    (re.compile(r"github"), "github", "GitHub"),
    (re.compile(r"portfolio|website|personal site|\bblog\b|other url|urls other"), "website", "Website"),
    (re.compile(r"phone|mobile|telephone|\btel\b|contact number"), "phone", "Phone"),
    (
        re.compile(r"current (?:company|employer)|most recent (?:company|employer)|^org$|\borg\b|employer"),
        "current_company",
        "Current company",
    ),
    (
        re.compile(r"current (?:job )?title|current role|current position|most recent (?:title|role)"),
        "current_title",
        "Current title",
    ),
    (re.compile(r"school|university|college|institution"), "school", "School"),
    (re.compile(r"\bdegree\b|qualification"), "degree", "Degree"),
    (re.compile(r"discipline|field of study|\bmajor\b|subject"), "discipline", "Field of study"),
    (
        re.compile(r"(?:^|\b)(?:current )?location\b|\bcity\b|where are you (?:based|located)"),
        "location",
        "Location",
    ),
    (re.compile(r"full name|your name|legal name|^name\b|\bname$"), "full_name", "Full name"),
]
# A "name" field that is about someone or something else.
OTHER_NAME = re.compile(
    r"company|school|university|employer|reference|referee|manager|emergency|preferred|nick|recruiter|account|user"
)
COVER_LETTER = re.compile(r"cover ?letter|covering letter|motivation")
RESUME = re.compile(r"resume|résumé|\bcv\b|curriculum")


def _flag(f: FormField, reason: str) -> FieldAction:
    return FieldAction(field=f, action="flag", reason=reason)


def _skip(f: FormField, reason: str = "") -> FieldAction:
    return FieldAction(field=f, action="skip", reason=reason)


def decide(f: FormField, pack: ApplyPack) -> FieldAction:
    text = f.text
    kind = f.type.lower()

    if kind == "file":
        if RESUME.search(text) and not COVER_LETTER.search(text):
            if pack.resume_path:
                return FieldAction(
                    field=f, action="upload", what="Resume", path=pack.resume_path, value=pack.resume_filename
                )
            return _flag(f, "Attach your resume.")
        if COVER_LETTER.search(text):
            if pack.letter_path:
                return FieldAction(
                    field=f,
                    action="upload",
                    what="Cover letter",
                    path=pack.letter_path,
                    value=pack.letter_filename,
                )
            return _flag(f, "Attach a cover letter if you want to send one.") if f.required else _skip(f)
        return _flag(f, "Attach the file this asks for.") if f.required else _skip(f)

    if SENSITIVE.search(text):
        return _flag(f, "Answer this yourself. CareerPilot never answers these questions for you.")

    if kind in ("checkbox", "radio"):
        return _flag(f, "Choose this yourself.") if f.required or f.label else _skip(f)
    if f.tag == "select" or kind in ("select", "select-one", "select-multiple"):
        return _flag(f, "Choose an answer yourself.") if f.required else _skip(f)
    if kind not in TEXT_TYPES:
        return _flag(f, "Fill this in yourself.") if f.required else _skip(f)
    if f.has_value:
        return _skip(f, "Already filled in")

    if (f.tag == "textarea" or kind == "textarea") and COVER_LETTER.search(text):
        if pack.letter_text:
            return FieldAction(field=f, action="fill", what="Cover letter", value=pack.letter_text)
        return _flag(f, "Add a cover letter if you want to.") if f.required else _skip(f)

    for pattern, attr, what in TEXT_RULES:
        if attr == "full_name" and OTHER_NAME.search(text):
            continue
        if pattern.search(text):
            value = getattr(pack, attr)
            if value:
                return FieldAction(field=f, action="fill", what=what, value=value)
            return _flag(f, f"{what} isn't in your profile.") if f.required else _skip(f)

    if kind == "email" and pack.email:
        return FieldAction(field=f, action="fill", what="Email", value=pack.email)
    if kind == "tel" and pack.phone:
        return FieldAction(field=f, action="fill", what="Phone", value=pack.phone)
    if f.required:
        return _flag(f, "Required: answer this yourself.")
    return _skip(f)


def plan_fill(fields: list[FormField], pack: ApplyPack) -> FillPlan:
    plan = FillPlan()
    seen_groups: set[str] = set()
    uploaded_resume = False
    for f in fields:
        # Radio buttons in one group are one question.
        if f.type == "radio" and f.name:
            if f.name in seen_groups:
                continue
            seen_groups.add(f.name)
        action = decide(f, pack)
        if action.action == "upload" and action.what == "Resume":
            if uploaded_resume:  # some pages have a second, hidden resume input
                action = _skip(f, "Resume already attached")
            uploaded_resume = True
        plan.actions.append(action)
    return plan


def looks_like_application_form(fields: list[FormField]) -> bool:
    """At least an email field or a resume upload: otherwise it's probably a job page or a sign-in."""
    for f in fields:
        if f.type == "file" and RESUME.search(f.text):
            return True
        is_email = f.type == "email" or re.search(r"e-?mail", f.text)
        if is_email and not re.search(r"password|sign in|log in|subscribe|newsletter|alert", f.text):
            return True
    return False
