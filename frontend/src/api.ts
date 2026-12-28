import type {
  AIMetricsResponse,
  AIProviderChoice,
  AIStatusResponse,
  AnalyticsAnomalyItem,
  AnalyticsEvaluationResponse,
  AnalyticsOverview,
  AnalyticsProviderPerf,
  AnalyticsTrendPoint,
  ApiError,
  CaseStatus,
  CaseSummary,
  EvidenceItem,
  HistoricalComparison,
  PersistedChatMessage,
  QuestionResponse,
  RAGSearchResponse,
  SampleItem,
  SessionInfo,
  SystemHealthResponse,
  VerifiedReport,
} from './types';

const API_BASE = (import.meta.env.VITE_API_BASE_URL as string | undefined) || '/api/v1';
const SESSION_KEY = 'tracepilot_session_v1';

export function getStoredSession(): SessionInfo | null {
  try {
    const raw = localStorage.getItem(SESSION_KEY);
    if (!raw) return null;
    return JSON.parse(raw) as SessionInfo;
  } catch {
    return null;
  }
}

export function storeSession(session: SessionInfo | null): void {
  if (!session) {
    localStorage.removeItem(SESSION_KEY);
  } else {
    localStorage.setItem(SESSION_KEY, JSON.stringify(session));
  }
}

async function parseError(resp: Response): Promise<ApiError> {
  try {
    const data = await resp.json();
    return {
      error_code: data.error_code || `HTTP_${resp.status}`,
      message: data.message || resp.statusText || 'Request failed',
      request_id: data.request_id,
      status: resp.status,
    };
  } catch {
    return {
      error_code: `HTTP_${resp.status}`,
      message: resp.statusText || 'Unexpected network error',
      status: resp.status,
    };
  }
}

async function authFetch(path: string, token: string | null, init: RequestInit = {}): Promise<Response> {
  const headers = new Headers(init.headers);
  if (token) {
    headers.set('Authorization', `Bearer ${token}`);
  }
  const resp = await fetch(`${API_BASE}${path}`, { ...init, headers });
  if (!resp.ok) {
    throw await parseError(resp);
  }
  return resp;
}

export async function createGuestSession(): Promise<SessionInfo> {
  const resp = await fetch(`${API_BASE}/sessions`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ mode: 'guest' }),
  });
  if (!resp.ok) throw await parseError(resp);
  const info = (await resp.json()) as SessionInfo;
  storeSession(info);
  return info;
}

export async function loginWithPassword(login: string, password: string): Promise<SessionInfo> {
  const resp = await fetch(`${API_BASE}/sessions`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ mode: 'login', login, password }),
  });
  if (!resp.ok) throw await parseError(resp);
  const info = (await resp.json()) as SessionInfo;
  storeSession(info);
  return info;
}

export async function registerUser(login: string, password: string): Promise<SessionInfo> {
  const resp = await fetch(`${API_BASE}/sessions/register`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ login, password }),
  });
  if (!resp.ok) throw await parseError(resp);
  const info = (await resp.json()) as SessionInfo;
  storeSession(info);
  return info;
}

export async function fetchAIMetrics(): Promise<AIMetricsResponse> {
  const resp = await fetch(`${API_BASE}/ai/metrics`);
  if (!resp.ok) throw await parseError(resp);
  return resp.json();
}

export async function searchRAG(query: string, failureClass = 'all', topK = 5): Promise<RAGSearchResponse> {
  const q = new URLSearchParams({ q: query, failure_class: failureClass, top_k: String(topK) });
  const resp = await fetch(`${API_BASE}/ai/rag/search?${q.toString()}`);
  if (!resp.ok) throw await parseError(resp);
  return resp.json();
}

export async function reindexRAG(): Promise<{ status: string; indexed: number; embedding_backend?: string; reason?: string }> {
  const resp = await fetch(`${API_BASE}/ai/rag/reindex`, { method: 'POST' });
  if (!resp.ok) throw await parseError(resp);
  return resp.json();
}

export async function fetchCaseMessages(
  token: string,
  caseId: string
): Promise<{ case_id: string; messages: PersistedChatMessage[] }> {
  const resp = await authFetch(`/cases/${encodeURIComponent(caseId)}/messages`, token);
  return resp.json();
}

export async function fetchSamples(): Promise<{ upload_mode: string; samples: SampleItem[] }> {
  const resp = await fetch(`${API_BASE}/samples`);
  if (!resp.ok) throw await parseError(resp);
  return resp.json();
}

export async function fetchAIStatus(): Promise<AIStatusResponse> {
  const resp = await fetch(`${API_BASE}/ai/status`);
  if (!resp.ok) throw await parseError(resp);
  return resp.json();
}

export async function createSampleCase(
  token: string,
  sampleId: string,
  includePcap = true,
  idempotencyKey?: string,
  aiProvider: AIProviderChoice = 'auto'
): Promise<{ id: string; state: string; status_url: string }> {
  const fd = new FormData();
  fd.append('sample_id', sampleId);
  fd.append('include_pcap', includePcap ? 'true' : 'false');
  fd.append('ai_provider', aiProvider);
  const headers: Record<string, string> = {};
  if (idempotencyKey) headers['Idempotency-Key'] = idempotencyKey;
  const resp = await authFetch('/cases', token, { method: 'POST', body: fd, headers });
  return resp.json();
}

export async function createUploadedCase(
  token: string,
  params: {
    service: string;
    startUtc: string;
    endUtc: string;
    logFile: File;
    pcapFile?: File | null;
    idempotencyKey?: string;
    aiProvider?: AIProviderChoice;
  }
): Promise<{ id: string; state: string; status_url: string }> {
  const fd = new FormData();
  fd.append('service', params.service);
  fd.append('start', params.startUtc);
  fd.append('end', params.endUtc);
  fd.append('log_file', params.logFile);
  if (params.pcapFile) {
    fd.append('pcap_file', params.pcapFile);
  }
  fd.append('ai_provider', params.aiProvider || 'ollama');
  const headers: Record<string, string> = {};
  if (params.idempotencyKey) headers['Idempotency-Key'] = params.idempotencyKey;
  const resp = await authFetch('/cases', token, { method: 'POST', body: fd, headers });
  return resp.json();
}

export async function listCases(
  token: string,
  opts: { limit?: number; cursor?: string | null; from?: string; to?: string } = {}
): Promise<{ items: CaseSummary[]; next_cursor: string | null }> {
  const q = new URLSearchParams();
  q.set('limit', String(opts.limit ?? 20));
  if (opts.cursor) q.set('cursor', opts.cursor);
  if (opts.from) q.set('from', opts.from);
  if (opts.to) q.set('to', opts.to);
  const resp = await authFetch(`/cases?${q.toString()}`, token);
  return resp.json();
}

export async function fetchCaseStatus(token: string, caseId: string): Promise<CaseStatus> {
  const resp = await authFetch(`/cases/${encodeURIComponent(caseId)}`, token);
  return resp.json();
}

export async function fetchCaseReport(token: string, caseId: string): Promise<VerifiedReport> {
  const resp = await authFetch(`/cases/${encodeURIComponent(caseId)}/report`, token, {
    headers: { Accept: 'application/json' },
  });
  return resp.json();
}

export async function reanalyzeCase(
  token: string,
  caseId: string,
  provider: AIProviderChoice
): Promise<VerifiedReport> {
  const resp = await authFetch(`/cases/${encodeURIComponent(caseId)}/analyze`, token, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ provider }),
  });
  return resp.json();
}

export async function downloadCasePdf(token: string, caseId: string): Promise<Blob> {
  const resp = await authFetch(`/cases/${encodeURIComponent(caseId)}/report`, token, {
    headers: { Accept: 'application/pdf' },
  });
  return resp.blob();
}

export async function fetchCaseEvidence(
  token: string,
  caseId: string,
  opts: { evidence_id?: string; kind?: string; from?: string; to?: string; limit?: number; cursor?: string | null } = {}
): Promise<{ case_id: string; items: EvidenceItem[]; next_cursor: string | null }> {
  const q = new URLSearchParams();
  q.set('limit', String(opts.limit ?? 100));
  if (opts.evidence_id) q.set('evidence_id', opts.evidence_id);
  if (opts.kind) q.set('kind', opts.kind);
  if (opts.from) q.set('from', opts.from);
  if (opts.to) q.set('to', opts.to);
  if (opts.cursor) q.set('cursor', opts.cursor);
  const resp = await authFetch(`/cases/${encodeURIComponent(caseId)}/evidence?${q.toString()}`, token);
  return resp.json();
}

export async function deleteCase(token: string, caseId: string): Promise<void> {
  await authFetch(`/cases/${encodeURIComponent(caseId)}`, token, { method: 'DELETE' });
}

export async function askCaseQuestion(
  token: string,
  caseId: string,
  question: string,
  provider?: AIProviderChoice,
  history?: { role: 'user' | 'assistant'; content: string }[]
): Promise<QuestionResponse> {
  const resp = await authFetch(`/cases/${encodeURIComponent(caseId)}/questions`, token, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ question, provider, history: history || [] }),
  });
  return resp.json();
}

export interface AnalyticsFilters {
  from?: string;
  to?: string;
  service?: string;
  severity?: string;
  classification?: string;
}

function buildAnalyticsQuery(filters: AnalyticsFilters): string {
  const q = new URLSearchParams();
  if (filters.from) q.set('from', filters.from);
  if (filters.to) q.set('to', filters.to);
  if (filters.service) q.set('service', filters.service);
  if (filters.severity) q.set('severity', filters.severity);
  if (filters.classification) q.set('classification', filters.classification);
  const s = q.toString();
  return s ? `?${s}` : '';
}

export async function fetchAnalyticsOverview(token: string, filters: AnalyticsFilters = {}): Promise<AnalyticsOverview> {
  const resp = await authFetch(`/analytics/overview${buildAnalyticsQuery(filters)}`, token);
  return resp.json();
}

export async function fetchAnalyticsTrends(token: string, filters: AnalyticsFilters = {}): Promise<{ points: AnalyticsTrendPoint[]; total: number }> {
  const resp = await authFetch(`/analytics/trends${buildAnalyticsQuery(filters)}`, token);
  return resp.json();
}

export async function fetchAnalyticsAnomalies(token: string, filters: AnalyticsFilters = {}, limit = 25): Promise<{ items: AnalyticsAnomalyItem[]; total: number }> {
  const qs = buildAnalyticsQuery(filters);
  const sep = qs ? '&' : '?';
  const resp = await authFetch(`/analytics/anomalies${qs}${sep}limit=${limit}`, token);
  return resp.json();
}

export async function fetchAnalyticsEvaluation(): Promise<AnalyticsEvaluationResponse> {
  const resp = await fetch(`${API_BASE}/analytics/evaluation`);
  return resp.json();
}

export async function fetchAnalyticsProviderPerf(token: string, scope: 'all' | 'mine' = 'all'): Promise<AnalyticsProviderPerf> {
  const resp = await authFetch(`/analytics/provider-performance?scope=${scope}`, token);
  return resp.json();
}

export async function fetchHistoricalComparison(token: string, caseId: string): Promise<HistoricalComparison> {
  const resp = await authFetch(`/analytics/historical-comparison/${encodeURIComponent(caseId)}`, token);
  return resp.json();
}

export async function fetchSystemHealth(token: string): Promise<SystemHealthResponse> {
  const resp = await authFetch('/monitoring/health', token);
  return resp.json();
}
