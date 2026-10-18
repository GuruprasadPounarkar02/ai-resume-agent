"""Builders for fictional test resumes. No real personal data is used anywhere."""

from __future__ import annotations

import io
import json

import pymupdf
from docx import Document

RESUME_LINES = [
    "Alex Morgan",
    "Swansea, United Kingdom | alex.morgan@example.com | +44 7700 900123",
    "linkedin.com/in/alex-morgan-dev | github.com/alexmorgan-dev",
    "",
    "PROFILE",
    "Graduate software engineer focused on Python, FastAPI and applied machine learning.",
    "",
    "EDUCATION",
    "MSc Advanced Computer Science, Example University (2024 - 2025)",
    "Distinction. Dissertation on retrieval-augmented generation.",
    "",
    "EXPERIENCE",
    "AI Engineering Intern, Northwind Analytics (Jun 2024 - Sep 2024)",
    "- Built a FastAPI service exposing a PyTorch text classifier.",
    "- Reduced manual tagging time by 40% using an NLP pipeline.",
    "",
    "PROJECTS",
    "Resume Matcher - Python, Docker, PostgreSQL",
    "- Matched job descriptions to resumes using scikit-learn TF-IDF.",
    "",
    "SKILLS",
    "Languages: Python, TypeScript, SQL",
    "Frameworks: FastAPI, React, Pandas",
    "Tools: Git, Docker, AWS",
    "",
    "CERTIFICATIONS",
    "AWS Certified Cloud Practitioner (2024)",
]
RESUME_TEXT = "\n".join(RESUME_LINES)


def make_pdf(lines: list[str] | None = None) -> bytes:
    doc = pymupdf.open()
    page = doc.new_page()
    y = 50
    for line in lines or RESUME_LINES:
        page.insert_text((50, y), line, fontsize=10)
        y += 14
    data = doc.tobytes()
    doc.close()
    return data


def make_scanned_pdf() -> bytes:
    """A PDF containing only an image, like a scanned page."""
    doc = pymupdf.open()
    page = doc.new_page()
    pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 200, 100), False)
    pix.set_rect(pix.irect, (240, 240, 240))
    page.insert_image(pymupdf.Rect(50, 50, 450, 250), pixmap=pix)
    data = doc.tobytes()
    doc.close()
    return data


def make_encrypted_pdf() -> bytes:
    doc = pymupdf.open()
    page = doc.new_page()
    for i, line in enumerate(RESUME_LINES):
        page.insert_text((50, 50 + i * 14), line, fontsize=10)
    data = doc.tobytes(encryption=pymupdf.PDF_ENCRYPT_AES_256, owner_pw="owner", user_pw="secret")
    doc.close()
    return data


def make_docx(with_table: bool = True) -> bytes:
    document = Document()
    document.sections[0].header.paragraphs[0].text = "Alex Morgan | alex.morgan@example.com"
    for line in RESUME_LINES[3:20]:
        document.add_paragraph(line)
    if with_table:
        table = document.add_table(rows=2, cols=2)
        table.cell(0, 0).text = "SKILLS"
        table.cell(0, 1).text = "Python, FastAPI, Docker"
        table.cell(1, 0).text = "CERTIFICATIONS"
        table.cell(1, 1).text = "AWS Certified Cloud Practitioner (2024)"
    buf = io.BytesIO()
    document.save(buf)
    return buf.getvalue()


def llm_reply(**overrides) -> str:
    """A plausible model reply for RESUME_TEXT."""
    data = {
        "full_name": "Alex Morgan",
        "headline": "Graduate software engineer",
        "location": "Swansea, United Kingdom",
        "summary": "Graduate software engineer focused on Python, FastAPI and applied machine learning.",
        "education": [
            {
                "institution": "Example University",
                "qualification": "MSc",
                "field_of_study": "Advanced Computer Science",
                "start_date": "2024",
                "end_date": "2025",
                "grade": "Distinction",
                "highlights": ["Dissertation on retrieval-augmented generation."],
            }
        ],
        "experience": [
            {
                "employer": "Northwind Analytics",
                "job_title": "AI Engineering Intern",
                "start_date": "Jun 2024",
                "end_date": "Sep 2024",
                "highlights": [
                    "Built a FastAPI service exposing a PyTorch text classifier.",
                    "Reduced manual tagging time by 40% using an NLP pipeline.",
                ],
            }
        ],
        "projects": [
            {
                "name": "Resume Matcher",
                "technologies": ["Python", "Docker", "PostgreSQL"],
                "highlights": ["Matched job descriptions to resumes using scikit-learn TF-IDF."],
            }
        ],
        "skills": [
            {"name": "Python", "category": "programming_language"},
            {"name": "FastAPI", "category": "framework"},
            {"name": "Docker", "category": "tool"},
        ],
        "certifications": [{"name": "AWS Certified Cloud Practitioner", "date": "2024"}],
        "achievements": [],
        "languages": [],
    }
    data.update(overrides)
    return json.dumps(data)


# A fictional resume laid out the way many PDF exports look: contact details on the name
# line, wrapped and hyphenated lines, "◦" bullets, "Label: items" skills, dates at the
# end of entry lines, and technologies lines under each role and project.
WRAPPED_RESUME = """Jordan Lee jordan.lee@example.com
Manchester, United Kingdom +44-7700900456
linkedin.com/in/jordan-lee-ml
github.com/jordanlee-ml
Professional Summary
Machine learning engineer with experience deploying NLP systems in pro-
duction. Working knowledge of PyTorch and spaCy, with results in Computer
Vision (91% accuracy).
Education
Example University (City Campus), Leeds, UK Jan 2025 – May 2026
MSc in Data Science
Relevant Coursework: Machine Learning, Deep Learning, Natural Language Processing, Computer
Vision, Data Analytics
Northfield Institute of Technology, Pune, India Aug 2019 – Jun 2023
Bachelor of Engineering in Computer Science
Technical Skills
Programming Languages: Python, Java, C++
ML Frameworks: PyTorch, TensorFlow, scikit-learn
NLP & Vision: spaCy, NLTK, OpenCV, LSTM, CNN, Trans-
former architectures
Databases: MongoDB, SQL
Experience
Northwind Labs, Pune, India Jan 2021 – Dec 2021
AI Intern
Key technologies: Python, spaCy, NLTK, REST API
◦Engineered an NLP-powered chatbot using spaCy and NLTK for intent classification, reducing
manual query resolution time by 40% across 3 production modules.
◦Built a text-preprocessing pipeline with NLTK, improving downstream model F1-score by 15%.
Lee Crafts Online Store Mar 2025 – Present
Founder & Developer
Technologies: Next.js 14, React, Node.js, MongoDB Atlas, Vercel
◦Built and shipped a production e-commerce platform processing real payments with a verified
payment integration.
Projects
Sign Language Translator Using CNN–LSTM Apr 2025 – Sep 2025
Technologies: Python, PyTorch, OpenCV, NumPy
◦Designed a hybrid CNN–LSTM model for gesture recognition across video frames, achieving 91%
classification accuracy.
◦Built an OpenCV hand-tracking pipeline, cutting preprocessing time by 35%.
Smart Irrigation Controller Jan 2022 – Apr 2022
Technologies: Python, Raspberry Pi, scikit-learn
◦Built a soil-moisture prediction model that drives valve control on a Raspberry Pi.
Certifications
◦AWS Certified Cloud Practitioner Sep 2026
◦Introduction to Artificial Intelligence Aug 2024"""
