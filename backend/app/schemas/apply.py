from __future__ import annotations

from typing import Literal

from pydantic import BaseModel


class AnswerItem(BaseModel):
    question: str
    answer: str


class AskYourself(BaseModel):
    question: str
    note: str


class PackFile(BaseModel):
    kind: Literal["original", "tailored", "cover_letter"]
    name: str
    ready: bool


class ApplyPackOut(BaseModel):
    """What the browser assistant will use for this application."""

    resume: PackFile
    cover_letter: PackFile | None
    # Profile facts it can type into matching fields.
    answers: list[AnswerItem]
    # Common questions it always leaves for you.
    ask_yourself: list[AskYourself]
    apply_url: str
    assistant_available: bool
    assistant_message: str
    can_fill: bool
    why_not: list[str]


class FilledField(BaseModel):
    label: str
    what: str


class NeedsYou(BaseModel):
    label: str
    reason: str


class FillReport(BaseModel):
    url: str
    form_found: bool
    filled: list[FilledField]
    uploaded: list[FilledField]
    needs_you: list[NeedsYou]
    optional_left: int
    message: str
