"""Follow-up requests to the AI agent remember the request they reply to.

Revision ID: 0010_agent_followup
Revises: 0009_agent
Create Date: 2026-10-26
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0010_agent_followup"
down_revision: str | None = "0009_agent"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("agent_runs") as batch:
        batch.add_column(sa.Column("previous_run_id", sa.Integer(), nullable=True))
        batch.create_foreign_key(
            "fk_agent_runs_previous_run_id", "agent_runs", ["previous_run_id"], ["id"], ondelete="SET NULL"
        )


def downgrade() -> None:
    with op.batch_alter_table("agent_runs") as batch:
        batch.drop_constraint("fk_agent_runs_previous_run_id", type_="foreignkey")
        batch.drop_column("previous_run_id")
