"""A fictional candidate and job for tailoring tests."""

from __future__ import annotations

import json

from app.schemas.candidate import (
    CandidateProfileData,
    Contact,
    Education,
    Experience,
    Language,
    Project,
    Skill,
)

RESUME_TEXT = """Alex Morgan
alex.morgan@example.com | +44 7700 900123 | Swansea, UK
SUMMARY
Graduate software engineer focused on backend services.
EXPERIENCE
AI Engineering Intern, Northwind Analytics
Jun 2024 - Sep 2024
• Built REST services for internal reporting
• Wrote unit tests that cut regressions by 30%
• Organised weekly demos for the team
PROJECTS
Image classifier
• Trained a CNN in PyTorch on 10,000 images
Inventory tracker
• Stored stock levels in PostgreSQL and built dashboards
EDUCATION
MSc Computer Science, Example University
Sep 2024 - Sep 2025
SKILLS
Python, FastAPI, PostgreSQL, Docker, PyTorch, Git
"""


def skill(name, category, sections, *, verified=True, user=False):
    return Skill(
        name=name,
        category=category,
        verified=verified,
        user_confirmed=user,
        found_in_sections=sections,
        source_section=sections[0] if sections else None,
        evidence=f"{name} line" if verified else None,
        origin="user" if user and not verified else "resume",
    )


def profile() -> CandidateProfileData:
    return CandidateProfileData(
        full_name="Alex Morgan",
        headline="Graduate software engineer",
        summary="Graduate software engineer focused on backend services.",
        contact=Contact(email="alex.morgan@example.com", phone="+44 7700 900123", location="Swansea, UK"),
        skills=[
            skill("Git", "tool", ["Skills"]),
            skill("PyTorch", "ml_ai", ["Projects", "Skills"]),
            skill("Python", "programming_language", ["Experience", "Skills"]),
            skill("FastAPI", "framework", ["Experience", "Skills"]),
            skill("PostgreSQL", "database", ["Projects", "Skills"]),
            skill("Docker", "cloud_devops", ["Skills"]),
            skill("Kubernetes", "cloud_devops", [], verified=False),  # AI guess, never confirmed
            skill("Terraform", "cloud_devops", [], verified=False, user=True),  # confirmed by the user
        ],
        experience=[
            Experience(
                employer="Northwind Analytics",
                job_title="AI Engineering Intern",
                start_date="Jun 2024",
                end_date="Sep 2024",
                technologies=["Python", "FastAPI"],
                highlights=[
                    "Built REST services for internal reporting",
                    "Wrote unit tests that cut regressions by 30%",
                    "Organised weekly demos for the team",
                ],
                verified=True,
            )
        ],
        projects=[
            Project(
                name="Image classifier",
                technologies=["PyTorch"],
                highlights=["Trained a CNN in PyTorch on 10,000 images"],
                verified=True,
            ),
            Project(
                name="Inventory tracker",
                technologies=["PostgreSQL"],
                highlights=["Stored stock levels in PostgreSQL and built dashboards"],
                verified=True,
            ),
        ],
        education=[
            Education(
                institution="Example University",
                qualification="MSc",
                field_of_study="Computer Science",
                start_date="Sep 2024",
                end_date="Sep 2025",
            )
        ],
        languages=[Language(language="English", proficiency="Fluent")],
    )


JOB_DESCRIPTION = """About us
Harbour Analytics builds reporting tools.

What you'll do
• Build REST APIs in Python and FastAPI
• Work with our data team on PostgreSQL databases

Requirements
• Strong Python skills
• Experience with FastAPI
• Experience with SQL
• Docker

Nice to have
• PyTorch
• Kubernetes
"""

# Replies the fake model gives, in call order: experience entry, then each relevant project, then the summary.
EXPERIENCE_REPLY = {
    "bullets": [
        {"index": 0, "text": "Built REST services with Python and FastAPI for internal reporting"},  # fine
        {"index": 1, "text": "Wrote unit tests that cut regressions by 45%"},  # invents a number
        {"index": 2, "text": "Led weekly demos for the team on Kubernetes"},  # leadership + new skill
    ]
}
CLASSIFIER_REPLY = {
    "bullets": [{"index": 0, "text": "Trained a CNN in PyTorch on 10,000 images"}]
}  # unchanged
INVENTORY_REPLY = {
    "bullets": [{"index": 0, "text": "Stored stock levels in PostgreSQL and built dashboards for Google"}]
}
SUMMARY_REPLY = {
    "summary": "Graduate software engineer with an MSc in Computer Science who builds backend services "
    "in Python, FastAPI and PostgreSQL."
}


def replies() -> list[str]:
    return [json.dumps(r) for r in (EXPERIENCE_REPLY, CLASSIFIER_REPLY, INVENTORY_REPLY, SUMMARY_REPLY)]
