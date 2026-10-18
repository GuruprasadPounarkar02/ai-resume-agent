"""Rule-based reading of resume sections (no AI).

Most resumes follow a handful of layouts: a heading per section, entries that start
with a line containing a date range, an optional "Technologies:" line, then bullet
points that the PDF wraps across several lines. The helpers here undo the wrapping
and pull out what can be read reliably without a model:

* the summary paragraph,
* skills written as ``Label: item, item, item``,
* technologies lines inside experience and projects,
* degree lines in education,
* and, as a fallback when the model returns nothing for a section, whole entries
  (header line → name and dates, bullets → highlights), copied verbatim.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from app.utils.text_processing import heading_for, normalise

BULLETS = "◦•▪●‣·*➢►✓–-"
_MONTH = r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?"
_DATE = rf"(?:{_MONTH}\s+\d{{4}}|\d{{1,2}}/\d{{4}}|(?:19|20)\d{{2}})"
DATE_RANGE_RE = re.compile(
    rf"\(?\b{_DATE}\s*(?:[-–—]|to)\s*(?:{_DATE}|present|current|now|ongoing)\b\)?", re.I
)
TRAILING_DATE_RE = re.compile(rf"[\s,(–-]*\b({_DATE})\)?\s*$", re.I)
TECH_LINE_RE = re.compile(
    r"^(?:key\s+)?(?:technologies|technology|tech\s*stack|stack|tools(?:\s+used)?|skills\s+used|built\s+with)"
    r"\s*[:\-–]\s*(.+)$",
    re.I,
)
DEGREE_RE = re.compile(
    r"^(?:m\.?sc|b\.?sc|m\.?a\b|b\.?a\b|b\.?eng|m\.?eng|b\.?e\b|m\.?e\b|b\.?tech|m\.?tech|mba|ph\.?d|"
    r"bachelor|master|doctor|diploma|associate|postgraduate|pgdip|pgcert|graduate\s+certificate|"
    r"a[- ]levels?|gcse|higher\s+secondary|hsc|ssc|foundation\s+degree|llb|llm\b|mphil|mres)",
    re.I,
)
# Hyphenated words at a line break where the hyphen is part of the word ("real-time").
_KEEP_HYPHEN = {
    "real", "multi", "end", "sub", "non", "pre", "post", "self", "well", "high", "low", "long", "short",
    "co", "cross", "full", "open", "semi", "fine", "state", "data", "user", "one", "two", "three",
    "front", "back", "top", "e", "first", "second", "third", "role", "rule", "large", "small", "deep",
    "web", "cloud", "client", "server", "test", "model", "team", "time", "cost", "zero", "in", "on",
    "off", "out", "up", "down", "hands", "decision", "problem", "detail", "results", "data-driven",
}  # fmt: skip
# Words that label a group of skills rather than being a skill themselves.
SKILL_LABEL_WORDS = {
    "programming languages", "languages", "frameworks", "libraries", "tools", "technologies", "skills",
    "technical skills", "databases", "core competencies", "soft skills", "platforms", "others", "other",
}  # fmt: skip


# --------------------------------------------------------------------------- splitting


def split_sections(text: str) -> dict[str, list[str]]:
    """Map section name → its lines (heading excluded), in document order.
    Lines before the first heading are under "Header"."""
    sections: dict[str, list[str]] = {}
    current = "Header"
    for raw in text.split("\n"):
        line = raw.strip()
        if not line:
            continue
        heading = heading_for(line)
        if heading:
            current = heading
            sections.setdefault(current, [])
            continue
        sections.setdefault(current, []).append(line)
    return sections


def is_bullet(line: str) -> bool:
    return len(line) > 1 and line[0] in BULLETS and not DATE_RANGE_RE.match(line)


def strip_bullet(line: str) -> str:
    return line[1:].strip() if is_bullet(line) else line.strip()


def join_wrapped(prev: str, cur: str) -> str:
    """Join a line the PDF wrapped, undoing end-of-line hyphenation ("pro-" + "duction")."""
    if prev.endswith("-") and len(prev) > 1 and prev[-2].isalpha() and cur[:1].islower():
        last_word = re.split(r"[\s/(]", prev[:-1])[-1].lower()
        return prev + cur if last_word in _KEEP_HYPHEN else prev[:-1] + cur
    return f"{prev} {cur}"


def reflow_paragraph(lines: list[str]) -> str:
    text = ""
    for line in lines:
        text = join_wrapped(text, line) if text else line
    return text.strip()


def reflow_bullets(lines: list[str]) -> list[str]:
    """Rejoin wrapped bullet points. Returns rows; bullet rows are prefixed with "• "."""
    rows: list[str] = []
    in_bullet = False
    for line in lines:
        if is_bullet(line):
            rows.append("• " + strip_bullet(line))
            in_bullet = True
            continue
        continues = (
            in_bullet
            and rows
            and not DATE_RANGE_RE.search(line)
            and not TECH_LINE_RE.match(line)
            and not rows[-1].rstrip().endswith((".", "!", "?"))
        )
        if continues:
            rows[-1] = join_wrapped(rows[-1], line)
        else:
            rows.append(line)
            in_bullet = False
    return rows


def section_text(lines: list[str]) -> str:
    """Section text with wrapped bullets rejoined — cleaner input for the model."""
    return "\n".join(reflow_bullets(lines))


# --------------------------------------------------------------------------- items


def split_items(text: str) -> list[str]:
    """Split a comma/semicolon/pipe list, ignoring commas inside parentheses."""
    items, depth, buf = [], 0, ""
    for ch in text:
        if ch in "([":
            depth += 1
        elif ch in ")]":
            depth = max(depth - 1, 0)
        if ch in ",;|•·" and depth == 0:
            items.append(buf)
            buf = ""
        else:
            buf += ch
    items.append(buf)
    out = []
    for item in items:
        item = item.strip().strip(".").strip()
        item = re.sub(r"^(?:and|&)\s+", "", item, flags=re.I)
        if item and len(item) <= 60 and len(item.split()) <= 6:
            out.append(item)
    return out


def category_for_label(label: str) -> str:
    lab = label.lower()
    if re.search(r"\bprogramming\b|\blanguages?\b|\bscripting\b", lab) and "spoken" not in lab:
        return "programming_language"
    if re.search(r"mlops|devops|cloud|deploy|infrastructure", lab):
        return "cloud_devops"
    if re.search(r"database|\bdbs?\b|storage", lab):
        return "database"
    if re.search(r"\b(ml|ai|nlp|llm|llms|vision|deep|machine|generative|genai|gen ai)\b", lab):
        return "ml_ai"
    if re.search(r"framework|librar|web|frontend|backend|front-end|back-end", lab):
        return "framework"
    if re.search(r"\btools?\b|platform|practice|methodolog", lab):
        return "tool"
    if re.search(r"\bdata\b|analytic|visuali", lab):
        return "data"
    if re.search(r"soft|interpersonal|professional", lab):
        return "soft"
    return "other"


def skills_from_section(lines: list[str]) -> list[tuple[str, str]]:
    """``(item, category)`` pairs from a Skills section written as "Label: a, b, c"."""
    rows: list[str] = []
    for line in lines:
        starts_new = is_bullet(line) or re.match(r"^[^:,]{2,40}:", line) or not rows
        if starts_new:
            rows.append(strip_bullet(line))
        else:
            rows[-1] = join_wrapped(rows[-1], line)

    found: list[tuple[str, str]] = []
    for row in rows:
        label, rest = "", row
        match = re.match(r"^([^:,]{2,40}):\s*(.*)$", row)
        if match:
            label, rest = match.group(1).strip(), match.group(2)
        category = category_for_label(label) if label else "other"
        for item in split_items(rest):
            if normalise(item) not in SKILL_LABEL_WORDS:
                found.append((item, category))
    return found


def technologies_from_lines(lines: list[str]) -> list[str]:
    """Items on "Technologies:" / "Key technologies:" lines (wrapped lines ending in "," rejoined)."""
    found: list[str] = []
    pending = ""
    for line in lines:
        if pending:
            pending = f"{pending} {line}"
        else:
            match = TECH_LINE_RE.match(strip_bullet(line))
            if not match:
                continue
            pending = match.group(1)
        if not pending.rstrip().endswith(","):
            found.extend(split_items(pending))
            pending = ""
    if pending:
        found.extend(split_items(pending))
    return list(dict.fromkeys(found))


# --------------------------------------------------------------------------- entries (fallback)


@dataclass
class RawEntry:
    head: str
    start: str = ""
    end: str = ""
    lines: list[str] = field(default_factory=list)  # non-bullet lines after the header
    bullets: list[str] = field(default_factory=list)
    technologies: list[str] = field(default_factory=list)


def _split_range(text: str) -> tuple[str, str]:
    parts = re.split(r"\s*(?:[-–—]|\bto\b)\s*", text.strip("() "), maxsplit=1, flags=re.I)
    return (parts[0].strip(), parts[1].strip() if len(parts) > 1 else "")


def entries_by_date_header(lines: list[str]) -> list[RawEntry]:
    """Group a section into entries that each start with a line containing a date range."""
    entries: list[RawEntry] = []
    for row in reflow_bullets(lines):
        if row.startswith("• "):
            if entries:
                entries[-1].bullets.append(row[2:].strip())
            continue
        match = DATE_RANGE_RE.search(row)
        if match:
            head = (row[: match.start()] + " " + row[match.end() :]).strip(" ,|–-·")
            start, end = _split_range(match.group(0))
            entries.append(RawEntry(head=" ".join(head.split()), start=start, end=end))
            continue
        if not entries:
            continue
        tech = TECH_LINE_RE.match(row)
        if tech:
            entries[-1].technologies = split_items(tech.group(1))
        else:
            entries[-1].lines.append(row)
    return entries


_TITLE_WORDS = re.compile(
    r"\b(intern|internship|engineer|developer|analyst|scientist|manager|consultant|assistant|lead|"
    r"architect|designer|researcher|officer|specialist|associate|founder|co-founder|director|"
    r"administrator|technician|teacher|tutor|coordinator|programmer|trainee|apprentice|volunteer|"
    r"executive|head|president|representative|advisor|instructor|fellow)\b",
    re.I,
)


def _looks_like_title(text: str) -> bool:
    return bool(_TITLE_WORDS.search(text))


def heuristic_experience(lines: list[str]) -> list[dict]:
    out = []
    for e in entries_by_date_header(lines):
        first, _, rest = e.head.partition(",")
        first, rest = first.strip(), rest.strip()
        if rest and _looks_like_title(first) and not _looks_like_title(rest):
            # "Job Title, Employer  dates" layout
            title, employer, location = first, rest, ""
            extra = e.lines
        else:
            employer, location = first, rest
            title = e.lines[0] if e.lines else ""
            extra = e.lines[1:]
        out.append(
            {
                "employer": employer,
                "location": location,
                "job_title": title,
                "start_date": e.start,
                "end_date": e.end,
                "technologies": e.technologies,
                "highlights": e.bullets + extra,
            }
        )
    return out


def heuristic_projects(lines: list[str]) -> list[dict]:
    return [
        {
            "name": e.head,
            "start_date": e.start,
            "end_date": e.end,
            "technologies": e.technologies,
            "description": " ".join(e.lines),
            "highlights": e.bullets,
        }
        for e in entries_by_date_header(lines)
    ]


def _join_label_continuations(lines: list[str]) -> list[str]:
    """Rejoin "Relevant Coursework: a, b, c" lines that wrapped onto the next line."""
    out: list[str] = []
    for line in lines:
        if out and ":" in out[-1] and not out[-1].endswith(".") and not DEGREE_RE.match(line):
            out[-1] = join_wrapped(out[-1], line)
        else:
            out.append(line)
    return out


def heuristic_education(lines: list[str]) -> list[dict]:
    out = []
    for e in entries_by_date_header(lines):
        institution, _, location = e.head.partition(",")
        e.lines = _join_label_continuations(e.lines)
        degree = next((ln for ln in e.lines if DEGREE_RE.match(ln)), "")
        out.append(
            {
                "institution": institution.strip(),
                "location": location.strip(),
                "qualification": degree,
                "start_date": e.start,
                "end_date": e.end,
                "highlights": [ln for ln in e.lines if ln != degree] + e.bullets,
            }
        )
    return out


def heuristic_certifications(lines: list[str]) -> list[dict]:
    out = []
    for row in reflow_bullets(lines):
        text = row[2:] if row.startswith("• ") else row
        match = TRAILING_DATE_RE.search(text)
        name = text[: match.start()].strip(" ,–-") if match else text.strip()
        if name:
            out.append({"name": name, "date": match.group(1) if match else ""})
    return out


def degree_after(lines: list[str], anchor: str, window: int = 3) -> str:
    """The first degree-looking line within ``window`` lines after the line containing ``anchor``."""
    key = normalise(anchor)
    if not key:
        return ""
    for i, line in enumerate(lines):
        if key in normalise(line):
            for nxt in lines[i + 1 : i + 1 + window]:
                if DEGREE_RE.match(nxt):
                    return TRAILING_DATE_RE.sub("", nxt).strip()
            break
    return ""
