"""Add ai_quota_buckets table for cross-process atomic AI quota enforcement across API and worker.

Revision ID: 0004_ai_quota_buckets
Revises: 0003_phase4_ml_analytics
Create Date: 2026-12-29
"""
from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0004_ai_quota_buckets"
down_revision: Union[str, None] = "0003_phase4_ml_analytics"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "ai_quota_buckets",
        sa.Column("bucket_key", sa.String(length=128), primary_key=True),
        sa.Column("day_utc", sa.String(length=10), nullable=False),
        sa.Column("scope", sa.String(length=16), nullable=False),
        sa.Column("used_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_ai_quota_day_scope", "ai_quota_buckets", ["day_utc", "scope"])


def downgrade() -> None:
    op.drop_index("ix_ai_quota_day_scope", table_name="ai_quota_buckets")
    op.drop_table("ai_quota_buckets")
