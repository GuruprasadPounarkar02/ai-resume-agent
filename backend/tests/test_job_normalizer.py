from __future__ import annotations

from datetime import UTC, date, datetime

import pytest

from app.services import job_normalizer as norm


def test_html_to_text_keeps_paragraphs_and_bullets():
    text = norm.html_to_text(
        "<h2>About</h2><p>We build&nbsp;tools.</p><ul><li>Python</li><li>SQL</li></ul>"
        "<script>alert(1)</script><style>p{}</style>"
    )
    assert text == "About\n\nWe build tools.\n\n• Python\n• SQL"


def test_html_to_text_decodes_entity_encoded_html():
    assert norm.html_to_text("&lt;p&gt;Hello &amp;amp; welcome&lt;/p&gt;") == "Hello & welcome"


@pytest.mark.parametrize(
    ("title", "level"),
    [
        ("Software Engineering Intern", "internship"),
        ("Werkstudent Softwareentwicklung (m/w/d)", "internship"),
        ("Graduate Software Engineer 2027", "graduate"),
        ("Junior Python Developer", "junior"),
        ("Jr. Data Engineer", "junior"),
        ("Entry-Level Machine Learning Engineer", "entry_level"),
        ("Trainee Developer", "entry_level"),
        ("Senior Backend Engineer", "senior"),
        ("Staff ML Engineer", "senior"),
        ("Engineering Manager, Platform", "senior"),
        ("Software Engineer III", "senior"),
        ("Software Engineer II", "mid"),
        ("Associate Software Engineer", "entry_level"),
        ("AI Engineer", "unknown"),
    ],
)
def test_detect_level_from_title(title, level):
    assert norm.detect_level(title, "")[0] == level


def test_detect_level_uses_years_only_when_title_is_silent():
    assert norm.detect_level("Python Developer", "You have 5+ years of professional experience.")[:2] == (
        "senior",
        "asks for 5+ years of experience",
    )
    assert norm.detect_level("Python Developer", "1-2 years of Python experience")[0] == "entry_level"
    # The title wins over the description.
    assert norm.detect_level("Graduate Developer", "5+ years of experience")[0] == "graduate"
    # Years not tied to experience are ignored.
    assert norm.years_required("We have been around for 10 years.") is None


@pytest.mark.parametrize(
    ("location", "hint", "country"),
    [
        ("London, England, United Kingdom", "", "United Kingdom"),
        ("Bengaluru", "", "India"),
        ("München", "", "Germany"),
        ("Remote", "gb", "United Kingdom"),
        ("Somewhere", "", ""),
        ("Dublin", "IE", "Ireland"),
    ],
)
def test_detect_country(location, hint, country):
    assert norm.detect_country(location, hint) == country


def test_work_mode_is_only_set_when_stated():
    assert norm.detect_work_mode("remote", "Dev", "", "") == "remote"
    assert norm.detect_work_mode("on-site", "Dev", "", "") == "onsite"
    assert norm.detect_work_mode("", "Dev (Hybrid)", "London", "") == "hybrid"
    assert norm.detect_work_mode("", "Dev", "Remote - UK", "") == "remote"
    assert norm.detect_work_mode("", "Dev", "London", "This is a fully remote role.") == "remote"
    assert norm.detect_work_mode("", "Dev", "London", "Great team. Python.") == ""


def test_remote_scope():
    assert norm.remote_scope("Worldwide", "") == "worldwide"
    assert norm.remote_scope("Europe", "") == "europe"
    assert norm.remote_scope("UK", "United Kingdom") == "europe"
    assert norm.remote_scope("USA only", "United States") == "other"


def test_visa_mentions_are_quoted_not_inferred():
    text = "We love Python. Visa sponsorship is available for this role! Apply now."
    assert norm.visa_mentions(text) == ["Visa sponsorship is available for this role!"]
    assert norm.visa_mentions("Applicants must have the right to work in the UK.") == [
        "Applicants must have the right to work in the UK."
    ]
    assert norm.visa_mentions("We love Python.") == []


def test_dedup_key_ignores_suffixes_gender_markers_and_city_format():
    a = norm.dedup_key("Kranich Software GmbH", "Backend Developer (m/w/d)", "Berlin, Germany")
    b = norm.dedup_key("Kranich Software", "Backend Developer", "Berlin")
    assert a == b == "kranich software|backend developer|berlin"
    assert norm.dedup_key("Acme Ltd", "Dev", "Remote, UK").endswith("|remote")


def test_role_matcher():
    matcher = norm.RoleMatcher.from_preferences(
        ["Software Engineer", "Machine Learning Engineer", "Full-Stack Developer"], ["FastAPI"]
    )
    assert matcher.matches("Graduate Software Engineer")
    assert matcher.matches("ML Engineer Intern")
    assert matcher.matches("Fullstack Developer")
    assert matcher.matches("Python / FastAPI Specialist")
    assert matcher.matches("Software Developer")  # subject + role noun
    assert not matcher.matches("Account Executive - France")
    assert not matcher.matches("Software Sales Manager")  # no role noun
    assert norm.RoleMatcher.from_preferences([], []).matches("Anything")


def test_salary_text_and_dates():
    assert norm.salary_text(28000, 32000, "GBP", "a year") == "£28,000 – £32,000 a year"
    assert norm.salary_text(30000, None, "EUR", "", estimate=True) == "€30,000 (estimate)"
    assert norm.salary_text(None, None, "GBP") == ""
    assert norm.parse_datetime(1792353656) == datetime.fromtimestamp(1792353656, tz=UTC)
    assert norm.parse_datetime(1788199939703).year == 2026  # milliseconds
    assert norm.parse_datetime("16/10/2026") == datetime(2026, 10, 16, tzinfo=UTC)
    assert norm.parse_datetime("2026-10-15T09:30:00").tzinfo is not None
    assert norm.parse_date("2026-11-30") == date(2026, 11, 30)
    assert norm.parse_datetime("not a date") is None
