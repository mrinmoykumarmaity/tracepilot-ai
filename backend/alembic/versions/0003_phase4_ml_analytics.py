"""Add Phase 4 ML anomaly detection, feature store, model registry, and evaluation tables.

Revision ID: 0003_phase4_ml_analytics
Revises: 0002_chat_and_metrics
Create Date: 2026-12-29
"""
from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0003_phase4_ml_analytics"
down_revision: Union[str, None] = "0002_chat_and_metrics"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "ml_model_versions",
        sa.Column("version", sa.String(length=64), primary_key=True),
        sa.Column("algorithm", sa.String(length=40), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("training_rows", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("feature_names_json", sa.JSON(), nullable=False),
        sa.Column("thresholds_json", sa.JSON(), nullable=False),
        sa.Column("metrics_json", sa.JSON(), nullable=False),
        sa.Column("artifact_path", sa.String(length=255), nullable=False),
        sa.Column("train_sha256", sa.String(length=64), nullable=True),
        sa.Column("trained_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
    )

    op.create_table(
        "anomaly_results",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("case_id", sa.String(length=64), sa.ForeignKey("cases.id", ondelete="CASCADE"), nullable=False, unique=True),
        sa.Column("model_version", sa.String(length=64), nullable=True),
        sa.Column("available", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("status", sa.String(length=120), nullable=False),
        sa.Column("severity", sa.String(length=16), nullable=True),
        sa.Column("anomaly_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("max_anomaly_score", sa.Float(), nullable=True),
        sa.Column("mean_anomaly_score", sa.Float(), nullable=True),
        sa.Column("detected_patterns_json", sa.JSON(), nullable=False),
        sa.Column("flagged_minutes_json", sa.JSON(), nullable=False),
        sa.Column("explanation", sa.Text(), nullable=True),
        sa.Column("recommendations_json", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_anomaly_results_case", "anomaly_results", ["case_id"])
    op.create_index("ix_anomaly_results_severity_created", "anomaly_results", ["severity", "created_at"])

    op.create_table(
        "anomaly_features",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("case_id", sa.String(length=64), sa.ForeignKey("cases.id", ondelete="CASCADE"), nullable=False),
        sa.Column("minute_label", sa.String(length=32), nullable=False),
        sa.Column("is_incident_summary", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("features_json", sa.JSON(), nullable=False),
        sa.Column("anomaly_flag", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("anomaly_score", sa.Float(), nullable=True),
        sa.Column("severity", sa.String(length=16), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_anomaly_features_case_minute", "anomaly_features", ["case_id", "minute_label"])

    op.create_table(
        "evaluation_runs",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("run_type", sa.String(length=24), nullable=False),
        sa.Column("mode", sa.String(length=24), nullable=False),
        sa.Column("model_version", sa.String(length=64), nullable=True),
        sa.Column("total_cases", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("accuracy_pct", sa.Float(), nullable=False, server_default="0"),
        sa.Column("precision_macro", sa.Float(), nullable=True),
        sa.Column("recall_macro", sa.Float(), nullable=True),
        sa.Column("f1_macro", sa.Float(), nullable=True),
        sa.Column("fpr", sa.Float(), nullable=True),
        sa.Column("fnr", sa.Float(), nullable=True),
        sa.Column("citation_validity_pct", sa.Float(), nullable=True),
        sa.Column("fallback_rate_pct", sa.Float(), nullable=True),
        sa.Column("avg_latency_ms", sa.Float(), nullable=True),
        sa.Column("p50_latency_ms", sa.Float(), nullable=True),
        sa.Column("p95_latency_ms", sa.Float(), nullable=True),
        sa.Column("confusion_matrix_json", sa.JSON(), nullable=False),
        sa.Column("metrics_json", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_eval_runs_type_created", "evaluation_runs", ["run_type", "created_at"])

    # Performance indexes for analytics filters
    op.create_index("ix_cases_service_created", "cases", ["service", "created_at"])


def downgrade() -> None:
    op.drop_index("ix_cases_service_created", table_name="cases")
    op.drop_index("ix_eval_runs_type_created", table_name="evaluation_runs")
    op.drop_table("evaluation_runs")
    op.drop_index("ix_anomaly_features_case_minute", table_name="anomaly_features")
    op.drop_table("anomaly_features")
    op.drop_index("ix_anomaly_results_severity_created", table_name="anomaly_results")
    op.drop_index("ix_anomaly_results_case", table_name="anomaly_results")
    op.drop_table("anomaly_results")
    op.drop_table("ml_model_versions")
