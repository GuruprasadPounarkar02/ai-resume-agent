"""Tailoring engine and claim checks. Data is fictional (see tailoring_fixtures.py)."""

from __future__ import annotations

from app.schemas.match import MatchWeights
from app.schemas.settings import JobPreferences
from app.services.claim_validator import SkillVocabulary, check_bullet, check_summary
from app.services.job_requirements import extract_rules
from app.services.matching import JobFacts, compute_match
from app.services.tailoring import assemble, master_section_order, plan_changes
from tests.conftest import make_llm
from tests.tailoring_fixtures import JOB_DESCRIPTION, RESUME_TEXT, profile, replies

VOCAB = SkillVocabulary.build(["Python", "FastAPI", "PostgreSQL"])


def match_for(p):
    facts = JobFacts(
        id=1,
        title="Graduate Python Developer",
        description=JOB_DESCRIPTION,
        experience_level="graduate",
        country="United Kingdom",
        work_mode="hybrid",
        remote_scope="",
        description_is_snippet=False,
    )
    prefs = JobPreferences(role_categories=["Python Developer"], countries=["United Kingdom"])
    return compute_match(facts, extract_rules(JOB_DESCRIPTION), p, RESUME_TEXT, prefs, MatchWeights())


def plan(llm=None, p=None):
    p = p or profile()
    return p, plan_changes(
        p,
        RESUME_TEXT,
        match_for(p),
        job_title="Graduate Python Developer",
        company="Harbour Analytics",
        job_level="graduate",
        llm=llm,
        timeout=5,
    )


# ----------------------------------------------------------------------------- claim checks


def test_bullet_check_allows_skills_the_entry_shows():
    ok = check_bullet(
        "Built REST services with FastAPI for internal reporting",
        "Built REST services for internal reporting",
        "AI Engineering Intern\nNorthwind Analytics\nPython, FastAPI",
        VOCAB,
    )
    assert ok.ok and not ok.warnings


def test_bullet_check_blocks_invented_facts():
    original = "Wrote unit tests that cut regressions by 30%"
    entry = (
        "AI Engineering Intern\nPython, FastAPI\nWrote unit tests that cut regressions by 30%\nServed 2 teams"
    )
    assert (
        "Adds a number"
        in check_bullet("Wrote unit tests that cut regressions by 45%", original, entry, VOCAB).problems[0]
    )
    assert (
        "number from elsewhere"
        in check_bullet(
            "Wrote unit tests for 2 teams, cutting regressions by 30%", original, entry, VOCAB
        ).problems[0]
    )
    assert (
        "amount"
        in check_bullet(
            "Wrote dozens of unit tests that cut regressions by 30%", original, entry, VOCAB
        ).problems[0]
    )
    assert (
        "Kubernetes"
        in check_bullet(
            "Wrote unit tests on Kubernetes, cutting regressions by 30%", original, entry, VOCAB
        ).problems[0]
    )
    assert (
        "leadership"
        in check_bullet("Led unit testing that cut regressions by 30%", original, entry, VOCAB).problems[0]
    )
    assert (
        "Google"
        in check_bullet(
            "Wrote unit tests for Google that cut regressions by 30%", original, entry, VOCAB
        ).problems[0]
    )
    assert check_bullet("", original, entry, VOCAB).problems == ["The suggestion is empty."]


def test_bullet_check_warns_on_drift():
    check = check_bullet(
        "Improved quality across the codebase", "Wrote unit tests that cut regressions by 30%", "", VOCAB
    )
    assert check.ok
    assert any("less than half" in w for w in check.warnings)


def test_everyday_words_are_not_skills():
    check = check_bullet(
        "Helped the team react quickly to incidents", "Helped the team respond to incidents", "", VOCAB
    )
    assert check.ok


def test_summary_check():
    skills = {"Python", "FastAPI"}
    good = check_summary(
        "Graduate engineer with an MSc, building services in Python and FastAPI.",
        RESUME_TEXT,
        VOCAB,
        skills,
        ["Harbour Analytics"],
        3,
    )
    assert good.ok
    phd = check_summary("PhD graduate building services in Python.", RESUME_TEXT, VOCAB, skills, [], 3)
    assert "degree level" in phd.problems[0]
    years = check_summary("Engineer with 5 years of Python experience.", RESUME_TEXT, VOCAB, skills, [], 3)
    assert "Adds a number" in years.problems[0]
    kube = check_summary("Engineer skilled in Python and Kubernetes.", RESUME_TEXT, VOCAB, skills, [], 3)
    assert "Kubernetes" in kube.problems[0]
    first_person = check_summary("I build services in Python.", RESUME_TEXT, VOCAB, skills, [], 3)
    assert first_person.ok and first_person.warnings


# ----------------------------------------------------------------------------- planning


def test_without_the_model_only_emphasis_changes_are_made():
    _, result = plan(llm=None)
    kinds = {c.kind for c in result.changes}
    assert kinds <= {"skills_order", "projects_order", "bullet_order", "section_order"}
    assert result.generation == "partial"
    assert "without the local model" in result.notes[0]
    skills = next(c for c in result.changes if c.kind == "skills_order")
    first_group = skills.proposed_order[0]
    assert first_group["skills"][0] == "Python"  # required skills first
    assert "Kubernetes" not in skills.proposed  # unverified skill never appears
    assert "Terraform" in skills.proposed  # confirmed by the user, so it may appear
    projects = next(c for c in result.changes if c.kind == "projects_order")
    assert projects.proposed.startswith(
        "Inventory tracker"
    )  # SQL/PostgreSQL is required, PyTorch only preferred
    assert [o.item for o in result.omissions] == ["Kubernetes"]
    sections = next(c for c in result.changes if c.kind == "section_order")
    assert sections.proposed_order.index("education") < sections.proposed_order.index(
        "experience"
    )  # graduate role


def test_model_suggestions_are_checked_and_blocked():
    llm = make_llm(models=["test-model"], chat_replies=replies())
    _, result = plan(llm=llm)
    bullets = {c.original: c for c in result.changes if c.kind == "bullet"}
    good = bullets["Built REST services for internal reporting"]
    assert good.accepted and not good.problems
    assert "FastAPI" in good.reason and "Listed for this entry: " in good.evidence
    assert good.requirement.startswith("Required: ")
    number = bullets["Wrote unit tests that cut regressions by 30%"]
    assert not number.accepted and "45%" in number.problems[0]
    lead = bullets["Organised weekly demos for the team"]
    assert (
        not lead.accepted
        and any("Kubernetes" in p for p in lead.problems)
        and any("leadership" in p for p in lead.problems)
    )
    google = bullets["Stored stock levels in PostgreSQL and built dashboards"]
    assert not google.accepted and "Google" in google.problems[0]
    assert "Trained a CNN in PyTorch on 10,000 images" not in bullets  # unchanged → no change
    summary = next(c for c in result.changes if c.kind == "summary")
    assert summary.accepted and summary.original == "Graduate software engineer focused on backend services."
    assert result.generation == "complete" and result.model == "test-model"


def test_model_unavailable_keeps_emphasis_changes():
    llm = make_llm(models=["test-model"], down=True)
    _, result = plan(llm=llm)
    assert result.generation == "partial"
    assert "Could not connect to Ollama" in " ".join(result.notes)
    assert {c.kind for c in result.changes} <= {
        "skills_order",
        "projects_order",
        "bullet_order",
        "section_order",
    }


def test_assemble_applies_only_accepted_changes():
    llm = make_llm(models=["test-model"], chat_replies=replies())
    p, result = plan(llm=llm)
    order = master_section_order(p, RESUME_TEXT)
    assert order == ["summary", "experience", "projects", "education", "skills", "languages"]
    tailored = assemble(p, result.changes, order)
    master = assemble(p, result.changes, order, apply=False)
    exp_t = next(s for s in tailored.sections if s.key == "experience").entries[0]
    exp_m = next(s for s in master.sections if s.key == "experience").entries[0]
    assert exp_t.bullets[0] == "Built REST services with Python and FastAPI for internal reporting"
    assert "Wrote unit tests that cut regressions by 30%" in exp_t.bullets  # blocked change not applied
    assert exp_m.bullets == p.experience[0].highlights
    assert exp_t.dates == exp_m.dates == "Jun 2024 – Sep 2024"
    assert exp_t.title == "AI Engineering Intern" and exp_t.subtitle == "Northwind Analytics"
    assert [s.key for s in tailored.sections][:3] == ["summary", "skills", "education"]
    assert "Kubernetes" not in tailored.plain_text() and "Kubernetes" not in master.plain_text()
    # Rejecting a change restores the original.
    for c in result.changes:
        c.accepted = False
    assert assemble(p, result.changes, order).model_dump() == master.model_dump()
