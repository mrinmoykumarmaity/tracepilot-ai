"""SQLAlchemy 2.0 ORM models for TracePilot.

Tables: users, cases, jobs, uploads, evidence, reports, guide_chunks, citations.
Plus an `attempt_rows` table to back timeline/minute filtering on GET /api/v1/cases/{id}/evidence.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class User(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    login: Mapped[str] = mapped_column(String(120), unique=True, nullable=False, index=True)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(String(24), nullable=False, default="user")  # user | guest
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    cases: Mapped[list["Case"]] = relationship("Case", back_populates="owner")


class Case(Base):
    __tablename__ = "cases"
    __table_args__ = (
        UniqueConstraint("owner_id", "idem_key", name="uq_cases_owner_idem_key"),
        Index("ix_cases_owner_created", "owner_id", "created_at"),
        Index("ix_cases_deleted_purge", "deleted_at", "purge_after"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    owner_id: Mapped[str] = mapped_column(String(64), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    service: Mapped[str] = mapped_column(String(80), nullable=False)
    window_start: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    window_end: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    is_sample: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    sample_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    idem_key: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    request_fingerprint: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    deleted_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    purge_after: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    owner: Mapped["User"] = relationship("User", back_populates="cases")
    job: Mapped[Optional["Job"]] = relationship("Job", back_populates="case", uselist=False, cascade="all, delete-orphan")
    uploads: Mapped[list["Upload"]] = relationship("Upload", back_populates="case", cascade="all, delete-orphan")
    evidence_items: Mapped[list["Evidence"]] = relationship("Evidence", back_populates="case", cascade="all, delete-orphan")
    report: Mapped[Optional["Report"]] = relationship("Report", back_populates="case", uselist=False, cascade="all, delete-orphan")
    citations: Mapped[list["Citation"]] = relationship("Citation", back_populates="case", cascade="all, delete-orphan")


class Job(Base):
    __tablename__ = "jobs"
    __table_args__ = (
        Index("ix_jobs_state_lease", "state", "lease_expires_at"),
    )

    case_id: Mapped[str] = mapped_column(String(64), ForeignKey("cases.id", ondelete="CASCADE"), primary_key=True)
    state: Mapped[str] = mapped_column(String(24), nullable=False, default="queued")  # queued | running | completed | failed
    stage: Mapped[str] = mapped_column(String(32), nullable=False, default="queued")
    lease_token: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    lease_expires_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    heartbeat_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    tries: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    deadline_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    quality_json: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    error_code: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    stage_timings_json: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    case: Mapped["Case"] = relationship("Case", back_populates="job")


class Upload(Base):
    __tablename__ = "uploads"
    __table_args__ = (
        Index("ix_uploads_case_kind", "case_id", "kind"),
        Index("ix_uploads_expires", "expires_at", "deleted_at"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    case_id: Mapped[str] = mapped_column(String(64), ForeignKey("cases.id", ondelete="CASCADE"), nullable=False)
    kind: Mapped[str] = mapped_column(String(16), nullable=False)  # log | pcap
    object_key: Mapped[str] = mapped_column(String(255), nullable=False)
    original_name: Mapped[str] = mapped_column(String(255), nullable=False)
    bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    deleted_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    case: Mapped["Case"] = relationship("Case", back_populates="uploads")


class Evidence(Base):
    __tablename__ = "evidence"
    __table_args__ = (
        Index("ix_evidence_case_event_ts", "case_id", "event_ts"),
    )

    case_id: Mapped[str] = mapped_column(String(64), ForeignKey("cases.id", ondelete="CASCADE"), primary_key=True)
    ref: Mapped[str] = mapped_column(String(32), primary_key=True)
    upload_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    kind: Mapped[str] = mapped_column(String(24), nullable=False)  # aggregate | log_line | pcap_context | attempt_row
    title: Mapped[str] = mapped_column(String(160), nullable=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    locator_json: Mapped[dict] = mapped_column(JSON, nullable=False)
    event_ts: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    safe_facts_json: Mapped[dict] = mapped_column(JSON, nullable=False)

    case: Mapped["Case"] = relationship("Case", back_populates="evidence_items")


class Report(Base):
    __tablename__ = "reports"

    case_id: Mapped[str] = mapped_column(String(64), ForeignKey("cases.id", ondelete="CASCADE"), primary_key=True)
    classification: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    mode: Mapped[str] = mapped_column(String(20), nullable=False)  # rules_only | assisted
    body_json: Mapped[dict] = mapped_column(JSON, nullable=False)
    versions_json: Mapped[dict] = mapped_column(JSON, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    case: Mapped["Case"] = relationship("Case", back_populates="report")


class GuideChunk(Base):
    __tablename__ = "guide_chunks"
    __table_args__ = (
        Index("ix_guide_class_active", "failure_class", "is_active"),
    )

    guide_ref: Mapped[str] = mapped_column(String(64), primary_key=True)  # e.g. R01:v1:s2
    runbook_id: Mapped[str] = mapped_column(String(16), nullable=False)
    version: Mapped[str] = mapped_column(String(16), nullable=False)
    section: Mapped[str] = mapped_column(String(16), nullable=False)
    failure_class: Mapped[str] = mapped_column(String(40), nullable=False)
    heading: Mapped[str] = mapped_column(String(200), nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    index_key: Mapped[str] = mapped_column(String(128), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class Citation(Base):
    __tablename__ = "citations"
    __table_args__ = (
        ForeignKeyConstraint(
            ["case_id", "evidence_ref"],
            ["evidence.case_id", "evidence.ref"],
            ondelete="CASCADE",
        ),
        CheckConstraint(
            "(evidence_ref IS NOT NULL AND guide_ref IS NULL) OR (evidence_ref IS NULL AND guide_ref IS NOT NULL)",
            name="ck_citations_exactly_one_target",
        ),
    )

    case_id: Mapped[str] = mapped_column(String(64), ForeignKey("cases.id", ondelete="CASCADE"), primary_key=True)
    ordinal: Mapped[int] = mapped_column(Integer, primary_key=True)
    evidence_ref: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    guide_ref: Mapped[Optional[str]] = mapped_column(String(64), ForeignKey("guide_chunks.guide_ref"), nullable=True)
    claim_id: Mapped[str] = mapped_column(String(64), nullable=False)

    case: Mapped["Case"] = relationship("Case", back_populates="citations")


class ChatMessageRecord(Base):
    """Persistent incident-specific AI chatbot messages, strictly owner-isolated via Case FK cascade."""

    __tablename__ = "chat_messages"
    __table_args__ = (
        Index("ix_chat_case_created", "case_id", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    case_id: Mapped[str] = mapped_column(String(64), ForeignKey("cases.id", ondelete="CASCADE"), nullable=False)
    role: Mapped[str] = mapped_column(String(16), nullable=False)  # user | assistant
    content: Mapped[str] = mapped_column(Text, nullable=False)
    provider: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    model: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    mode: Mapped[Optional[str]] = mapped_column(String(24), nullable=True)
    in_scope: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    scope_warning: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    cited_evidence_json: Mapped[Optional[list]] = mapped_column(JSON, nullable=True)
    cited_guides_json: Mapped[Optional[list]] = mapped_column(JSON, nullable=True)
    variants_json: Mapped[Optional[list]] = mapped_column(JSON, nullable=True)
    rag_source: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    latency_ms: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    usage_json: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    fallback_reason: Mapped[Optional[str]] = mapped_column(String(160), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class ProviderMetric(Base):
    """Measured AI provider latency, token usage, verification, and fallback telemetry (zero secrets)."""

    __tablename__ = "provider_metrics"
    __table_args__ = (
        Index("ix_provider_metrics_provider_created", "provider", "created_at"),
        Index("ix_provider_metrics_case", "case_id"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    case_id: Mapped[Optional[str]] = mapped_column(String(64), ForeignKey("cases.id", ondelete="CASCADE"), nullable=True)
    operation: Mapped[str] = mapped_column(String(32), nullable=False)  # report | reanalyze | chatbot | dual_check
    provider: Mapped[str] = mapped_column(String(32), nullable=False)   # ollama | groq | rules_only
    model: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    mode: Mapped[str] = mapped_column(String(24), nullable=False)       # assisted | rules_only
    verified: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_sample: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    latency_ms: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    prompt_tokens: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    completion_tokens: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    total_tokens: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    fallback_reason: Mapped[Optional[str]] = mapped_column(String(160), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class MLModelVersion(Base):
    """Registered ML anomaly detection model versions with thresholds and calibration metrics."""

    __tablename__ = "ml_model_versions"

    version: Mapped[str] = mapped_column(String(64), primary_key=True)
    algorithm: Mapped[str] = mapped_column(String(40), nullable=False, default="IsolationForest")
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="active")
    training_rows: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    feature_names_json: Mapped[list] = mapped_column(JSON, nullable=False)
    thresholds_json: Mapped[dict] = mapped_column(JSON, nullable=False)
    metrics_json: Mapped[dict] = mapped_column(JSON, nullable=False)
    artifact_path: Mapped[str] = mapped_column(String(255), nullable=False)
    train_sha256: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    trained_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class AnomalyResult(Base):
    """Incident-level ML anomaly detection outcome (isolated from deterministic classification)."""

    __tablename__ = "anomaly_results"
    __table_args__ = (
        Index("ix_anomaly_results_case", "case_id"),
        Index("ix_anomaly_results_severity_created", "severity", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    case_id: Mapped[str] = mapped_column(String(64), ForeignKey("cases.id", ondelete="CASCADE"), nullable=False, unique=True)
    model_version: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    available: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    status: Mapped[str] = mapped_column(String(120), nullable=False)
    severity: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)  # Low | Medium | High | Critical
    anomaly_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    max_anomaly_score: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    mean_anomaly_score: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    detected_patterns_json: Mapped[list] = mapped_column(JSON, nullable=False)
    flagged_minutes_json: Mapped[list] = mapped_column(JSON, nullable=False)
    explanation: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    recommendations_json: Mapped[list] = mapped_column(JSON, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class AnomalyFeature(Base):
    """Per-minute and incident-summary engineered ML features (zero raw logs or PII)."""

    __tablename__ = "anomaly_features"
    __table_args__ = (
        Index("ix_anomaly_features_case_minute", "case_id", "minute_label"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    case_id: Mapped[str] = mapped_column(String(64), ForeignKey("cases.id", ondelete="CASCADE"), nullable=False)
    minute_label: Mapped[str] = mapped_column(String(32), nullable=False)
    is_incident_summary: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    features_json: Mapped[dict] = mapped_column(JSON, nullable=False)
    anomaly_flag: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    anomaly_score: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    severity: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class EvaluationRun(Base):
    """Persisted classification and anomaly model benchmark evaluation runs."""

    __tablename__ = "evaluation_runs"
    __table_args__ = (
        Index("ix_eval_runs_type_created", "run_type", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    run_type: Mapped[str] = mapped_column(String(24), nullable=False)  # classification | anomaly
    mode: Mapped[str] = mapped_column(String(24), nullable=False)
    model_version: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    total_cases: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    accuracy_pct: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    precision_macro: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    recall_macro: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    f1_macro: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    fpr: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    fnr: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    citation_validity_pct: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    fallback_rate_pct: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    avg_latency_ms: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    p50_latency_ms: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    p95_latency_ms: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    confusion_matrix_json: Mapped[dict] = mapped_column(JSON, nullable=False)
    metrics_json: Mapped[dict] = mapped_column(JSON, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class AIQuotaBucket(Base):
    """Cross-process atomic SQL-backed daily AI quota bucket shared by API and worker processes."""

    __tablename__ = "ai_quota_buckets"
    __table_args__ = (
        Index("ix_ai_quota_day_scope", "day_utc", "scope"),
    )

    bucket_key: Mapped[str] = mapped_column(String(128), primary_key=True)
    day_utc: Mapped[str] = mapped_column(String(10), nullable=False)
    scope: Mapped[str] = mapped_column(String(16), nullable=False)  # global | guest
    used_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)
