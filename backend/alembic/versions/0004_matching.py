"""Add job requirements columns and the job_matches table.

Revision ID: 0004_matching
Revises: 0003_jobs
Create Date: 2026-10-19
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004_matching"
down_revision: str | None = "0003_jobs"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("jobs") as batch:
        batch.add_column(sa.Column("requirements", sa.JSON(), nullable=True))
        batch.add_column(sa.Column("requirements_hash", sa.String(length=64), nullable=True))

    op.create_table(
        "job_matches",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("job_id", sa.Integer(), sa.ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False, unique=True),
        sa.Column("inputs_key", sa.String(length=64), nullable=False),
        sa.Column("overall_score", sa.Integer(), nullable=False),
        sa.Column("result", sa.JSON(), nullable=False),
        sa.Column("computed_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_job_matches_overall_score", "job_matches", ["overall_score"])


def downgrade() -> None:
    op.drop_index("ix_job_matches_overall_score", table_name="job_matches")
    op.drop_table("job_matches")
    with op.batch_alter_table("jobs") as batch:
        batch.drop_column("requirements_hash")
        batch.drop_column("requirements")
