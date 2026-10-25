"""Prepare-applications runs, and the resume choice on applications.

Revision ID: 0008_apply_assistant
Revises: 0007_applications
Create Date: 2026-10-25
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0008_apply_assistant"
down_revision: str | None = "0007_applications"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "prep_runs",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("status", sa.String(10), nullable=False),
        sa.Column("criteria", sa.JSON(), nullable=False),
        sa.Column("message", sa.String(500), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_prep_runs_status", "prep_runs", ["status"])
    op.create_table(
        "prep_items",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("run_id", sa.Integer(), sa.ForeignKey("prep_runs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("job_id", sa.Integer(), sa.ForeignKey("jobs.id", ondelete="SET NULL"), nullable=True),
        sa.Column("job_title", sa.String(300), nullable=False),
        sa.Column("company", sa.String(200), nullable=False),
        sa.Column("match_score", sa.Integer(), nullable=True),
        sa.Column("status", sa.String(10), nullable=False),
        sa.Column("step", sa.String(100), nullable=False),
        sa.Column("message", sa.String(500), nullable=False),
        sa.Column(
            "application_id", sa.Integer(), sa.ForeignKey("applications.id", ondelete="SET NULL"), nullable=True
        ),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_prep_items_run_id", "prep_items", ["run_id"])
    with op.batch_alter_table("applications") as batch:
        batch.add_column(sa.Column("resume_choice", sa.String(10), nullable=False, server_default="original"))
        batch.add_column(sa.Column("prep_run_id", sa.Integer(), nullable=True))
        batch.create_foreign_key(
            "fk_applications_prep_run_id", "prep_runs", ["prep_run_id"], ["id"], ondelete="SET NULL"
        )
    # Applications that already link a tailored resume keep sending it.
    op.execute("UPDATE applications SET resume_choice = 'tailored' WHERE resume_version_id IS NOT NULL")


def downgrade() -> None:
    with op.batch_alter_table("applications") as batch:
        batch.drop_constraint("fk_applications_prep_run_id", type_="foreignkey")
        batch.drop_column("prep_run_id")
        batch.drop_column("resume_choice")
    op.drop_index("ix_prep_items_run_id", table_name="prep_items")
    op.drop_table("prep_items")
    op.drop_index("ix_prep_runs_status", table_name="prep_runs")
    op.drop_table("prep_runs")
