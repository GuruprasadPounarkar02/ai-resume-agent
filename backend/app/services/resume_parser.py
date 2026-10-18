"""Extract plain text from PDF and DOCX resumes.

No AI is involved here: PyMuPDF reads PDFs and python-docx reads Word files. The
result keeps one item per line in reading order, which later steps rely on to find
evidence and section headings.
"""

from __future__ import annotations

import io
import logging
from dataclasses import dataclass

import pymupdf
from docx import Document
from docx.oxml.ns import qn

from app.errors import AppError
from app.utils.text_processing import clean_extracted_text, meaningful_char_count

logger = logging.getLogger("careerpilot.resume")

# Below this many letters/digits a document is treated as having no usable text.
MIN_MEANINGFUL_CHARS = 100


class ResumeReadError(AppError):
    status_code = 422
    code = "resume_unreadable"


@dataclass
class ExtractedDocument:
    text: str
    page_count: int | None


def extract_text(data: bytes, file_type: str) -> ExtractedDocument:
    if file_type == "pdf":
        doc = _extract_pdf(data)
    elif file_type == "docx":
        doc = _extract_docx(data)
    else:  # pragma: no cover - guarded by detect_file_type
        raise ResumeReadError("Unsupported file type.")

    doc.text = clean_extracted_text(doc.text)
    if meaningful_char_count(doc.text) < MIN_MEANINGFUL_CHARS:
        if file_type == "pdf":
            raise ResumeReadError(
                "This PDF has no selectable text. It may be a scanned image or a photo of a page.",
                code="ocr_required",
                hint="Export your resume from Word or Google Docs as a PDF or .docx and upload that. "
                "Scanned PDFs need OCR (text recognition) first, which CareerPilot doesn't do yet.",
            )
        raise ResumeReadError(
            "This document contains almost no text.",
            code="no_text",
            hint="Check that you uploaded the right file. Text inside images can't be read.",
        )
    logger.info("resume_text_extracted type=%s chars=%d pages=%s", file_type, len(doc.text), doc.page_count)
    return doc


def _extract_pdf(data: bytes) -> ExtractedDocument:
    try:
        pdf = pymupdf.open(stream=data, filetype="pdf")
    except Exception as exc:  # noqa: BLE001 - PyMuPDF raises several types
        raise ResumeReadError(
            "This PDF couldn't be opened. It may be damaged.",
            code="corrupt_file",
            hint="Try exporting it again, or upload a .docx version.",
        ) from exc
    with pdf:
        if pdf.needs_pass:
            raise ResumeReadError(
                "This PDF is password-protected.",
                code="encrypted_file",
                hint="Remove the password (or export an unprotected copy) and upload it again.",
            )
        try:
            pages = [page.get_text("text", sort=True) for page in pdf]
        except Exception as exc:  # noqa: BLE001
            raise ResumeReadError("Text couldn't be read from this PDF.", code="corrupt_file") from exc
        return ExtractedDocument(text="\n\n".join(pages), page_count=pdf.page_count)


def _extract_docx(data: bytes) -> ExtractedDocument:
    try:
        document = Document(io.BytesIO(data))
    except Exception as exc:  # noqa: BLE001 - python-docx raises several types
        raise ResumeReadError(
            "This Word document couldn't be opened. It may be damaged.",
            code="corrupt_file",
            hint="Open it in Word or Google Docs and save it again as .docx, or upload a PDF.",
        ) from exc

    lines: list[str] = []
    # Contact details are often placed in the page header.
    for section in document.sections[:1]:
        for para in section.header.paragraphs:
            lines.append(para.text)

    body = document.element.body
    for child in body.iterchildren():
        if child.tag == qn("w:p"):
            lines.append(_paragraph_text(child))
            lines.extend(_textbox_lines(child))
        elif child.tag == qn("w:tbl"):
            lines.extend(_table_lines(child))
    return ExtractedDocument(text="\n".join(lines), page_count=None)


def _paragraph_text(p) -> str:
    # Only runs directly in this paragraph; text-box contents are collected separately.
    parts: list[str] = []
    for node in p.iter(qn("w:t"), qn("w:tab"), qn("w:br")):
        if _inside_textbox(node, p):
            continue
        if node.tag == qn("w:t"):
            parts.append(node.text or "")
        elif node.tag == qn("w:tab"):
            parts.append(" ")
        else:
            parts.append("\n")
    return "".join(parts)


def _inside_textbox(node, stop) -> bool:
    parent = node.getparent()
    while parent is not None and parent is not stop:
        if parent.tag == qn("w:txbxContent"):
            return True
        parent = parent.getparent()
    return False


def _textbox_lines(p) -> list[str]:
    """Text boxes (common in resume templates) are invisible to python-docx's
    paragraph API. Word stores each box twice (modern + fallback), so de-duplicate."""
    seen: set[str] = set()
    out: list[str] = []
    for box in p.iter(qn("w:txbxContent")):
        for inner in box.iter(qn("w:p")):
            text = "".join(t.text or "" for t in inner.iter(qn("w:t"))).strip()
            if text and text not in seen:
                seen.add(text)
                out.append(text)
    return out


def _table_lines(tbl) -> list[str]:
    out: list[str] = []
    for row in tbl.iter(qn("w:tr")):
        cells: list[str] = []
        for cell in row.iter(qn("w:tc")):
            text = "\n".join(
                "".join(t.text or "" for t in p.iter(qn("w:t"))) for p in cell.iter(qn("w:p"))
            ).strip()
            if text and text not in cells:  # merged cells repeat their text
                cells.append(text)
        if cells:
            # One line per cell keeps headings and bullets on their own lines.
            out.extend(cells)
    return out
