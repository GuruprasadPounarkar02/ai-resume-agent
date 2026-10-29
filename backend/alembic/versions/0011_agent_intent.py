"""The AI agent records what it understood, and can wait for you before making changes.

Revision ID: 0011_agent_intent
Revises: 0010_agent_followup
Create Date: 2026-10-29
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0011_agent_intent"
down_revision: str | None = "0010_agent_followup"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("agent_runs") as batch:
        batch.add_column(sa.Column("intent", sa.JSON(), nullable=True))
        batch.add_column(
            sa.Column("confirm_changes", sa.Boolean(), nullable=False, server_default=sa.true())
        )


def downgrade() -> None:
    with op.batch_alter_table("agent_runs") as batch:
        batch.drop_column("confirm_changes")
        batch.drop_column("intent")
