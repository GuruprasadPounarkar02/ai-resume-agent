"""File validation, safe naming and text extraction."""

from __future__ import annotations

import io
import zipfile
from pathlib import Path

import pytest

from app.errors import AppError
from app.services.resume_parser import ResumeReadError, extract_text
from app.utils.security import (
    UploadRejected,
    detect_file_type,
    resolve_inside,
    safe_display_filename,
)
from tests.resume_fixtures import make_docx, make_encrypted_pdf, make_pdf, make_scanned_pdf

# -- safe file names ---------------------------------------------------------


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("My Resume.pdf", "My Resume.pdf"),
        ("../../etc/passwd.pdf", "passwd.pdf"),
        ("C:\\Users\\me\\cv.docx", "cv.docx"),
        ("re<sume>|?.pdf", "re_sume_.pdf"),
        ("\x00\x1fbad.pdf", "bad.pdf"),
        ("", "resume"),
        ("...", "resume"),
    ],
)
def test_safe_display_filename(raw, expected):
    assert safe_display_filename(raw) == expected


def test_safe_display_filename_truncates_but_keeps_extension():
    name = safe_display_filename("a" * 300 + ".docx")
    assert len(name) <= 120 and name.endswith(".docx")


def test_resolve_inside_blocks_traversal(tmp_path: Path):
    assert resolve_inside(tmp_path, "abc.pdf") == (tmp_path / "abc.pdf").resolve()
    with pytest.raises(AppError):
        resolve_inside(tmp_path, "../escape.pdf")
    with pytest.raises(AppError):
        resolve_inside(tmp_path, "sub/inner.pdf")


# -- type detection -------------------------------------------------------------


def test_detects_pdf_and_docx():
    assert detect_file_type(make_pdf(), "cv.pdf") == "pdf"
    assert detect_file_type(make_docx(), "cv.docx") == "docx"


def test_rejects_empty_file():
    with pytest.raises(UploadRejected) as exc:
        detect_file_type(b"", "cv.pdf")
    assert exc.value.code == "empty_file"


def test_rejects_text_file_renamed_to_pdf():
    with pytest.raises(UploadRejected) as exc:
        detect_file_type(b"Hello, I am definitely a PDF", "cv.pdf")
    assert exc.value.code == "unsupported_file_type"


def test_rejects_extension_mismatch():
    with pytest.raises(UploadRejected) as exc:
        detect_file_type(make_docx(), "cv.pdf")
    assert exc.value.code == "file_type_mismatch"


def test_rejects_unlisted_extension_even_if_content_is_pdf():
    with pytest.raises(UploadRejected) as exc:
        detect_file_type(make_pdf(), "cv.exe")
    assert exc.value.code == "unsupported_file_type"


def test_rejects_legacy_doc():
    with pytest.raises(UploadRejected) as exc:
        detect_file_type(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 100, "cv.doc")
    assert ".doc" in exc.value.message


def test_rejects_plain_zip_named_docx():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("hello.txt", "hi")
    with pytest.raises(UploadRejected):
        detect_file_type(buf.getvalue(), "cv.docx")


# -- extraction --------------------------------------------------------------------


def test_pdf_extraction_keeps_lines():
    doc = extract_text(make_pdf(), "pdf")
    assert doc.page_count == 1
    assert "Alex Morgan" in doc.text
    assert "AI Engineering Intern, Northwind Analytics (Jun 2024 - Sep 2024)" in doc.text
    assert "\nSKILLS\n" in doc.text


def test_docx_extraction_includes_header_and_tables():
    doc = extract_text(make_docx(), "docx")
    assert doc.page_count is None
    assert doc.text.startswith("Alex Morgan | alex.morgan@example.com")
    assert "Northwind Analytics" in doc.text
    assert "\nSKILLS\nPython, FastAPI, Docker\n" in doc.text


def test_scanned_pdf_reports_ocr_needed():
    with pytest.raises(ResumeReadError) as exc:
        extract_text(make_scanned_pdf(), "pdf")
    assert exc.value.code == "ocr_required"
    assert "scanned" in exc.value.message


def test_encrypted_pdf_is_reported():
    with pytest.raises(ResumeReadError) as exc:
        extract_text(make_encrypted_pdf(), "pdf")
    assert exc.value.code == "encrypted_file"


def test_corrupt_pdf_is_reported():
    with pytest.raises(ResumeReadError) as exc:
        extract_text(b"%PDF-1.7\n" + b"\x00garbage" * 50, "pdf")
    assert exc.value.code in {"corrupt_file", "ocr_required"}


def test_corrupt_docx_is_reported():
    data = bytearray(make_docx())
    data[200:400] = b"\x00" * 200
    with pytest.raises(ResumeReadError) as exc:
        extract_text(bytes(data), "docx")
    assert exc.value.code == "corrupt_file"


def test_docx_text_boxes_are_extracted_once():
    """Many templates put content in text boxes, which python-docx ignores by default.
    Word stores each box twice (modern + fallback); it should appear once."""
    from docx import Document
    from docx.oxml import parse_xml

    document = Document()
    document.add_paragraph("Alex Morgan")
    box = (
        '<w:p xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
        'xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006" '
        'xmlns:wps="http://schemas.microsoft.com/office/word/2010/wordprocessingShape" '
        'xmlns:v="urn:schemas-microsoft-com:vml"><w:r><mc:AlternateContent>'
        "<mc:Choice><w:drawing><wps:txbx><w:txbxContent>"
        "<w:p><w:r><w:t>SKILLS</w:t></w:r></w:p><w:p><w:r><w:t>Python, FastAPI, Docker</w:t></w:r></w:p>"
        "</w:txbxContent></wps:txbx></w:drawing></mc:Choice>"
        "<mc:Fallback><w:pict><v:textbox><w:txbxContent>"
        "<w:p><w:r><w:t>SKILLS</w:t></w:r></w:p><w:p><w:r><w:t>Python, FastAPI, Docker</w:t></w:r></w:p>"
        "</w:txbxContent></v:textbox></w:pict></mc:Fallback>"
        "</mc:AlternateContent></w:r></w:p>"
    )
    document.element.body.insert(1, parse_xml(box))
    for _ in range(8):
        document.add_paragraph("Built and deployed web applications with Python and FastAPI.")
    buf = io.BytesIO()
    document.save(buf)

    text = extract_text(buf.getvalue(), "docx").text
    assert text.count("Python, FastAPI, Docker") == 1
    assert "\nSKILLS\nPython, FastAPI, Docker\n" in text
