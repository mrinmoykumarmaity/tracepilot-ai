"""Add chat_messages and provider_metrics tables for Phase 3 persistent chatbot & telemetry.

Revision ID: 0002_chat_and_metrics
Revises: 0001_initial_schema
Create Date: 2026-12-28
"""
from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0002_chat_and_metrics"
down_revision: Union[str, None] = "0001_initial_schema"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "chat_messages",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("case_id", sa.String(length=64), sa.ForeignKey("cases.id", ondelete="CASCADE"), nullable=False),
        sa.Column("role", sa.String(length=16), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("provider", sa.String(length=32), nullable=True),
        sa.Column("model", sa.String(length=80), nullable=True),
        sa.Column("mode", sa.String(length=24), nullable=True),
        sa.Column("in_scope", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("scope_warning", sa.Text(), nullable=True),
        sa.Column("cited_evidence_json", sa.JSON(), nullable=True),
        sa.Column("cited_guides_json", sa.JSON(), nullable=True),
        sa.Column("variants_json", sa.JSON(), nullable=True),
        sa.Column("rag_source", sa.String(length=40), nullable=True),
        sa.Column("latency_ms", sa.Float(), nullable=True),
        sa.Column("usage_json", sa.JSON(), nullable=True),
        sa.Column("fallback_reason", sa.String(length=160), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_chat_case_created", "chat_messages", ["case_id", "created_at"])

    op.create_table(
        "provider_metrics",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("case_id", sa.String(length=64), sa.ForeignKey("cases.id", ondelete="CASCADE"), nullable=True),
        sa.Column("operation", sa.String(length=32), nullable=False),
        sa.Column("provider", sa.String(length=32), nullable=False),
        sa.Column("model", sa.String(length=80), nullable=True),
        sa.Column("mode", sa.String(length=24), nullable=False),
        sa.Column("verified", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("is_sample", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("latency_ms", sa.Float(), nullable=True),
        sa.Column("prompt_tokens", sa.Integer(), nullable=True),
        sa.Column("completion_tokens", sa.Integer(), nullable=True),
        sa.Column("total_tokens", sa.Integer(), nullable=True),
        sa.Column("fallback_reason", sa.String(length=160), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_provider_metrics_provider_created", "provider_metrics", ["provider", "created_at"])
    op.create_index("ix_provider_metrics_case", "provider_metrics", ["case_id"])


def downgrade() -> None:
    op.drop_index("ix_provider_metrics_case", table_name="provider_metrics")
    op.drop_index("ix_provider_metrics_provider_created", table_name="provider_metrics")
    op.drop_table("provider_metrics")
    op.drop_index("ix_chat_case_created", table_name="chat_messages")
    op.drop_table("chat_messages")
