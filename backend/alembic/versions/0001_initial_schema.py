"""Initial TracePilot schema (MySQL 8.4 and SQLite compatible).

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-12-28
"""
from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0001_initial_schema"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("login", sa.String(length=120), nullable=False),
        sa.Column("password_hash", sa.String(length=255), nullable=False),
        sa.Column("role", sa.String(length=24), nullable=False, server_default="user"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("login", name="uq_users_login"),
    )
    op.create_index("ix_users_login", "users", ["login"], unique=True)

    op.create_table(
        "guide_chunks",
        sa.Column("guide_ref", sa.String(length=64), primary_key=True),
        sa.Column("runbook_id", sa.String(length=16), nullable=False),
        sa.Column("version", sa.String(length=16), nullable=False),
        sa.Column("section", sa.String(length=16), nullable=False),
        sa.Column("failure_class", sa.String(length=40), nullable=False),
        sa.Column("heading", sa.String(length=200), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("index_key", sa.String(length=128), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_guide_class_active", "guide_chunks", ["failure_class", "is_active"])

    op.create_table(
        "cases",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("owner_id", sa.String(length=64), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("service", sa.String(length=80), nullable=False),
        sa.Column("window_start", sa.DateTime(timezone=True), nullable=False),
        sa.Column("window_end", sa.DateTime(timezone=True), nullable=False),
        sa.Column("is_sample", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("sample_id", sa.String(length=64), nullable=True),
        sa.Column("idem_key", sa.String(length=128), nullable=True),
        sa.Column("request_fingerprint", sa.String(length=64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("purge_after", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("owner_id", "idem_key", name="uq_cases_owner_idem_key"),
    )
    op.create_index("ix_cases_owner_created", "cases", ["owner_id", "created_at"])
    op.create_index("ix_cases_deleted_purge", "cases", ["deleted_at", "purge_after"])

    op.create_table(
        "jobs",
        sa.Column("case_id", sa.String(length=64), sa.ForeignKey("cases.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("state", sa.String(length=24), nullable=False, server_default="queued"),
        sa.Column("stage", sa.String(length=32), nullable=False, server_default="queued"),
        sa.Column("lease_token", sa.String(length=64), nullable=True),
        sa.Column("lease_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("heartbeat_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("tries", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("deadline_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("quality_json", sa.JSON(), nullable=True),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("stage_timings_json", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_jobs_state_lease", "jobs", ["state", "lease_expires_at"])

    op.create_table(
        "uploads",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("case_id", sa.String(length=64), sa.ForeignKey("cases.id", ondelete="CASCADE"), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("object_key", sa.String(length=255), nullable=False),
        sa.Column("original_name", sa.String(length=255), nullable=False),
        sa.Column("bytes", sa.Integer(), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_uploads_case_kind", "uploads", ["case_id", "kind"])
    op.create_index("ix_uploads_expires", "uploads", ["expires_at", "deleted_at"])

    op.create_table(
        "evidence",
        sa.Column("case_id", sa.String(length=64), sa.ForeignKey("cases.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("ref", sa.String(length=32), primary_key=True),
        sa.Column("upload_id", sa.String(length=64), nullable=True),
        sa.Column("kind", sa.String(length=24), nullable=False),
        sa.Column("title", sa.String(length=160), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("locator_json", sa.JSON(), nullable=False),
        sa.Column("event_ts", sa.DateTime(timezone=True), nullable=True),
        sa.Column("safe_facts_json", sa.JSON(), nullable=False),
    )
    op.create_index("ix_evidence_case_event_ts", "evidence", ["case_id", "event_ts"])

    op.create_table(
        "reports",
        sa.Column("case_id", sa.String(length=64), sa.ForeignKey("cases.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("classification", sa.String(length=40), nullable=False),
        sa.Column("mode", sa.String(length=20), nullable=False),
        sa.Column("body_json", sa.JSON(), nullable=False),
        sa.Column("versions_json", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_reports_classification", "reports", ["classification"])

    op.create_table(
        "citations",
        sa.Column("case_id", sa.String(length=64), sa.ForeignKey("cases.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("ordinal", sa.Integer(), primary_key=True),
        sa.Column("evidence_ref", sa.String(length=32), nullable=True),
        sa.Column("guide_ref", sa.String(length=64), sa.ForeignKey("guide_chunks.guide_ref"), nullable=True),
        sa.Column("claim_id", sa.String(length=64), nullable=False),
        sa.ForeignKeyConstraint(["case_id", "evidence_ref"], ["evidence.case_id", "evidence.ref"], ondelete="CASCADE"),
        sa.CheckConstraint(
            "(evidence_ref IS NOT NULL AND guide_ref IS NULL) OR (evidence_ref IS NULL AND guide_ref IS NOT NULL)",
            name="ck_citations_exactly_one_target",
        ),
    )


def downgrade() -> None:
    op.drop_table("citations")
    op.drop_index("ix_reports_classification", table_name="reports")
    op.drop_table("reports")
    op.drop_index("ix_evidence_case_event_ts", table_name="evidence")
    op.drop_table("evidence")
    op.drop_index("ix_uploads_expires", table_name="uploads")
    op.drop_index("ix_uploads_case_kind", table_name="uploads")
    op.drop_table("uploads")
    op.drop_index("ix_jobs_state_lease", table_name="jobs")
    op.drop_table("jobs")
    op.drop_index("ix_cases_deleted_purge", table_name="cases")
    op.drop_index("ix_cases_owner_created", table_name="cases")
    op.drop_table("cases")
    op.drop_index("ix_guide_class_active", table_name="guide_chunks")
    op.drop_table("guide_chunks")
    op.drop_index("ix_users_login", table_name="users")
    op.drop_table("users")
