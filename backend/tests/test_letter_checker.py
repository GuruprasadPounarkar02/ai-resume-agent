from __future__ import annotations

from app.services.claim_validator import SkillVocabulary
from app.services.letter_checker import check_letter, check_sentence, split_sentences

SOURCE = """Alex Morgan
AI Engineering Intern, Northwind Analytics
Built REST services in Python and FastAPI for internal reporting
Wrote unit tests that cut regressions by 30%
MSc Computer Science, Example University
"""
LISTING = "Graduate Python Developer at Harbour Analytics. Kubernetes is a plus. We have 12 teams."
VOCAB = SkillVocabulary.build(["Python", "FastAPI", "Kubernetes", "Snowflake"])
ARGS = dict(
    source=SOURCE,
    listing=LISTING,
    vocab=VOCAB,
    candidate_skills={"Python", "FastAPI"},
    allowed_names=["Harbour Analytics", "Northwind Analytics", "Alex Morgan"],
    edu_rank=3,
)


def problems(sentence: str) -> list[str]:
    return check_sentence(sentence, **ARGS)


def test_supported_sentences_pass():
    assert problems("I built REST services in Python and FastAPI at Northwind Analytics.") == []
    assert problems("My unit tests cut regressions by 30%.") == []
    assert problems("Harbour Analytics has 12 teams working on reporting.") == []
    assert problems("I completed my MSc in Computer Science at Example University.") == []


def test_new_skill_claims_are_caught_but_learning_is_fine():
    assert "Kubernetes" in " ".join(problems("I have deployed services with Kubernetes."))
    assert problems("I am keen to learn Kubernetes.") == []
    # Talking about the job, not claiming the skill.
    assert problems("Your team uses Kubernetes.") == []


def test_numbers_amounts_leadership_degrees_and_names():
    assert "45" in " ".join(problems("My tests cut regressions by 45%."))
    assert "dozens" in " ".join(problems("I wrote dozens of services."))
    assert "leadership" in " ".join(problems("I led the reporting team."))
    assert "degree" in " ".join(problems("I hold a PhD in machine learning."))
    assert "Contoso" in " ".join(problems("I also built tools for Contoso."))
    # The first word of a sentence is capitalised anyway.
    assert problems("Reporting tools are what I enjoy building.") == []


def test_split_sentences():
    text = "First one. Second one!\n\n[Add a line.] Third? Yes."
    assert split_sentences(text) == ["First one.", "Second one!", "[Add a line.]", "Third?", "Yes."]


def test_check_letter_kinds():
    body = (
        "I am writing to express my interest in this role. "
        "[Say why you like the company.] "
        "I have five years of Kubernetes experience."
    )
    issues = check_letter("Dear Hiring Manager,", body, "Kind regards,", **ARGS)
    kinds = [(i.kind, i.sentence[:12]) for i in issues]
    assert ("style", "I am writing") in kinds
    assert ("placeholder", "[Say why you") in kinds
    assert sum(1 for i in issues if i.kind == "unsupported") >= 2  # amount word + skill
    assert any(i.kind == "style" and "short" in i.message for i in issues)


def test_long_letter_warning():
    body = " ".join(["I built REST services in Python."] * 80)
    issues = check_letter("Dear Hiring Manager,", body, "Kind regards,", **ARGS)
    assert any("long" in i.message for i in issues)
    assert not [i for i in issues if i.kind == "unsupported"]


def test_hopes_are_not_cover_for_claims():
    assert problems("I am looking forward to applying my Kubernetes experience.") != []
    assert problems("I would like to gain experience with Kubernetes.") == []
    assert problems("I have not used Kubernetes yet, but I am keen to learn it.") == []
