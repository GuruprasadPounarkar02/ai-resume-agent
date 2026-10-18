"""Plain-text helpers: cleaning, term matching and resume section detection."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from functools import lru_cache

_DASHES = dict.fromkeys(map(ord, "‐‑‒–—―−"), "-")
_QUOTES = {ord("‘"): "'", ord("’"): "'", ord("“"): '"', ord("”"): '"'}


def clean_extracted_text(text: str) -> str:
    """Normalise text pulled from a document while keeping its line structure."""
    text = unicodedata.normalize("NFKC", text).replace("\x00", "")
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\t", " ")
    lines = [re.sub(r"[   ​]+", " ", line).strip() for line in text.split("\n")]
    text = "\n".join(lines)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def normalise(text: str) -> str:
    """Lower-case comparison form: unified dashes/quotes, collapsed whitespace."""
    text = unicodedata.normalize("NFKC", text).translate(_DASHES).translate(_QUOTES)
    return " ".join(text.lower().split())


def meaningful_char_count(text: str) -> int:
    return sum(ch.isalnum() for ch in text)


@lru_cache(maxsize=4096)
def term_pattern(term: str) -> re.Pattern[str]:
    """Match ``term`` as a whole token, so "Java" does not match "JavaScript" and
    "C++", "C#" or "Node.js" still match despite their punctuation."""
    escaped = re.escape(normalise(term)).replace("\\ ", " ").replace(" ", r"[\s\-]+")
    return re.compile(rf"(?<![a-z0-9]){escaped}(?![a-z0-9+#])")


def contains_term(text_normalised: str, term: str) -> bool:
    term = term.strip()
    return bool(term) and bool(term_pattern(term).search(text_normalised))


# --------------------------------------------------------------------------- sections

SECTION_HEADINGS: dict[str, str] = {
    "summary": "Summary",
    "professional summary": "Summary",
    "profile": "Summary",
    "personal profile": "Summary",
    "about me": "Summary",
    "objective": "Summary",
    "career objective": "Summary",
    "education": "Education",
    "academic background": "Education",
    "academic qualifications": "Education",
    "qualifications": "Education",
    "experience": "Experience",
    "work experience": "Experience",
    "professional experience": "Experience",
    "employment": "Experience",
    "employment history": "Experience",
    "work history": "Experience",
    "internships": "Experience",
    "internship": "Experience",
    "projects": "Projects",
    "academic projects": "Projects",
    "personal projects": "Projects",
    "key projects": "Projects",
    "selected projects": "Projects",
    "skills": "Skills",
    "technical skills": "Skills",
    "key skills": "Skills",
    "core skills": "Skills",
    "core competencies": "Skills",
    "technologies": "Skills",
    "tech stack": "Skills",
    "certifications": "Certifications",
    "certificates": "Certifications",
    "licenses & certifications": "Certifications",
    "courses": "Certifications",
    "achievements": "Achievements",
    "awards": "Achievements",
    "honours": "Achievements",
    "honors": "Achievements",
    "honours & awards": "Achievements",
    "awards & achievements": "Achievements",
    "accomplishments": "Achievements",
    "languages": "Languages",
    "publications": "Publications",
    "interests": "Interests",
    "hobbies": "Interests",
    "volunteering": "Volunteering",
    "volunteer experience": "Volunteering",
    "leadership": "Leadership",
    "contact": "Contact",
}


def heading_for(line: str) -> str | None:
    """Return the canonical section name if ``line`` looks like a section heading."""
    raw = line.strip()
    if not raw or len(raw) > 45:
        return None
    key = re.sub(r"[^a-z& ]", "", normalise(raw).rstrip(":")).strip()
    key = re.sub(r"\s+", " ", key.replace(" and ", " & "))
    return SECTION_HEADINGS.get(key)


@dataclass(frozen=True)
class ResumeLines:
    """Resume text split into lines, each tagged with the section it belongs to."""

    lines: tuple[str, ...]
    normalised: tuple[str, ...]
    sections: tuple[str, ...]
    full_normalised: str

    @classmethod
    def from_text(cls, text: str) -> ResumeLines:
        lines, norm, sections = [], [], []
        current = "Header"
        for line in text.split("\n"):
            line = line.strip()
            if not line:
                continue
            heading = heading_for(line)
            if heading:
                current = heading
            lines.append(line)
            norm.append(normalise(line))
            sections.append(current)
        return cls(tuple(lines), tuple(norm), tuple(sections), normalise(text))

    def find_all(self, term: str) -> list[tuple[str, str]]:
        """Every (line, section) containing ``term`` as a whole token. Terms the PDF wrapped
        across two lines ("Trans-" / "former") are found by also checking each line joined
        with the next."""
        if not term.strip():
            return []
        pattern = term_pattern(term.strip())
        hits = [
            (line[:300], section)
            for line, norm, section in zip(self.lines, self.normalised, self.sections, strict=True)
            if pattern.search(norm)
        ]
        if hits:
            return hits
        for i in range(len(self.lines) - 1):
            if self.sections[i] != self.sections[i + 1]:
                continue
            first, second = self.normalised[i], self.normalised[i + 1]
            joined = [f"{first} {second}"]
            if first.endswith("-"):
                joined += [first[:-1] + second, first + second]
            if any(pattern.search(j) for j in joined):
                hits.append((f"{self.lines[i]} {self.lines[i + 1]}"[:300], self.sections[i]))
        return hits

    def find(self, term: str) -> tuple[str, str] | None:
        """First (line, section) containing ``term`` as a whole token."""
        if not term.strip():
            return None
        pattern = term_pattern(term.strip())
        for line, norm, section in zip(self.lines, self.normalised, self.sections, strict=True):
            if pattern.search(norm):
                return line[:300], section
        # Fall back to a match across line breaks (e.g. names wrapped by the PDF).
        if pattern.search(self.full_normalised):
            return term.strip()[:300], "Unknown"
        return None
