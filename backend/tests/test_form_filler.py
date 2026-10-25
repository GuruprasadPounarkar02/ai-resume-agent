"""Which value goes into which form field. Plain rules, no browser."""

from __future__ import annotations

from pathlib import Path

import pytest

from app.services.apply_service import profile_facts
from app.services.form_filler import ApplyPack, FormField, decide, looks_like_application_form, plan_fill
from tests.tailoring_fixtures import profile

PACK = ApplyPack(
    first_name="Alex",
    last_name="Morgan",
    full_name="Alex Morgan",
    email="alex.morgan@example.com",
    phone="+44 7700 900123",
    location="Swansea, UK",
    linkedin="https://linkedin.com/in/alex-morgan-dev",
    github="",
    website="",
    current_company="Northwind Analytics",
    current_title="AI Engineering Intern",
    school="Example University",
    degree="MSc",
    discipline="Computer Science",
    resume_path=Path("/tmp/Alex Morgan CV.pdf"),
    resume_filename="Alex Morgan CV.pdf",
    letter_path=Path("/tmp/letter.docx"),
    letter_filename="letter.docx",
    letter_text="Dear Hiring Manager,\n\nI am applying.\n\nKind regards,\nAlex Morgan",
)


def field(label="", type="text", **kw) -> FormField:
    return FormField(key="k", tag=kw.pop("tag", "input"), type=type, label=label, **kw)


@pytest.mark.parametrize(
    ("f", "what", "value"),
    [
        (field("First Name *", required=True), "First name", "Alex"),
        (field(name="job_application[first_name]"), "First name", "Alex"),
        (field("Last Name"), "Last name", "Morgan"),
        (field("Surname"), "Last name", "Morgan"),
        (field("Full name✱", name="name"), "Full name", "Alex Morgan"),
        (field("Name"), "Full name", "Alex Morgan"),
        (field("Email address", type="email"), "Email", "alex.morgan@example.com"),
        (field(type="email"), "Email", "alex.morgan@example.com"),
        (field("Mobile number", type="tel"), "Phone", "+44 7700 900123"),
        (
            field("LinkedIn Profile", name="job_application[answers_attributes][0][text_value]"),
            "LinkedIn",
            PACK.linkedin,
        ),
        (field("LinkedIn URL", name="urls[LinkedIn]"), "LinkedIn", PACK.linkedin),
        (field("Current company", name="org"), "Current company", "Northwind Analytics"),
        (field("Current location"), "Location", "Swansea, UK"),
        (field("City"), "Location", "Swansea, UK"),
        (field("School"), "School", "Example University"),
        (field("Degree"), "Degree", "MSc"),
        (field("Discipline"), "Field of study", "Computer Science"),
        (
            field(
                "Additional information",
                tag="textarea",
                type="textarea",
                placeholder="Add a cover letter or anything else",
            ),
            "Cover letter",
            PACK.letter_text,
        ),
    ],
)
def test_fills_profile_facts(f, what, value):
    action = decide(f, PACK)
    assert action.action == "fill", (f.label, action.reason)
    assert action.what == what and action.value == value


@pytest.mark.parametrize(
    "label",
    [
        "Are you legally authorized to work in the United Kingdom?",
        "Will you now or in the future require visa sponsorship?",
        "Do you have the right to work in the UK?",
        "Salary expectations",
        "What is your notice period?",
        "Earliest start date",
        "Gender",
        "Race / Ethnicity",
        "Veteran status",
        "Do you have a disability?",
        "How did you hear about us?",
        "Are you willing to relocate?",
        "Date of birth",
        "Nationality",
    ],
)
def test_never_answers_sensitive_questions(label):
    action = decide(field(label, required=True), PACK)
    assert action.action == "flag"
    assert "never answers" in action.reason


def test_files():
    resume = decide(field("Resume/CV *", type="file", required=True), PACK)
    assert resume.action == "upload" and resume.what == "Resume" and resume.path == PACK.resume_path
    letter = decide(field("Cover Letter", type="file"), PACK)
    assert letter.action == "upload" and letter.what == "Cover letter"
    no_letter = ApplyPack(**{**PACK.__dict__, "letter_path": None, "letter_text": ""})
    assert decide(field("Cover Letter", type="file"), no_letter).action == "skip"
    assert decide(field("Cover Letter", type="file", required=True), no_letter).action == "flag"
    assert decide(field("Transcript", type="file", required=True), PACK).action == "flag"
    no_resume = ApplyPack(**{**PACK.__dict__, "resume_path": None})
    assert decide(field("Resume", type="file", required=True), no_resume).action == "flag"


def test_leaves_choices_and_existing_values_alone():
    assert (
        decide(field("I agree to the privacy policy", type="checkbox", required=True), PACK).action == "flag"
    )
    assert (
        decide(field("Do you have a degree?", type="radio", name="q5", required=True), PACK).action == "flag"
    )
    assert decide(field("Country", tag="select", type="select", required=True), PACK).action == "flag"
    assert decide(field("Country", tag="select", type="select"), PACK).action == "skip"
    assert decide(field("Email", type="email", has_value=True), PACK).reason == "Already filled in"


def test_unknown_and_missing():
    assert (
        decide(
            field("Why do you want to work here?", tag="textarea", type="textarea", required=True), PACK
        ).action
        == "flag"
    )
    assert decide(field("Anything else?"), PACK).action == "skip"
    github = decide(field("GitHub URL", required=True), PACK)
    assert github.action == "flag" and github.reason == "GitHub isn't in your profile."
    assert decide(field("GitHub URL"), PACK).action == "skip"
    # A "name" field about someone else is not your name.
    assert decide(field("Company name"), PACK).action == "skip"
    assert decide(field("Referee name", required=True), PACK).action == "flag"


def test_plan_groups_radios_and_attaches_resume_once():
    fields = [
        FormField(key="a", tag="input", type="radio", name="sponsor", label="Yes", required=True),
        FormField(key="b", tag="input", type="radio", name="sponsor", label="No", required=True),
        FormField(key="c", tag="input", type="file", label="Resume"),
        FormField(key="d", tag="input", type="file", label="Resume"),
    ]
    plan = plan_fill(fields, PACK)
    assert [a.field.key for a in plan.actions] == ["a", "c", "d"]
    assert [a.action for a in plan.actions] == ["flag", "upload", "skip"]


def test_recognises_application_forms():
    assert looks_like_application_form([field(type="email")])
    assert looks_like_application_form([field("Resume", type="file")])
    assert not looks_like_application_form([field("Search jobs")])
    assert not looks_like_application_form([field("Email for job alerts", type="email")])


def test_profile_facts_come_only_from_the_profile():
    data = profile()
    facts = profile_facts(data)
    assert (facts.first_name, facts.last_name) == ("Alex", "Morgan")
    assert facts.email == "alex.morgan@example.com"
    assert facts.current_company == "Northwind Analytics" and facts.current_title == "AI Engineering Intern"
    assert facts.school == "Example University" and facts.degree == "MSc"
    assert facts.linkedin == "" and facts.github == ""
    data.contact.linkedin = "linkedin.com/in/alex-morgan-dev"
    data.contact.website = "javascript:alert(1)"
    facts = profile_facts(data)
    assert facts.linkedin == "https://linkedin.com/in/alex-morgan-dev"
    assert facts.website == ""
