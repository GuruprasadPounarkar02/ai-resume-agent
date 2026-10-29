from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.models.app_setting import utcnow


class AgentRun(Base):
    """One request to the AI agent: what you asked, how it went and its final answer.

    Every step the agent takes (its notes, each tool it called and what came back) is kept as
    an AgentStep, so you can see exactly what it did and why.
    """

    __tablename__ = "agent_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    goal: Mapped[str] = mapped_column(Text, nullable=False)
    # running | stopping | stopped | completed | failed, or waiting (for you to confirm what it
    # understood before it changes anything) | question (it needs an answer from you first)
    status: Mapped[str] = mapped_column(String(10), nullable=False, index=True)
    message: Mapped[str] = mapped_column(String(500), nullable=False, default="")
    answer: Mapped[str] = mapped_column(Text, nullable=False, default="")
    model: Mapped[str] = mapped_column(String(100), nullable=False, default="")
    tool_calls: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    # A follow-up ("yes, do that") continues from this earlier request.
    previous_run_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("agent_runs.id", ondelete="SET NULL"), nullable=True
    )
    # What CareerPilot understood the request to be (agent_intent.Understood), shown to you.
    intent: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    # Ask before making changes (tracker entries, tailored resumes, letters).
    confirm_changes: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    steps: Mapped[list[AgentStep]] = relationship(
        back_populates="run",
        cascade="all, delete-orphan",
        order_by="AgentStep.position",
        passive_deletes=True,
    )


class AgentStep(Base):
    """One thing the agent did: a note it wrote, a tool call and its result, or its answer."""

    __tablename__ = "agent_steps"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    run_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("agent_runs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    # thought | tool | check | answer | error  ("check": CareerPilot compared the answer with what was done)
    kind: Mapped[str] = mapped_column(String(10), nullable=False)
    tool: Mapped[str] = mapped_column(String(40), nullable=False, default="")
    arguments: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    # ok | error | refused | repeat (tool steps only)
    status: Mapped[str] = mapped_column(String(10), nullable=False, default="ok")
    # A plain-language line for you, written by CareerPilot (not by the model) for tool steps.
    summary: Mapped[str] = mapped_column(Text, nullable=False, default="")
    # Links to what the step made or found (tailored resume, cover letter, application, jobs).
    links: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    run: Mapped[AgentRun] = relationship(back_populates="steps")
