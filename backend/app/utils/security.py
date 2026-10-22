"""Upload validation and safe file storage helpers."""

from __future__ import annotations

import io
import os
import re
import unicodedata
import uuid
import zipfile
from pathlib import Path
from urllib.parse import urlsplit

from app.errors import AppError

ALLOWED_EXTENSIONS = {".pdf": "pdf", ".docx": "docx"}
# Guard against "zip bombs" disguised as DOCX files.
MAX_DOCX_UNCOMPRESSED_BYTES = 60 * 1024 * 1024

_OLE_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"  # legacy .doc / .xls
_ZIP_MAGIC = b"PK\x03\x04"


class UploadRejected(AppError):
    status_code = 400
    code = "upload_rejected"


def safe_display_filename(raw: str | None, fallback: str = "resume") -> str:
    """Reduce a client-supplied filename to a harmless display name.

    Directory components, control characters and unusual symbols are removed. The
    result is only ever shown to the user; files on disk use generated names.
    """
    name = (raw or "").replace("\\", "/").split("/")[-1]
    name = unicodedata.normalize("NFKC", name)
    name = "".join(ch for ch in name if unicodedata.category(ch)[0] != "C")
    name = re.sub(r"[^\w .()\-]", "_", name).strip(" .")
    name = re.sub(r"_+", "_", name)
    if len(name) > 120:
        stem, dot, ext = name.rpartition(".")
        name = (stem[: 120 - len(ext) - 1] + dot + ext) if dot else name[:120]
    return name or fallback


def detect_file_type(data: bytes, filename: str) -> str:
    """Return "pdf" or "docx" after checking both the extension and the file contents."""
    ext = Path(filename.lower()).suffix
    if not data:
        raise UploadRejected("The file is empty.", code="empty_file")

    head = data[:1024]
    if head.startswith(_OLE_MAGIC):
        raise UploadRejected(
            "Word 97–2003 (.doc) files aren't supported.",
            code="unsupported_file_type",
            hint="Open it in Word or Google Docs and save it as .docx or PDF.",
        )

    if b"%PDF-" in head:
        actual = "pdf"
    elif head.startswith(_ZIP_MAGIC) and _is_docx(data):
        actual = "docx"
    else:
        raise UploadRejected(
            "This file isn't a PDF or Word (.docx) document.",
            code="unsupported_file_type",
            hint="Upload your resume as a PDF or .docx file.",
        )

    if ext not in ALLOWED_EXTENSIONS:
        raise UploadRejected(
            f"Files ending in '{ext or '(none)'}' aren't accepted.",
            code="unsupported_file_type",
            hint="Upload your resume as a PDF or .docx file.",
        )
    if ALLOWED_EXTENSIONS[ext] != actual:
        raise UploadRejected(
            f"This file is named {ext} but its contents are a {actual.upper()} document.",
            code="file_type_mismatch",
            hint="Rename it with the correct extension, or export it again.",
        )
    return actual


def _is_docx(data: bytes) -> bool:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            names = set(zf.namelist())
            if "word/document.xml" not in names or "[Content_Types].xml" not in names:
                return False
            total = sum(info.file_size for info in zf.infolist())
    except zipfile.BadZipFile:
        return False
    if total > MAX_DOCX_UNCOMPRESSED_BYTES:
        raise UploadRejected(
            "This document expands to an unusually large size and was rejected.",
            code="file_too_large",
        )
    return True


def new_stored_filename(file_type: str) -> str:
    return f"{uuid.uuid4().hex}.{file_type}"


def resolve_inside(base: Path, name: str) -> Path:
    """Join ``name`` to ``base`` and refuse anything that escapes ``base``."""
    base = base.resolve()
    path = (base / name).resolve()
    if path.parent != base:
        raise AppError("Invalid file reference.", code="invalid_path", status_code=400)
    return path


def write_private_file(path: Path, data: bytes) -> None:
    """Create a new file readable only by the current user. Never overwrites."""
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as fh:
        fh.write(data)


def safe_http_url(value: str | None, limit: int = 1000) -> str:
    """Keep only plain web links. Anything else (``javascript:``, ``data:``, relative paths,
    links with a user name in them) becomes "" so it is never rendered as a link."""
    url = (value or "").strip()
    if not url or len(url) > limit or any(c.isspace() or ord(c) < 32 for c in url):
        return ""
    parts = urlsplit(url)
    if parts.scheme.lower() not in ("http", "https") or not parts.hostname or "@" in parts.netloc:
        return ""
    return url
