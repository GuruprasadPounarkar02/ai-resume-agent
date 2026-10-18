"""Rule-based section reading and the section-by-section extraction pipeline."""

from __future__ import annotations

import json

from app.services import profile_extractor as pe
from app.services import resume_sections as rs
from tests.conftest import make_llm
from tests.resume_fixtures import WRAPPED_RESUME

SECTIONS = rs.split_sections(WRAPPED_RESUME)


def test_split_sections_finds_every_heading():
    assert list(SECTIONS) == [
        "Header", "Summary", "Education", "Skills", "Experience", "Projects", "Certifications",
    ]  # fmt: skip
    assert SECTIONS["Header"][0] == "Jordan Lee jordan.lee@example.com"


def test_dehyphenation_keeps_real_compounds():
    assert rs.join_wrapped("deploying systems in pro-", "duction.") == "deploying systems in production."
    assert rs.join_wrapped("enabling real-", "time inference") == "enabling real-time inference"
    assert rs.join_wrapped("Built a model", "that works") == "Built a model that works"


def test_summary_is_copied_and_unwrapped():
    summary = rs.reflow_paragraph(SECTIONS["Summary"])
    assert summary.startswith(
        "Machine learning engineer with experience deploying NLP systems in production."
    )
    assert "Computer Vision (91% accuracy)." in summary


def test_bullets_are_rejoined_but_entries_stay_separate():
    rows = rs.reflow_bullets(SECTIONS["Experience"])
    assert rows[0] == "Northwind Labs, Pune, India Jan 2021 – Dec 2021"
    assert rows[3].startswith("• Engineered an NLP-powered chatbot")
    assert rows[3].endswith("across 3 production modules.")
    assert "Lee Crafts Online Store Mar 2025 – Present" in rows


def test_skills_from_labelled_lines():
    skills = dict(rs.skills_from_section(SECTIONS["Skills"]))
    assert skills["Python"] == "programming_language"
    assert skills["PyTorch"] == "ml_ai"
    assert skills["MongoDB"] == "database"
    assert "Transformer architectures" in skills  # rejoined across the line break
    assert "Programming Languages" not in skills  # labels are not skills


def test_split_items_respects_parentheses():
    assert rs.split_items("AWS (EC2, S3), Docker; Git | Linux") == ["AWS (EC2, S3)", "Docker", "Git", "Linux"]


def test_technologies_lines():
    assert rs.technologies_from_lines(SECTIONS["Experience"]) == [
        "Python", "spaCy", "NLTK", "REST API", "Next.js 14", "React", "Node.js", "MongoDB Atlas", "Vercel",
    ]  # fmt: skip


def test_heuristic_entries():
    jobs = rs.heuristic_experience(SECTIONS["Experience"])
    assert [(j["employer"], j["job_title"], j["start_date"], j["end_date"]) for j in jobs] == [
        ("Northwind Labs", "AI Intern", "Jan 2021", "Dec 2021"),
        ("Lee Crafts Online Store", "Founder & Developer", "Mar 2025", "Present"),
    ]
    assert jobs[0]["location"] == "Pune, India"
    assert len(jobs[0]["highlights"]) == 2

    projects = rs.heuristic_projects(SECTIONS["Projects"])
    assert [p["name"] for p in projects] == [
        "Sign Language Translator Using CNN–LSTM",
        "Smart Irrigation Controller",
    ]

    education = rs.heuristic_education(SECTIONS["Education"])
    assert [e["qualification"] for e in education] == [
        "MSc in Data Science",
        "Bachelor of Engineering in Computer Science",
    ]
    assert education[0]["highlights"] == [
        "Relevant Coursework: Machine Learning, Deep Learning, Natural Language Processing, Computer "
        "Vision, Data Analytics"
    ]

    certs = rs.heuristic_certifications(SECTIONS["Certifications"])
    assert certs[0] == {"name": "AWS Certified Cloud Practitioner", "date": "Sep 2026"}


def test_name_and_location_from_header():
    assert pe.guess_name(WRAPPED_RESUME) == "Jordan Lee"
    assert pe.guess_location(SECTIONS["Header"], "Jordan Lee") == "Manchester, United Kingdom"


def test_extract_profile_asks_one_section_at_a_time():
    seen: list[dict] = []
    llm = make_llm(by_schema={"education": [], "experience": [], "projects": []}, seen=seen)
    pe.extract_profile(llm, WRAPPED_RESUME, max_chars=50_000, timeout=5)
    asked = [list(call["format"]["properties"]) for call in seen]
    assert asked == [["education"], ["experience"], ["projects"]]
    experience_prompt = seen[1]["messages"][1]["content"]
    assert "Northwind Labs" in experience_prompt
    assert "Example University" not in experience_prompt  # only the Experience section is sent
    assert "• Engineered an NLP-powered chatbot" in experience_prompt  # bullets rejoined for the model


def test_empty_model_answers_are_filled_by_layout_rules():
    """What happened with a small model: it returned no experience or projects at all."""
    llm = make_llm(by_schema={"education": [], "experience": [], "projects": []})
    result = pe.extract_profile(llm, WRAPPED_RESUME, max_chars=50_000, timeout=5)
    profile = pe.annotate(result.profile, WRAPPED_RESUME)

    assert result.errors == [] and result.model_used
    assert profile.full_name == "Jordan Lee"
    assert profile.contact.location == "Manchester, United Kingdom"
    assert profile.summary.startswith("Machine learning engineer")
    assert [x.job_title for x in profile.experience] == ["AI Intern", "Founder & Developer"]
    assert all(x.verified and not x.warnings for x in profile.experience)
    assert [p.name for p in profile.projects] == [
        "Sign Language Translator Using CNN–LSTM",
        "Smart Irrigation Controller",
    ]
    assert [e.qualification for e in profile.education] == [
        "MSc in Data Science",
        "Bachelor of Engineering in Computer Science",
    ]
    assert profile.education[1].field_of_study == "Computer Science"
    assert len(profile.certifications) == 2
    skills = {s.name: s for s in profile.skills}
    assert skills["Transformer architectures"].verified  # found across the wrapped line
    assert "Raspberry Pi" in skills and skills["Raspberry Pi"].source_section == "Projects"
    assert all(s.verified for s in profile.skills), [s.name for s in profile.skills if not s.verified]


def test_model_entries_are_kept_and_completed():
    reply = {
        "experience": [
            # Good field assignment, but the model left out dates and paraphrased a bullet.
            {"employer": "Northwind Labs", "job_title": "AI Intern", "highlights": ["Made a chatbot."]},
        ],
        "projects": [],
        "education": [{"institution": "Example University (City Campus)", "qualification": ""}],
    }
    result = pe.extract_profile(make_llm(by_schema=reply), WRAPPED_RESUME, max_chars=50_000, timeout=5)
    jobs = result.profile.experience
    assert len(jobs) == 2  # the missed role is added from the layout rules
    assert jobs[0].start_date == "Jan 2021" and jobs[0].end_date == "Dec 2021"
    assert jobs[0].highlights[0].startswith("Engineered an NLP-powered chatbot")  # verbatim bullets win
    assert result.profile.education[0].qualification == "MSc in Data Science"


def test_invented_languages_and_achievements_are_dropped():
    text = WRAPPED_RESUME + "\nLanguages\nHindi (fluent)\nAchievements\n◦Won the Example Hackathon 2024"
    reply = {
        "education": [], "experience": [], "projects": [],
        "languages": [{"language": "Hindi", "proficiency": "fluent"}, {"language": "English"}],
        "achievements": ["Won the Example Hackathon 2024", "Named employee of the year at Globex"],
    }  # fmt: skip
    profile = pe.extract_profile(make_llm(by_schema=reply), text, max_chars=50_000, timeout=5).profile
    assert [lang.language for lang in profile.languages] == ["Hindi"]
    assert profile.achievements == ["Won the Example Hackathon 2024"]


def test_stops_asking_after_ollama_is_unreachable():
    seen: list[dict] = []
    result = pe.extract_profile(make_llm(down=True, seen=seen), WRAPPED_RESUME, max_chars=50_000, timeout=5)
    assert len(result.errors) == 1 and "Education" in result.errors[0]
    assert result.model_used is False
    assert len(result.profile.experience) == 2  # still recovered by rules


def test_one_failing_section_keeps_the_others():
    replies = [json.dumps({"education": []}), "garbage", "garbage", json.dumps({"projects": []})]
    result = pe.extract_profile(make_llm(chat_replies=replies), WRAPPED_RESUME, max_chars=50_000, timeout=5)
    assert len(result.errors) == 1 and result.errors[0].startswith("Experience:")
    assert result.model_used
    assert len(result.profile.experience) == 2


def test_resume_without_headings_uses_one_whole_resume_call():
    seen: list[dict] = []
    text = "Sam Example\nsam@example.com\nI build Python services and like FastAPI."
    pe.extract_profile(make_llm(chat_replies=["{}"], seen=seen), text, max_chars=50_000, timeout=5)
    assert len(seen) == 1 and "experience" in seen[0]["format"]["properties"]


def test_model_name_with_spaces_is_rejected():
    import pytest
    from pydantic import ValidationError

    from app.config import Settings

    with pytest.raises(ValidationError, match="single model name"):
        Settings(_env_file=None, ollama_model="qwen2.5:7buvicorn app.main:app --reload")
    assert Settings(_env_file=None, ollama_model=" qwen2.5:7b ").ollama_model == "qwen2.5:7b"
