"""Create jobs, job_search_runs and job_source_requests tables.

Revision ID: 0003_jobs
Revises: 0002_resumes_profiles
Create Date: 2026-10-18
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003_jobs"
down_revision: str | None = "0002_resumes_profiles"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "jobs",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("source", sa.String(length=30), nullable=False),
        sa.Column("source_job_id", sa.String(length=200), nullable=False),
        sa.Column("source_board", sa.String(length=100), nullable=False),
        sa.Column("title", sa.String(length=300), nullable=False),
        sa.Column("company", sa.String(length=200), nullable=False),
        sa.Column("location", sa.String(length=300), nullable=False),
        sa.Column("country", sa.String(length=60), nullable=False),
        sa.Column("work_mode", sa.String(length=10), nullable=False),
        sa.Column("remote_scope", sa.String(length=20), nullable=False),
        sa.Column("employment_type", sa.String(length=100), nullable=False),
        sa.Column("experience_level", sa.String(length=20), nullable=False),
        sa.Column("level_reason", sa.String(length=200), nullable=False),
        sa.Column("years_required", sa.Integer(), nullable=True),
        sa.Column("salary_min", sa.Integer(), nullable=True),
        sa.Column("salary_max", sa.Integer(), nullable=True),
        sa.Column("salary_currency", sa.String(length=10), nullable=False),
        sa.Column("salary_period", sa.String(length=20), nullable=False),
        sa.Column("salary_text", sa.String(length=200), nullable=False),
        sa.Column("salary_is_estimate", sa.Boolean(), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("description_is_snippet", sa.Boolean(), nullable=False),
        sa.Column("tags", sa.JSON(), nullable=False),
        sa.Column("visa_mentions", sa.JSON(), nullable=False),
        sa.Column("apply_url", sa.String(length=1000), nullable=False),
        sa.Column("source_url", sa.String(length=1000), nullable=False),
        sa.Column("posted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("source_updated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("closing_date", sa.Date(), nullable=True),
        sa.Column("first_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_checked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("status", sa.String(length=10), nullable=False),
        sa.Column("status_note", sa.String(length=300), nullable=False),
        sa.Column("dedup_key", sa.String(length=400), nullable=False),
        sa.Column(
            "duplicate_of_id",
            sa.Integer(),
            sa.ForeignKey("jobs.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("user_state", sa.String(length=15), nullable=False),
        sa.UniqueConstraint("source", "source_job_id", name="uq_jobs_source_job"),
    )
    op.create_index("ix_jobs_source", "jobs", ["source"])
    op.create_index("ix_jobs_country", "jobs", ["country"])
    op.create_index("ix_jobs_dedup_key", "jobs", ["dedup_key"])
    op.create_index("ix_jobs_duplicate_of_id", "jobs", ["duplicate_of_id"])

    op.create_table(
        "job_search_runs",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("run_id", sa.String(length=40), nullable=False),
        sa.Column("source", sa.String(length=30), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("message", sa.String(length=500), nullable=False),
        sa.Column("queries", sa.JSON(), nullable=False),
        sa.Column("notes", sa.JSON(), nullable=False),
        sa.Column("requests_made", sa.Integer(), nullable=False),
        sa.Column("fetched_count", sa.Integer(), nullable=False),
        sa.Column("kept_count", sa.Integer(), nullable=False),
        sa.Column("new_count", sa.Integer(), nullable=False),
        sa.Column("updated_count", sa.Integer(), nullable=False),
        sa.Column("closed_count", sa.Integer(), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_job_search_runs_run_id", "job_search_runs", ["run_id"])

    op.create_table(
        "job_source_requests",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("source", sa.String(length=30), nullable=False),
        sa.Column("query_key", sa.String(length=300), nullable=False),
        sa.Column("status_code", sa.Integer(), nullable=True),
        sa.Column("requested_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_job_source_requests_source", "job_source_requests", ["source"])
    op.create_index("ix_job_source_requests_query_key", "job_source_requests", ["query_key"])


def downgrade() -> None:
    op.drop_index("ix_job_source_requests_query_key", table_name="job_source_requests")
    op.drop_index("ix_job_source_requests_source", table_name="job_source_requests")
    op.drop_table("job_source_requests")
    op.drop_index("ix_job_search_runs_run_id", table_name="job_search_runs")
    op.drop_table("job_search_runs")
    op.drop_index("ix_jobs_duplicate_of_id", table_name="jobs")
    op.drop_index("ix_jobs_dedup_key", table_name="jobs")
    op.drop_index("ix_jobs_country", table_name="jobs")
    op.drop_index("ix_jobs_source", table_name="jobs")
    op.drop_table("jobs")
