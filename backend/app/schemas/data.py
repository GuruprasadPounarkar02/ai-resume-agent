from __future__ import annotations

from typing import Literal

from pydantic import BaseModel

# generated_files: DOCX files only (recreated when you download again)
# untracked_jobs: job listings you haven't shortlisted, tracked or made documents for
# applications: the tracker and its history
# documents: tailored resumes and cover letters, with their files
# everything: all of the above plus resumes, profile and settings
DeleteScope = Literal["generated_files", "untracked_jobs", "applications", "documents", "everything"]


class FolderUsage(BaseModel):
    files: int
    bytes: int


class DataSummary(BaseModel):
    data_folder: str
    resumes: int
    has_profile: bool
    jobs: int
    jobs_untracked: int
    tailored_resumes: int
    cover_letters: int
    applications: int
    uploads: FolderUsage
    generated: FolderUsage
    database_bytes: int | None


class DeleteRequest(BaseModel):
    scope: DeleteScope
    # Must be the word DELETE, typed by you.
    confirm: str = ""


class DeleteResult(BaseModel):
    scope: DeleteScope
    rows: dict[str, int]
    files: int
