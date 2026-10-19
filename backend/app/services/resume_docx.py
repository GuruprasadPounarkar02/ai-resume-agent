"""Writes a ``ResumeDocument`` to DOCX with a plain, ATS-friendly template.

Single column, standard section headings, real bullet lists, contact details in the body
(not in a header or footer), no tables, text boxes, images or columns. Dates sit on the same
line as the role, separated by a right-aligned tab.
"""

from __future__ import annotations

import io

from docx import Document
from docx.enum.text import WD_TAB_ALIGNMENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

from app.schemas.tailoring import ResumeDocument

FONT = "Calibri"
INK = RGBColor(0x1A, 0x1A, 0x1A)
ACCENT = RGBColor(0x1F, 0x3A, 0x5F)


def _bottom_border(paragraph) -> None:
    p_pr = paragraph._p.get_or_add_pPr()
    borders = OxmlElement("w:pBdr")
    bottom = OxmlElement("w:bottom")
    bottom.set(qn("w:val"), "single")
    bottom.set(qn("w:sz"), "6")
    bottom.set(qn("w:space"), "1")
    bottom.set(qn("w:color"), "1F3A5F")
    borders.append(bottom)
    p_pr.append(borders)


def _spacing(paragraph, before: float = 0, after: float = 0) -> None:
    fmt = paragraph.paragraph_format
    fmt.space_before = Pt(before)
    fmt.space_after = Pt(after)


def render_docx(doc: ResumeDocument, *, title: str = "Resume") -> bytes:
    document = Document()
    section = document.sections[0]
    section.page_height, section.page_width = Cm(29.7), Cm(21.0)  # A4
    for side in ("left_margin", "right_margin"):
        setattr(section, side, Cm(1.9))
    section.top_margin = section.bottom_margin = Cm(1.6)
    text_width = section.page_width - section.left_margin - section.right_margin

    normal = document.styles["Normal"]
    normal.font.name = FONT
    normal.font.size = Pt(10.5)
    normal.font.color.rgb = INK
    normal.element.rPr.rFonts.set(qn("w:eastAsia"), FONT)
    normal.paragraph_format.space_after = Pt(2)
    normal.paragraph_format.line_spacing = 1.08

    props = document.core_properties
    props.title = title
    props.author = doc.name
    props.comments = "Created with CareerPilot AI"

    name = document.add_paragraph()
    run = name.add_run(doc.name)
    run.bold = True
    run.font.size = Pt(18)
    run.font.color.rgb = ACCENT
    _spacing(name, after=1)

    if doc.headline:
        p = document.add_paragraph()
        r = p.add_run(doc.headline)
        r.font.size = Pt(11)
        _spacing(p, after=1)
    if doc.contact:
        p = document.add_paragraph(" | ".join(doc.contact))
        _spacing(p, after=4)

    for sec in doc.sections:
        heading = document.add_paragraph()
        r = heading.add_run(sec.heading.upper())
        r.bold = True
        r.font.size = Pt(11)
        r.font.color.rgb = ACCENT
        _spacing(heading, before=9, after=3)
        _bottom_border(heading)

        if sec.text:
            document.add_paragraph(sec.text)
        for group in sec.groups:
            p = document.add_paragraph()
            label = p.add_run(f"{group.label}: ")
            label.bold = True
            p.add_run(", ".join(group.skills))
        for entry in sec.entries:
            p = document.add_paragraph()
            _spacing(p, before=4, after=0)
            p.paragraph_format.tab_stops.add_tab_stop(text_width, WD_TAB_ALIGNMENT.RIGHT)
            t = p.add_run(entry.title)
            t.bold = True
            if entry.subtitle:
                p.add_run(f", {entry.subtitle}")
            if entry.dates:
                p.add_run(f"\t{entry.dates}")
            if entry.location:
                loc = document.add_paragraph()
                lr = loc.add_run(entry.location)
                lr.italic = True
                _spacing(loc, after=1)
            for line in entry.lines:
                document.add_paragraph(line)
            for bullet in entry.bullets:
                b = document.add_paragraph(bullet, style="List Bullet")
                _spacing(b, after=1)
        for item in sec.items:
            b = document.add_paragraph(item, style="List Bullet")
            _spacing(b, after=1)

    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def render_letter_docx(
    *,
    name: str,
    contact: list[str],
    date_text: str,
    recipient: list[str],
    greeting: str,
    paragraphs: list[str],
    closing: str,
    signature: str,
) -> bytes:
    """A plain one-page business letter. No letterhead graphics, tables or text boxes."""
    document = Document()
    section = document.sections[0]
    section.page_height, section.page_width = Cm(29.7), Cm(21.0)
    for side in ("left_margin", "right_margin"):
        setattr(section, side, Cm(2.2))
    section.top_margin = section.bottom_margin = Cm(2.0)

    normal = document.styles["Normal"]
    normal.font.name = FONT
    normal.font.size = Pt(11)
    normal.font.color.rgb = INK
    normal.element.rPr.rFonts.set(qn("w:eastAsia"), FONT)
    normal.paragraph_format.space_after = Pt(8)
    normal.paragraph_format.line_spacing = 1.1
    document.core_properties.author = name
    document.core_properties.title = "Cover letter"
    document.core_properties.comments = "Created with CareerPilot AI"

    head = document.add_paragraph()
    r = head.add_run(name)
    r.bold = True
    r.font.size = Pt(14)
    r.font.color.rgb = ACCENT
    _spacing(head, after=0)
    if contact:
        _spacing(document.add_paragraph(" | ".join(contact)), after=14)
    _spacing(document.add_paragraph(date_text), after=10)
    for i, line in enumerate(recipient):
        p = document.add_paragraph(line)
        _spacing(p, after=10 if i == len(recipient) - 1 else 0)
    document.add_paragraph(greeting)
    for text in paragraphs:
        document.add_paragraph(text)
    _spacing(document.add_paragraph(closing), before=4, after=2)
    document.add_paragraph(signature)

    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()
