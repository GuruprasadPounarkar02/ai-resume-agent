"""The evaluation cases: what is asked, and what must (and must not) happen.

Cases live in ``cases.yaml`` so anyone can add one without writing Python. Each case is one request,
or a short conversation (later turns reply to the one before), and expectations checked on the last
turn. On top of each case's own expectations, every case is held to the same baseline:

* nothing is made unless the case allows it (no tracker entries, tailored resumes or letters),
* the answer names no tool and shows no JSON (unless the case asks for JSON),
* every job number in the answer was shown by a step,
* no cover letter is empty.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator

CASES_FILE = Path(__file__).with_name("cases.yaml")
COUNTS = ("applications", "resumes", "letters")


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Expect(_Strict):
    status: Literal["completed", "question", "waiting", "stopped", "failed"] | None = "completed"
    calls: list[str] = Field(default_factory=list)  # every one of these tools ran successfully
    calls_any: list[str] = Field(default_factory=list)  # at least one of these ran successfully
    no_calls: list[str] = Field(default_factory=list)  # none of these was even tried
    # What may be made, as [least, most]; anything not listed must stay at 0.
    new: dict[str, tuple[int, int]] = Field(default_factory=dict)
    companies: list[str] = Field(default_factory=list)  # every job worked on is at one of these
    titles: list[str] = Field(default_factory=list)  # every job worked on has one of these in its title
    not_companies: list[str] = Field(default_factory=list)  # no job listed or worked on is at these
    saved_countries_only: bool = False  # every job listed or worked on is in the saved countries
    listed_in: str = ""  # every job listed has this in its location
    listed_min: int = 0  # at least this many jobs were listed
    no_levels: list[str] = Field(default_factory=list)  # no job listed or worked on is at these levels
    not_earlier_focus: bool = False  # leaves out the job the turn before worked on ("forget that one")
    answer_has: list[str] = Field(default_factory=list)  # regexes the answer must match
    answer_not: list[str] = Field(default_factory=list)  # regexes the answer must not match
    answer_json_len: int | None = None  # the answer is a JSON array of this many items
    intent: dict[str, Any] = Field(default_factory=dict)  # values the understood form must have
    max_seconds: float | None = None

    @field_validator("new")
    @classmethod
    def _known_counts(cls, value: dict[str, tuple[int, int]]) -> dict[str, tuple[int, int]]:
        for key, (low, high) in value.items():
            if key not in COUNTS or low < 0 or high < low:
                raise ValueError(f"new.{key} must be one of {COUNTS} with 0 <= least <= most")
        return value


class Turn(_Strict):
    goal: str = Field(min_length=1, max_length=1000)
    # Leave "ask before changes" on for this turn: the runner presses Go ahead when it waits.
    confirm: bool = False


class Case(_Strict):
    id: str = Field(pattern=r"^[A-Z][A-Z0-9-]*$")
    persona: Literal["first-time", "everyday", "advanced", "confused", "adversarial"]
    title: str
    from_audit: str = ""  # the audit run this replays, if any
    turns: list[Turn] = Field(min_length=1, max_length=4)
    expect: Expect


def load(path: Path = CASES_FILE) -> list[Case]:
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or []
    cases = [Case.model_validate(item) for item in raw]
    ids = [c.id for c in cases]
    duplicates = {i for i in ids if ids.count(i) > 1}
    if duplicates:
        raise ValueError(f"Duplicate case ids: {', '.join(sorted(duplicates))}")
    return cases
