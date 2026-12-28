"""Shared Pydantic schemas for TracePilot API, worker pipeline, hybrid AI validation, comparison, and reports."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal, Optional
from pydantic import BaseModel, ConfigDict, Field, field_validator


JobState = Literal["queued", "running", "completed", "failed"]
JobStage = Literal["queued", "parsing", "classification", "retrieval", "explanation", "verification", "publishing", "completed", "failed"]
ReportMode = Literal["rules_only", "assisted"]
AIProviderChoice = Literal["ollama", "groq", "auto", "compare"]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class RedactedAttempt(BaseModel):
    """Sanitized single request attempt record."""

    model_config = ConfigDict(extra="ignore")

    line_number: int
    ts: datetime
    minute_bucket: str
    service: str
    attempt_id: str
    status: Optional[int] = None
    error_code: Optional[str] = None
    latency_ms: Optional[float] = None
    retry_after_s: Optional[int] = None
    peer_alias: Optional[str] = None
    dependency: Optional[str] = None
    method: Optional[str] = None
    path_sanitized: Optional[str] = None
    is_failure: bool = False
    classification: Optional[str] = None
    conflict_reason: Optional[str] = None


class SkippedLine(BaseModel):
    line_number: int
    reason: str


class InputQuality(BaseModel):
    total_lines: int = 0
    accepted_rows: int = 0
    skipped_lines: int = 0
    duplicate_rows: int = 0
    conflicting_duplicate_rows: int = 0
    out_of_window_rows: int = 0
    skipped_samples: list[SkippedLine] = Field(default_factory=list)
    pcap_attached: bool = False
    pcap_packets_inspected: int = 0
    pcap_packets_retained: int = 0
    pcap_clock_aligned: Optional[bool] = None
    notes: list[str] = Field(default_factory=list)


class MinuteBucketCount(BaseModel):
    minute: str
    label: str
    attempts: int
    failures: int
    successes: int
    failure_rate_pct: float
    dominant_signal: Optional[str] = None
    counts_by_class: dict[str, int] = Field(default_factory=dict)
    median_latency_ms: Optional[float] = None
    anomaly_flag: bool = False
    anomaly_score: Optional[float] = None
    anomaly_severity: Optional[str] = None


class EvidenceItem(BaseModel):
    ref: str
    kind: Literal["aggregate", "log_line", "pcap_context"]
    title: str
    summary: str
    locator: dict[str, Any] = Field(default_factory=dict)
    event_ts: Optional[str] = None
    safe_facts: dict[str, Any] = Field(default_factory=dict)
    upload_kind: Optional[Literal["log", "pcap"]] = None


class RecommendedAction(StrictModel):
    code: str
    title: str
    summary: str
    source: str
    guide_ref: str
    version: str
    section: str


class CompetingSignal(BaseModel):
    classification: str
    label: str
    count: int
    share_pct: float


class AIExplanationDraft(StrictModel):
    """Strict Pydantic schema for LLM structured output validation."""

    classification: str
    finding: str = Field(..., min_length=5, max_length=700)
    root_cause_explanation: Optional[str] = Field(default=None, max_length=1200)
    evidence_ids: list[str] = Field(..., min_length=1, max_length=10)
    action_codes: list[str] = Field(default_factory=list, max_length=3)
    guide_refs: list[str] = Field(default_factory=list, max_length=3)
    limitations: list[str] = Field(default_factory=list, max_length=5)

    @field_validator("finding")
    @classmethod
    def no_control_chars(cls, value: str) -> str:
        cleaned = " ".join(value.split())
        if not cleaned:
            raise ValueError("Finding cannot be blank.")
        return cleaned


class TokenUsage(BaseModel):
    prompt_tokens: Optional[int] = None
    completion_tokens: Optional[int] = None
    total_tokens: Optional[int] = None


class ProviderRunResult(BaseModel):
    """Captured metadata and validated output for one AI provider invocation."""

    provider: str  # ollama | groq | disabled
    model: Optional[str] = None
    mode: ReportMode = "rules_only"
    verified: bool = False
    finding: Optional[str] = None
    root_cause_explanation: Optional[str] = None
    evidence_ids: list[str] = Field(default_factory=list)
    guide_refs: list[str] = Field(default_factory=list)
    action_codes: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    latency_ms: Optional[float] = None
    usage: Optional[TokenUsage] = None
    fallback_reason: Optional[str] = None
    error: Optional[str] = None


class RAGContextSummary(BaseModel):
    source: str = "exact_class_lookup"  # chroma | exact_class_lookup | none_required | no_guide_match
    embedding_backend: Optional[str] = None
    matched_refs: list[dict[str, Any]] = Field(default_factory=list)


class AgentTraceStep(BaseModel):
    """Structured audit trace for one agent in the 8-agent LangGraph workflow."""

    agent: str
    status: Literal["completed", "skipped", "fallback"] = "completed"
    duration_ms: float = 0.0
    summary: str = ""
    output_schema: str = ""


class DualRouterResult(BaseModel):
    """Sanitized result from tracepilot_dual.analyse() (never contains secrets)."""

    mode: str = "rules_only"
    classification: str
    attempts: int
    failed: int
    notice: Optional[str] = None
    reason: Optional[str] = None
    results: list[dict[str, Any]] = Field(default_factory=list)


class ReportVersions(BaseModel):
    rules_version: str
    prompt_version: str
    index_version: str
    runbook_version: str
    ai_provider: str = "disabled"
    ai_model: Optional[str] = None
    requested_provider: Optional[str] = None


class AnomalySummary(BaseModel):
    available: bool = False
    status: str = "Baseline unavailable"
    flagged_minutes: list[str] = Field(default_factory=list)
    method: str = "IsolationForest"
    model_version: Optional[str] = None
    severity: Optional[str] = None  # Low | Medium | High | Critical
    anomaly_count: int = 0
    max_anomaly_score: Optional[float] = None
    mean_anomaly_score: Optional[float] = None
    patterns: list[str] = Field(default_factory=list)
    explanation: Optional[str] = None
    recommendations: list[str] = Field(default_factory=list)
    severity_rules: Optional[str] = None
    note: str = "Baseline unavailable. Anomaly highlights remain isolated from failure classification."


class HistoricalComparison(BaseModel):
    available: bool = False
    sample_size: int = 0
    service: str = ""
    classification: str = ""
    avg_prior_failure_rate_pct: Optional[float] = None
    avg_prior_attempts: Optional[float] = None
    avg_prior_duration_ms: Optional[float] = None
    failure_rate_delta_pct: Optional[float] = None
    summary: str = "No prior comparable incidents recorded yet."
    similar_cases: list[dict[str, Any]] = Field(default_factory=list)


class VerifiedReport(BaseModel):
    case_id: str
    service: str
    is_sample: bool
    sample_id: Optional[str] = None
    window_start: str
    window_end: str
    classification: str
    classification_label: str
    mode: ReportMode
    requested_provider: str = "auto"
    fallback_reason: Optional[str] = None
    attempts: int
    failures: int
    successes: int
    failure_rate_pct: float
    unit_label: str = "attempts"
    first_affected_minute: Optional[str] = None
    finding: str
    root_cause_explanation: Optional[str] = None
    competing_signals: list[CompetingSignal] = Field(default_factory=list)
    missing_evidence_request: Optional[str] = None
    evidence: list[EvidenceItem] = Field(default_factory=list)
    timeline: list[MinuteBucketCount] = Field(default_factory=list)
    actions: list[RecommendedAction] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    input_quality: InputQuality
    anomaly_summary: AnomalySummary = Field(default_factory=AnomalySummary)
    historical_comparison: Optional[HistoricalComparison] = None
    ai_usage: Optional[TokenUsage] = None
    ai_latency_ms: Optional[float] = None
    ai_runs: list[ProviderRunResult] = Field(default_factory=list)
    dual_router: Optional[DualRouterResult] = None
    agent_trace: list[AgentTraceStep] = Field(default_factory=list)
    rag_context: Optional[RAGContextSummary] = None
    versions: ReportVersions
    created_at: str


class ChatMessage(StrictModel):
    role: Literal["user", "assistant"]
    content: str = Field(..., min_length=1, max_length=1000)


class QuestionRequest(StrictModel):
    question: str = Field(..., min_length=3, max_length=500)
    provider: Optional[AIProviderChoice] = None
    history: list[ChatMessage] = Field(default_factory=list, max_length=10)


class QuestionAnswerVariant(BaseModel):
    provider: str
    model: Optional[str] = None
    mode: ReportMode = "rules_only"
    answer: str
    cited_evidence_ids: list[str] = Field(default_factory=list)
    cited_guide_refs: list[str] = Field(default_factory=list)
    latency_ms: Optional[float] = None
    usage: Optional[TokenUsage] = None
    fallback_reason: Optional[str] = None


class QuestionResponse(BaseModel):
    case_id: str
    answer: str
    in_scope: bool
    scope_warning: Optional[str] = None
    cited_evidence_ids: list[str] = Field(default_factory=list)
    cited_guide_refs: list[str] = Field(default_factory=list)
    mode: ReportMode = "rules_only"
    provider: str = "rules_only"
    model: Optional[str] = None
    latency_ms: Optional[float] = None
    usage: Optional[TokenUsage] = None
    fallback_reason: Optional[str] = None
    rag_source: Optional[str] = None
    variants: list[QuestionAnswerVariant] = Field(default_factory=list)


class AnalyzeRequest(StrictModel):
    provider: AIProviderChoice = "auto"


class ErrorResponse(BaseModel):
    error_code: str
    message: str
    request_id: str
    details: Optional[dict[str, Any]] = None
