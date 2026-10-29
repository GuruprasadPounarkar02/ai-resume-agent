from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

AgentRunStatus = Literal["running", "stopping", "stopped", "completed", "failed", "waiting", "question"]
StepKind = Literal["thought", "tool", "check", "answer", "error"]
StepStatus = Literal["ok", "error", "refused", "repeat"]
LinkKind = Literal["job", "resume", "letter", "application"]


class AgentRequest(BaseModel):
    goal: str = Field(min_length=1, max_length=1000)
    # Reply to an earlier request ("yes, do that"): the agent sees what it asked and did then.
    previous_run_id: int | None = None
    # Show what was understood and wait for "Go ahead" before making any change.
    confirm_changes: bool = True

    @field_validator("goal")
    @classmethod
    def _strip(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Say what you'd like the agent to do.")
        return value


class AgentLink(BaseModel):
    kind: LinkKind
    id: int
    label: str
    # Facts written by CareerPilot, for jobs in a list: company, place, score, tracker stage.
    detail: str = ""


class AgentIntentOut(BaseModel):
    """What CareerPilot understood the request to be."""

    summary: str = ""
    tasks: list[str] = Field(default_factory=list)
    task_labels: list[str] = Field(default_factory=list)
    # The changes the request allows, as plain words ("add jobs to your tracker").
    changes: list[str] = Field(default_factory=list)
    change_labels: list[str] = Field(default_factory=list)
    filters: dict[str, Any] = Field(default_factory=dict)
    how_many: int | None = None
    all_matching: bool = False
    jobs: list[dict[str, Any]] = Field(default_factory=list)
    question: str = ""
    options: list[str] = Field(default_factory=list)
    source: str = "model"
    memory: dict[str, Any] = Field(default_factory=dict)
    # CareerPilot answered itself (for example, a named job that isn't saved): no tools were needed.
    direct: bool = False


class AgentStepOut(BaseModel):
    id: int
    position: int
    kind: StepKind
    tool: str
    tool_label: str
    arguments: dict[str, Any]
    status: StepStatus
    summary: str
    links: list[AgentLink]
    created_at: datetime


class AgentRunOut(BaseModel):
    id: int
    goal: str
    status: AgentRunStatus
    message: str
    answer: str
    model: str
    tool_calls: int
    max_tool_calls: int
    previous_run_id: int | None
    intent: AgentIntentOut | None = None
    steps: list[AgentStepOut]
    # Everything the run made, for you to review: drafts and tracker entries (newest last).
    made: list[AgentLink]
    created_at: datetime
    finished_at: datetime | None


class AgentRunSummary(BaseModel):
    id: int
    goal: str
    previous_run_id: int | None
    status: AgentRunStatus
    message: str
    tool_calls: int
    made_count: int
    created_at: datetime
    finished_at: datetime | None


class AgentToolInfo(BaseModel):
    name: str
    label: str
    description: str


class AgentInfo(BaseModel):
    """What the agent can do, for the page that explains it."""

    model: str | None
    tools: list[AgentToolInfo]
    max_tool_calls: int
    limits: dict[str, int]
