export type JobState = 'queued' | 'running' | 'completed' | 'failed';
export type AIProviderChoice = 'ollama' | 'groq' | 'auto' | 'compare';

export interface SessionInfo {
  access_token: string;
  token_type: string;
  expires_in: number;
  user_id: string;
  login: string;
  role: 'user' | 'guest';
  sample_only: boolean;
}

export interface SampleItem {
  sample_id: string;
  title: string;
  description: string;
  service: string;
  window_start: string;
  window_end: string;
  has_pcap: boolean;
  synthetic: boolean;
  tags: string[];
}

export interface AIStatusResponse {
  ai_enabled: boolean;
  default_provider: string;
  timeout_seconds: number;
  ollama: {
    provider: string;
    configured_model: string;
    embed_model: string;
    base_url: string;
    reachable: boolean;
    model_available: boolean;
    embed_model_available: boolean;
    available_models: string[];
    latency_ms: number | null;
    error: string | null;
  };
  groq: {
    provider: string;
    enabled: boolean;
    configured: boolean;
    configured_model: string;
    synthetic_only: boolean;
    reachable: boolean;
    latency_ms: number | null;
    error: string | null;
  };
  rag: {
    installed: boolean;
    ready: boolean;
    collection: string;
    chunk_count: number;
    embedding_backend: string;
    reason: string | null;
  };
}

export interface TokenUsage {
  prompt_tokens: number | null;
  completion_tokens: number | null;
  total_tokens: number | null;
}

export interface ProviderRunResult {
  provider: string;
  model: string | null;
  mode: 'rules_only' | 'assisted';
  verified: boolean;
  finding: string | null;
  root_cause_explanation: string | null;
  evidence_ids: string[];
  guide_refs: string[];
  action_codes: string[];
  limitations: string[];
  latency_ms: number | null;
  usage: TokenUsage | null;
  fallback_reason: string | null;
  error: string | null;
}

export interface RAGContextSummary {
  source: string;
  embedding_backend: string | null;
  matched_refs: { guide_ref: string; heading: string; similarity: number | null }[];
}

export interface AgentTraceStep {
  agent: string;
  status: 'completed' | 'skipped' | 'fallback';
  duration_ms: number;
  summary: string;
  output_schema: string;
}

export interface DualRouterResult {
  mode: string;
  classification: string;
  attempts: number;
  failed: number;
  notice?: string | null;
  reason?: string | null;
  results: {
    provider: string;
    ok: boolean;
    model?: string;
    draft?: string;
    error?: string;
    elapsed_ms?: number;
  }[];
}

export interface PersistedChatMessage {
  id: string;
  role: 'user' | 'assistant';
  content: string;
  provider?: string | null;
  model?: string | null;
  mode?: 'rules_only' | 'assisted' | null;
  in_scope: boolean;
  scope_warning?: string | null;
  cited_evidence_ids: string[];
  cited_guide_refs: string[];
  variants: QuestionAnswerVariant[];
  rag_source?: string | null;
  latency_ms?: number | null;
  usage?: TokenUsage | null;
  fallback_reason?: string | null;
  created_at?: string | null;
}

export interface AIMetricsResponse {
  summary: {
    provider: string;
    model: string;
    calls: number;
    avg_latency_ms: number | null;
    total_tokens: number;
  }[];
  recent: {
    id: string;
    case_id: string | null;
    operation: string;
    provider: string;
    model: string | null;
    mode: string;
    verified: boolean;
    is_sample: boolean;
    latency_ms: number | null;
    prompt_tokens: number | null;
    completion_tokens: number | null;
    total_tokens: number | null;
    fallback_reason: string | null;
    created_at: string | null;
  }[];
}

export interface RAGSearchResponse {
  query: string;
  failure_class: string;
  source: string;
  count: number;
  results: {
    guide_ref: string;
    runbook_id: string;
    version: string;
    section: string;
    heading: string;
    text: string;
    similarity: number;
    embedding_backend?: string;
  }[];
}

export interface CaseSummary {
  id: string;
  service: string;
  window_start: string;
  window_end: string;
  is_sample: boolean;
  sample_id: string | null;
  state: JobState;
  stage: string;
  classification: string | null;
  mode: 'rules_only' | 'assisted' | null;
  attempts: number | null;
  failures: number | null;
  failure_rate_pct: number | null;
  created_at: string;
  error_message: string | null;
}

export interface InputQuality {
  total_lines: number;
  accepted_rows: number;
  skipped_lines: number;
  duplicate_rows: number;
  conflicting_duplicate_rows: number;
  out_of_window_rows: number;
  skipped_samples: { line_number: number; reason: string }[];
  pcap_attached: boolean;
  pcap_packets_inspected: number;
  pcap_packets_retained: number;
  pcap_clock_aligned: boolean | null;
  notes: string[];
}

export interface CaseStatus {
  id: string;
  service: string;
  window_start: string;
  window_end: string;
  is_sample: boolean;
  sample_id: string | null;
  state: JobState;
  stage: string;
  tries: number;
  quality: InputQuality | null;
  stage_timings_ms: Record<string, number> | null;
  error_code: string | null;
  error_message: string | null;
  report_ready: boolean;
  classification: string | null;
  mode: 'rules_only' | 'assisted' | null;
  created_at: string;
  completed_at: string | null;
}

export interface MinuteBucket {
  minute: string;
  label: string;
  attempts: number;
  failures: number;
  successes: number;
  failure_rate_pct: number;
  dominant_signal: string | null;
  counts_by_class: Record<string, number>;
  median_latency_ms: number | null;
  anomaly_flag: boolean;
  anomaly_score: number | null;
  anomaly_severity?: string | null;
}

export interface EvidenceItem {
  ref: string;
  kind: 'aggregate' | 'log_line' | 'pcap_context' | 'attempt_row';
  title: string;
  summary: string;
  locator: Record<string, unknown>;
  event_ts: string | null;
  safe_facts: Record<string, unknown>;
}

export interface CompetingSignal {
  classification: string;
  label: string;
  count: number;
  share_pct: number;
}

export interface RecommendedAction {
  code: string;
  title: string;
  summary: string;
  source: string;
  guide_ref: string;
  version: string;
  section: string;
}

export interface AnomalySummary {
  available: boolean;
  status: string;
  flagged_minutes: string[];
  method: string;
  model_version?: string | null;
  severity?: 'Low' | 'Medium' | 'High' | 'Critical' | null;
  anomaly_count?: number;
  max_anomaly_score?: number | null;
  mean_anomaly_score?: number | null;
  patterns?: string[];
  explanation?: string | null;
  recommendations?: string[];
  severity_rules?: string | null;
  note: string;
}

export interface HistoricalComparison {
  available: boolean;
  sample_size: number;
  service: string;
  classification: string;
  avg_prior_failure_rate_pct: number | null;
  avg_prior_attempts: number | null;
  avg_prior_duration_ms: number | null;
  failure_rate_delta_pct: number | null;
  summary: string;
  similar_cases: {
    case_id: string;
    service: string;
    classification: string;
    failure_rate_pct: number;
    attempts: number;
    duration_ms: number | null;
    severity?: string | null;
    created_at?: string | null;
  }[];
}

export interface VerifiedReport {
  case_id: string;
  service: string;
  is_sample: boolean;
  sample_id: string | null;
  window_start: string;
  window_end: string;
  classification: string;
  classification_label: string;
  mode: 'rules_only' | 'assisted';
  requested_provider?: string;
  fallback_reason: string | null;
  attempts: number;
  failures: number;
  successes: number;
  failure_rate_pct: number;
  unit_label: string;
  first_affected_minute: string | null;
  finding: string;
  root_cause_explanation?: string | null;
  competing_signals: CompetingSignal[];
  missing_evidence_request: string | null;
  evidence: EvidenceItem[];
  timeline: MinuteBucket[];
  actions: RecommendedAction[];
  limitations: string[];
  input_quality: InputQuality;
  anomaly_summary: AnomalySummary;
  historical_comparison?: HistoricalComparison | null;
  ai_usage?: TokenUsage | null;
  ai_latency_ms?: number | null;
  ai_runs?: ProviderRunResult[];
  dual_router?: DualRouterResult | null;
  agent_trace?: AgentTraceStep[];
  rag_context?: RAGContextSummary | null;
  versions: {
    rules_version: string;
    prompt_version: string;
    index_version: string;
    runbook_version: string;
    ai_provider: string;
    ai_model: string | null;
    requested_provider?: string | null;
  };
  created_at: string;
}

export interface QuestionAnswerVariant {
  provider: string;
  model: string | null;
  mode: 'rules_only' | 'assisted';
  answer: string;
  cited_evidence_ids: string[];
  cited_guide_refs: string[];
  latency_ms: number | null;
  usage: TokenUsage | null;
  fallback_reason: string | null;
}

export interface QuestionResponse {
  case_id: string;
  answer: string;
  in_scope: boolean;
  scope_warning: string | null;
  cited_evidence_ids: string[];
  cited_guide_refs: string[];
  mode: 'rules_only' | 'assisted';
  provider: string;
  model: string | null;
  latency_ms: number | null;
  usage: TokenUsage | null;
  fallback_reason: string | null;
  rag_source: string | null;
  variants: QuestionAnswerVariant[];
}

export interface ApiError {
  error_code: string;
  message: string;
  request_id?: string;
  status: number;
}

export interface AnalyticsOverview {
  total_investigations: number;
  completed_investigations: number;
  total_anomalies_detected: number;
  cases_with_anomalies: number;
  total_attempts: number;
  total_failures: number;
  success_rate_pct: number;
  failure_rate_pct: number;
  avg_investigation_duration_ms: number;
  severity_distribution: { severity: string; count: number }[];
  root_cause_distribution: { classification: string; count: number }[];
  heatmap: {
    services: string[];
    classifications: string[];
    rows: { service: string; counts: Record<string, number> }[];
  };
  filters_available: {
    services: string[];
    classifications: string[];
    severities: string[];
  };
}

export interface AnalyticsTrendPoint {
  case_id: string;
  service: string;
  created_at: string;
  label: string;
  classification: string;
  attempts: number;
  failures: number;
  error_rate_pct: number;
  avg_latency_ms: number;
  p95_latency_ms: number;
  duration_ms: number;
  anomaly_count: number;
  severity: string;
}

export interface AnalyticsAnomalyItem {
  id: string;
  case_id: string;
  service: string;
  classification: string;
  model_version: string | null;
  available: boolean;
  status: string;
  severity: string | null;
  anomaly_count: number;
  max_anomaly_score: number | null;
  mean_anomaly_score: number | null;
  patterns: string[];
  flagged_minutes: string[];
  explanation: string | null;
  recommendations: string[];
  created_at: string | null;
}

export interface AnalyticsEvaluationResponse {
  classification: Record<string, any> | null;
  anomaly: Record<string, any> | null;
  source: string;
}

export interface AnalyticsProviderPerf {
  providers: {
    provider: string;
    model: string;
    calls: number;
    verified_calls: number;
    fallback_calls: number;
    fallback_rate_pct: number;
    avg_latency_ms: number | null;
    p95_latency_ms: number | null;
    total_tokens: number;
    prompt_tokens: number;
    completion_tokens: number;
  }[];
  total_calls: number;
}

export interface SystemHealthResponse {
  status: 'healthy' | 'degraded';
  uptime_seconds: number;
  app_env: string;
  upload_mode: string;
  api: { healthy: boolean; version: string };
  database: { healthy: boolean; dialect: string; latency_ms: number };
  worker: { source: string; healthy: boolean; heartbeat_age_s: number | null; running_jobs?: number };
  ai_providers: {
    ai_enabled: boolean;
    ollama_reachable: boolean;
    ollama_model: string | null;
    groq_enabled: boolean;
    groq_reachable: boolean;
    groq_model: string | null;
    total_calls: number;
    fallback_calls: number;
    fallback_rate_pct: number;
  };
  chromadb: {
    installed: boolean;
    ready: boolean;
    collection: string;
    chunk_count: number;
    embedding_backend: string;
    reason: string | null;
  };
  ml_model: {
    available: boolean;
    version: string | null;
    algorithm: string;
    decision_threshold: number | null;
  };
  queue: { queued: number; running: number; completed: number; failed: number };
  latency_ms: { sample_size: number; avg_ms: number | null; p50_ms: number | null; p95_ms: number | null };
  disk: { total_gb: number | null; used_gb: number | null; free_gb: number | null; used_pct: number | null; healthy: boolean; scope?: string; note?: string };
  recent_failures: { case_id: string; service: string; error_code: string; completed_at: string | null }[];
}
