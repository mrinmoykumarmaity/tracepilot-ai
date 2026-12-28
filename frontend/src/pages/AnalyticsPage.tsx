import React, { useCallback, useEffect, useState } from 'react';
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Legend,
  Line,
  LineChart,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import {
  Activity,
  AlertTriangle,
  BarChart3,
  Clock,
  Cpu,
  Filter,
  RefreshCw,
  ShieldAlert,
} from 'lucide-react';
import {
  fetchAnalyticsAnomalies,
  fetchAnalyticsEvaluation,
  fetchAnalyticsOverview,
  fetchAnalyticsProviderPerf,
  fetchAnalyticsTrends,
  type AnalyticsFilters,
} from '../api';
import type {
  AnalyticsAnomalyItem,
  AnalyticsEvaluationResponse,
  AnalyticsOverview,
  AnalyticsProviderPerf,
  AnalyticsTrendPoint,
  SessionInfo,
} from '../types';

interface AnalyticsPageProps {
  session: SessionInfo | null;
  onOpenCase: (caseId: string) => void;
  onGoLogin: () => void;
}

const SEVERITY_COLORS: Record<string, string> = {
  Critical: '#dc2626',
  High: '#ea580c',
  Medium: '#d97706',
  Low: '#2563eb',
  Normal: '#94a3b8',
};

const SEV_BADGE_CLS: Record<string, string> = {
  Critical: 'bg-red-50 text-red-700 border-red-200',
  High: 'bg-orange-50 text-orange-700 border-orange-200',
  Medium: 'bg-amber-50 text-amber-700 border-amber-200',
  Low: 'bg-blue-50 text-blue-700 border-blue-200',
  Normal: 'bg-slate-50 text-slate-600 border-slate-200',
};

function shortLabel(cls: string): string {
  return cls.replace(/_/g, ' ');
}

export const AnalyticsPage: React.FC<AnalyticsPageProps> = ({
  session,
  onOpenCase,
  onGoLogin,
}) => {
  const [filters, setFilters] = useState<AnalyticsFilters>({});
  const [overview, setOverview] = useState<AnalyticsOverview | null>(null);
  const [trends, setTrends] = useState<AnalyticsTrendPoint[]>([]);
  const [anomalies, setAnomalies] = useState<AnalyticsAnomalyItem[]>([]);
  const [evaluation, setEvaluation] = useState<AnalyticsEvaluationResponse | null>(null);
  const [providerPerf, setProviderPerf] = useState<AnalyticsProviderPerf | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadData = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const evalPromise = fetchAnalyticsEvaluation();
      if (session?.access_token) {
        const [ov, tr, an, pp, ev] = await Promise.all([
          fetchAnalyticsOverview(session.access_token, filters),
          fetchAnalyticsTrends(session.access_token, filters),
          fetchAnalyticsAnomalies(session.access_token, filters, 20),
          fetchAnalyticsProviderPerf(session.access_token, 'all'),
          evalPromise,
        ]);
        setOverview(ov);
        setTrends(tr.points);
        setAnomalies(an.items);
        setProviderPerf(pp);
        setEvaluation(ev);
      } else {
        const ev = await evalPromise;
        setEvaluation(ev);
      }
    } catch (err) {
      setError((err as { message?: string }).message || 'Unable to load analytics data.');
    } finally {
      setLoading(false);
    }
  }, [session, filters]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  const clsEval = evaluation?.classification;
  const anomEval = evaluation?.anomaly;
  const cmLabels: string[] = clsEval?.confusion_matrix?.labels || [];
  const cmMatrix: number[][] = clsEval?.confusion_matrix?.matrix || [];
  const sevData = (overview?.severity_distribution || []).filter((d) => d.count > 0);
  const maxHeatVal = Math.max(
    1,
    ...(overview?.heatmap?.rows || []).flatMap((r) => Object.values(r.counts || {}))
  );

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-navy flex items-center gap-2.5">
            <BarChart3 className="h-6 w-6 text-cobalt" />
            Analytics &amp; ML Evaluation
          </h1>
          <p className="mt-1 text-sm text-slate-600">
            Live database metrics, Isolation Forest anomaly telemetry, provider comparisons, and held-out benchmark evaluation.
          </p>
        </div>
        <button
          type="button"
          onClick={loadData}
          disabled={loading}
          className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs font-semibold text-navy hover:bg-slate-50 disabled:opacity-60"
        >
          <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} />
          Refresh
        </button>
      </div>

      {/* Filters (when signed in) */}
      {session ? (
        <section
          aria-label="Analytics filters"
          className="flex flex-wrap items-end gap-3 rounded-xl border border-slate-200 bg-white p-4 shadow-sm"
        >
          <div className="flex items-center gap-1.5 text-xs font-semibold text-slate-500 mr-1 pb-2">
            <Filter className="h-3.5 w-3.5" />
            Filters
          </div>
          <label className="flex flex-col gap-1 text-xs font-medium text-slate-600">
            From (UTC)
            <input
              type="date"
              value={filters.from ? filters.from.slice(0, 10) : ''}
              onChange={(e) =>
                setFilters((f) => ({
                  ...f,
                  from: e.target.value ? `${e.target.value}T00:00:00Z` : undefined,
                }))
              }
              className="rounded-lg border border-slate-200 px-2.5 py-1.5 text-xs text-navy"
            />
          </label>
          <label className="flex flex-col gap-1 text-xs font-medium text-slate-600">
            To (UTC)
            <input
              type="date"
              value={filters.to ? filters.to.slice(0, 10) : ''}
              onChange={(e) =>
                setFilters((f) => ({
                  ...f,
                  to: e.target.value ? `${e.target.value}T23:59:59Z` : undefined,
                }))
              }
              className="rounded-lg border border-slate-200 px-2.5 py-1.5 text-xs text-navy"
            />
          </label>
          <label className="flex flex-col gap-1 text-xs font-medium text-slate-600">
            Service
            <select
              value={filters.service || ''}
              onChange={(e) =>
                setFilters((f) => ({ ...f, service: e.target.value || undefined }))
              }
              className="rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs text-navy"
            >
              <option value="">All services</option>
              {(overview?.filters_available.services || []).map((svc) => (
                <option key={svc} value={svc}>
                  {svc}
                </option>
              ))}
            </select>
          </label>
          <label className="flex flex-col gap-1 text-xs font-medium text-slate-600">
            Severity
            <select
              value={filters.severity || ''}
              onChange={(e) =>
                setFilters((f) => ({ ...f, severity: e.target.value || undefined }))
              }
              className="rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs text-navy"
            >
              <option value="">All severities</option>
              {['Critical', 'High', 'Medium', 'Low', 'Normal'].map((s) => (
                <option key={s} value={s}>
                  {s}
                </option>
              ))}
            </select>
          </label>
          <label className="flex flex-col gap-1 text-xs font-medium text-slate-600">
            Incident Type
            <select
              value={filters.classification || ''}
              onChange={(e) =>
                setFilters((f) => ({ ...f, classification: e.target.value || undefined }))
              }
              className="rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs text-navy"
            >
              <option value="">All classifications</option>
              {(overview?.filters_available.classifications || []).map((c) => (
                <option key={c} value={c}>
                  {shortLabel(c)}
                </option>
              ))}
            </select>
          </label>
          <button
            type="button"
            onClick={() => setFilters({})}
            className="rounded-lg px-2.5 py-1.5 text-xs font-semibold text-cobalt hover:bg-cobalt-soft"
          >
            Reset
          </button>
        </section>
      ) : (
        <div className="rounded-xl border border-amber-200 bg-amber-50 p-4 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
          <div className="text-sm text-amber-900">
            Sign in to view your private investigation trends, anomaly history, and provider telemetry. Held-out model evaluation benchmarks are shown below.
          </div>
          <button
            type="button"
            onClick={onGoLogin}
            className="rounded-lg bg-cobalt px-3.5 py-2 text-xs font-semibold text-white hover:opacity-95 shrink-0"
          >
            Sign In
          </button>
        </div>
      )}

      {error && (
        <div className="rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">
          {error}
        </div>
      )}

      {/* KPI Strip */}
      {session && overview && (
        <section className="grid grid-cols-2 gap-3 lg:grid-cols-5">
          <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
            <div className="flex items-center gap-1.5 text-xs font-medium text-slate-500">
              <Activity className="h-3.5 w-3.5 text-cobalt" />
              Investigations
            </div>
            <div className="mt-1.5 text-2xl font-bold text-navy tabular-nums">
              {overview.total_investigations}
            </div>
            <div className="text-[11px] text-slate-500">{overview.completed_investigations} completed</div>
          </div>

          <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
            <div className="flex items-center gap-1.5 text-xs font-medium text-slate-500">
              <ShieldAlert className="h-3.5 w-3.5 text-red-600" />
              Anomalies Detected
            </div>
            <div className="mt-1.5 text-2xl font-bold text-navy tabular-nums">
              {overview.total_anomalies_detected}
            </div>
            <div className="text-[11px] text-slate-500">across {overview.cases_with_anomalies} case(s)</div>
          </div>

          <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
            <div className="text-xs font-medium text-slate-500">Success Rate</div>
            <div className="mt-1.5 text-2xl font-bold text-emerald-700 tabular-nums">
              {overview.success_rate_pct.toFixed(1)}%
            </div>
            <div className="text-[11px] text-slate-500">{overview.total_attempts.toLocaleString()} total attempts</div>
          </div>

          <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
            <div className="text-xs font-medium text-slate-500">Failure Rate</div>
            <div className="mt-1.5 text-2xl font-bold text-red-700 tabular-nums">
              {overview.failure_rate_pct.toFixed(1)}%
            </div>
            <div className="text-[11px] text-slate-500">{overview.total_failures.toLocaleString()} failures</div>
          </div>

          <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm col-span-2 lg:col-span-1">
            <div className="flex items-center gap-1.5 text-xs font-medium text-slate-500">
              <Clock className="h-3.5 w-3.5 text-slate-500" />
              Avg Duration
            </div>
            <div className="mt-1.5 text-2xl font-bold text-navy tabular-nums">
              {(overview.avg_investigation_duration_ms / 1000).toFixed(2)}s
            </div>
            <div className="text-[11px] text-slate-500">{overview.avg_investigation_duration_ms.toFixed(0)} ms pipeline</div>
          </div>
        </section>
      )}

      {/* Charts Row 1: Volume AreaChart + Severity Donut */}
      {session && overview && (
        <div className="grid grid-cols-1 gap-5 lg:grid-cols-3">
          <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm lg:col-span-2">
            <h2 className="text-sm font-semibold text-navy">Request Volume &amp; Failures Trend</h2>
            <p className="text-xs text-slate-500 mb-4">Chronological attempts vs failures across investigations</p>
            {trends.length === 0 ? (
              <div className="flex h-56 items-center justify-center text-xs text-slate-500">
                No completed investigations match the current filters.
              </div>
            ) : (
              <div className="h-60 w-full">
                <ResponsiveContainer width="100%" height="100%">
                  <AreaChart data={trends}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                    <XAxis dataKey="label" tick={{ fontSize: 11, fill: '#64748b' }} />
                    <YAxis tick={{ fontSize: 11, fill: '#64748b' }} />
                    <Tooltip />
                    <Legend wrapperStyle={{ fontSize: 11 }} />
                    <Area type="monotone" dataKey="attempts" name="Attempts" stroke="#2563eb" fill="#dbeafe" strokeWidth={2} />
                    <Area type="monotone" dataKey="failures" name="Failures" stroke="#dc2626" fill="#fee2e2" strokeWidth={2} />
                  </AreaChart>
                </ResponsiveContainer>
              </div>
            )}
          </div>

          <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
            <h2 className="text-sm font-semibold text-navy">Incident Severity Distribution</h2>
            <p className="text-xs text-slate-500 mb-4">Isolation Forest severity rules (not probabilities)</p>
            {sevData.length === 0 ? (
              <div className="flex h-56 items-center justify-center text-xs text-slate-500">
                No anomaly severity records yet.
              </div>
            ) : (
              <div className="h-60 w-full">
                <ResponsiveContainer width="100%" height="100%">
                  <PieChart>
                    <Pie
                      data={sevData}
                      dataKey="count"
                      nameKey="severity"
                      cx="50%"
                      cy="50%"
                      innerRadius={52}
                      outerRadius={82}
                      paddingAngle={2}
                    >
                      {sevData.map((entry) => (
                        <Cell key={entry.severity} fill={SEVERITY_COLORS[entry.severity] || '#64748b'} />
                      ))}
                    </Pie>
                    <Tooltip />
                    <Legend wrapperStyle={{ fontSize: 11 }} />
                  </PieChart>
                </ResponsiveContainer>
              </div>
            )}
          </div>
        </div>
      )}

      {/* Charts Row 2: Latency + Error Rate LineChart & Root Cause BarChart */}
      {session && overview && (
        <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
          <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
            <h2 className="text-sm font-semibold text-navy">Error Rate &amp; Anomaly Timeline</h2>
            <p className="text-xs text-slate-500 mb-4">Error rate (%) and flagged anomalous windows per investigation</p>
            {trends.length === 0 ? (
              <div className="flex h-56 items-center justify-center text-xs text-slate-500">No trend data available.</div>
            ) : (
              <div className="h-60 w-full">
                <ResponsiveContainer width="100%" height="100%">
                  <LineChart data={trends}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                    <XAxis dataKey="label" tick={{ fontSize: 11, fill: '#64748b' }} />
                    <YAxis yAxisId="left" tick={{ fontSize: 11, fill: '#64748b' }} />
                    <YAxis yAxisId="right" orientation="right" tick={{ fontSize: 11, fill: '#64748b' }} />
                    <Tooltip />
                    <Legend wrapperStyle={{ fontSize: 11 }} />
                    <Line yAxisId="left" type="monotone" dataKey="error_rate_pct" name="Error Rate %" stroke="#dc2626" strokeWidth={2} dot={{ r: 3 }} />
                    <Line yAxisId="right" type="monotone" dataKey="anomaly_count" name="Flagged Windows" stroke="#d97706" strokeWidth={2} dot={{ r: 3 }} />
                  </LineChart>
                </ResponsiveContainer>
              </div>
            )}
          </div>

          <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
            <h2 className="text-sm font-semibold text-navy">Root Cause Distribution</h2>
            <p className="text-xs text-slate-500 mb-4">Deterministic classifier output counts</p>
            {overview.root_cause_distribution.length === 0 ? (
              <div className="flex h-56 items-center justify-center text-xs text-slate-500">No investigations yet.</div>
            ) : (
              <div className="h-60 w-full">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={overview.root_cause_distribution}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                    <XAxis dataKey="classification" tickFormatter={shortLabel} tick={{ fontSize: 10, fill: '#64748b' }} />
                    <YAxis allowDecimals={false} tick={{ fontSize: 11, fill: '#64748b' }} />
                    <Tooltip />
                    <Bar dataKey="count" name="Cases" fill="#2563eb" radius={[4, 4, 0, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            )}
          </div>
        </div>
      )}

      {/* Row 3: Response Time Trend + AI Provider Performance */}
      {session && (
        <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
          <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
            <h2 className="text-sm font-semibold text-navy">Response Time Trends (ms)</h2>
            <p className="text-xs text-slate-500 mb-4">Average and p95 latency engineered from incident logs</p>
            {trends.length === 0 ? (
              <div className="flex h-52 items-center justify-center text-xs text-slate-500">No latency data yet.</div>
            ) : (
              <div className="h-56 w-full">
                <ResponsiveContainer width="100%" height="100%">
                  <LineChart data={trends}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                    <XAxis dataKey="label" tick={{ fontSize: 11, fill: '#64748b' }} />
                    <YAxis tick={{ fontSize: 11, fill: '#64748b' }} />
                    <Tooltip />
                    <Legend wrapperStyle={{ fontSize: 11 }} />
                    <Line type="monotone" dataKey="avg_latency_ms" name="Avg ms" stroke="#2563eb" strokeWidth={2} />
                    <Line type="monotone" dataKey="p95_latency_ms" name="P95 ms" stroke="#7c3aed" strokeWidth={2} />
                  </LineChart>
                </ResponsiveContainer>
              </div>
            )}
          </div>

          <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
            <div className="flex items-center gap-1.5">
              <Cpu className="h-4 w-4 text-cobalt" />
              <h2 className="text-sm font-semibold text-navy">AI Provider Performance Comparison</h2>
            </div>
            <p className="text-xs text-slate-500 mb-4">
              Measured latency &amp; tokens from SQL telemetry ({providerPerf?.total_calls ?? 0} calls)
            </p>
            {!providerPerf || providerPerf.providers.length === 0 ? (
              <div className="flex h-52 items-center justify-center text-xs text-slate-500">No AI provider calls recorded yet.</div>
            ) : (
              <div className="h-56 w-full">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={providerPerf.providers}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                    <XAxis dataKey="provider" tick={{ fontSize: 11, fill: '#64748b' }} />
                    <YAxis tick={{ fontSize: 11, fill: '#64748b' }} />
                    <Tooltip />
                    <Legend wrapperStyle={{ fontSize: 11 }} />
                    <Bar dataKey="avg_latency_ms" name="Avg Latency (ms)" fill="#0284c7" radius={[4, 4, 0, 0]} />
                    <Bar dataKey="total_tokens" name="Total Tokens" fill="#4f46e5" radius={[4, 4, 0, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            )}
          </div>
        </div>
      )}

      {/* Service × Classification Heatmap */}
      {session && overview && overview.heatmap.rows.length > 0 && (
        <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm overflow-x-auto">
          <h2 className="text-sm font-semibold text-navy">Service × Root Cause Heatmap</h2>
          <p className="text-xs text-slate-500 mb-3">Concentration of incident classifications by service</p>
          <table className="min-w-full text-xs border-collapse">
            <thead>
              <tr>
                <th className="px-3 py-2 text-left font-semibold text-slate-600 border-b border-slate-200">Service</th>
                {overview.heatmap.classifications.map((cls) => (
                  <th key={cls} className="px-2.5 py-2 text-center font-semibold text-slate-600 border-b border-slate-200 whitespace-nowrap">
                    {shortLabel(cls)}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {overview.heatmap.rows.map((row) => (
                <tr key={row.service}>
                  <td className="px-3 py-2 font-medium text-navy border-b border-slate-100 whitespace-nowrap">{row.service}</td>
                  {overview.heatmap.classifications.map((cls) => {
                    const val = row.counts[cls] || 0;
                    const alpha = val === 0 ? 0 : Math.min(0.85, 0.18 + (val / maxHeatVal) * 0.67);
                    return (
                      <td
                        key={cls}
                        className="px-2.5 py-2 text-center tabular-nums border-b border-slate-100"
                        style={
                          val > 0
                            ? { backgroundColor: `rgba(37, 99, 235, ${alpha.toFixed(2)})`, color: alpha > 0.5 ? '#ffffff' : '#1e3a8a', fontWeight: 600 }
                            : { color: '#94a3b8' }
                        }
                      >
                        {val}
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      )}

      {/* Recent Anomaly Detections & Historical Comparison */}
      {session && anomalies.length > 0 && (
        <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm overflow-x-auto">
          <div className="flex items-center gap-1.5 mb-1">
            <AlertTriangle className="h-4 w-4 text-amber-600" />
            <h2 className="text-sm font-semibold text-navy">Anomaly Detection Log</h2>
          </div>
          <p className="text-xs text-slate-500 mb-3">
            Isolation Forest findings (signed boundary distance — lower means more anomalous, never a probability)
          </p>
          <table className="min-w-full text-xs">
            <thead>
              <tr className="border-b border-slate-200 text-left text-slate-500">
                <th className="py-2 pr-3 font-semibold">Case</th>
                <th className="py-2 pr-3 font-semibold">Service</th>
                <th className="py-2 pr-3 font-semibold">Severity</th>
                <th className="py-2 pr-3 font-semibold">Flagged</th>
                <th className="py-2 pr-3 font-semibold">Min Score</th>
                <th className="py-2 pr-3 font-semibold">Patterns</th>
                <th className="py-2 font-semibold">Model</th>
              </tr>
            </thead>
            <tbody>
              {anomalies.map((item) => {
                const sev = item.severity || (item.available ? 'Normal' : 'N/A');
                return (
                  <tr key={item.id} className="border-b border-slate-100 hover:bg-slate-50">
                    <td className="py-2 pr-3">
                      <button
                        type="button"
                        onClick={() => onOpenCase(item.case_id)}
                        className="font-mono font-semibold text-cobalt hover:underline"
                      >
                        {item.case_id}
                      </button>
                    </td>
                    <td className="py-2 pr-3 text-slate-700">{item.service}</td>
                    <td className="py-2 pr-3">
                      <span className={`inline-flex rounded-full border px-2 py-0.5 text-[11px] font-semibold ${SEV_BADGE_CLS[sev] || SEV_BADGE_CLS.Normal}`}>
                        {sev}
                      </span>
                    </td>
                    <td className="py-2 pr-3 tabular-nums text-navy">{item.anomaly_count}</td>
                    <td className="py-2 pr-3 font-mono text-slate-600">
                      {item.max_anomaly_score !== null ? item.max_anomaly_score.toFixed(4) : '—'}
                    </td>
                    <td className="py-2 pr-3 text-slate-600">
                      {item.patterns.length ? item.patterns.map(shortLabel).join(', ') : '—'}
                    </td>
                    <td className="py-2 font-mono text-slate-500">{item.model_version || 'none'}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </section>
      )}

      {/* Held-Out Model Evaluation & Confusion Matrix */}
      <section className="grid grid-cols-1 gap-5 lg:grid-cols-2">
        <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
          <h2 className="text-sm font-semibold text-navy">Root Cause Classifier Evaluation (100 Cases)</h2>
          <p className="text-xs text-slate-500 mb-3">
            Source: {evaluation?.source || 'evaluation files'} · Zero paid API calls
          </p>
          {!clsEval ? (
            <div className="text-xs text-slate-500">Evaluation results unavailable.</div>
          ) : (
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-4 text-xs">
              <div className="rounded-lg bg-slate-50 p-3 border border-slate-200">
                <div className="text-slate-500">Accuracy</div>
                <div className="mt-1 text-lg font-bold text-navy tabular-nums">
                  {(clsEval.overall_accuracy_pct ?? clsEval.failure_classification?.accuracy_pct ?? 0).toFixed(1)}%
                </div>
              </div>
              <div className="rounded-lg bg-slate-50 p-3 border border-slate-200">
                <div className="text-slate-500">Macro F1</div>
                <div className="mt-1 text-lg font-bold text-navy tabular-nums">
                  {clsEval.f1_macro !== undefined ? clsEval.f1_macro.toFixed(3) : '—'}
                </div>
              </div>
              <div className="rounded-lg bg-slate-50 p-3 border border-slate-200">
                <div className="text-slate-500">Citations</div>
                <div className="mt-1 text-lg font-bold text-emerald-700 tabular-nums">
                  {(clsEval.citation_validity?.pct ?? 0).toFixed(1)}%
                </div>
              </div>
              <div className="rounded-lg bg-slate-50 p-3 border border-slate-200">
                <div className="text-slate-500">P95 Latency</div>
                <div className="mt-1 text-lg font-bold text-navy tabular-nums">
                  {(clsEval.latency_ms?.p95 ?? 0).toFixed(2)} ms
                </div>
              </div>
            </div>
          )}
        </div>

        <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
          <h2 className="text-sm font-semibold text-navy">Anomaly Detection Evaluation (Held-Out 200 Windows)</h2>
          <p className="text-xs text-slate-500 mb-3">
            Independent Isolation Forest benchmark · Model: {anomEval?.model_version || 'n/a'}
          </p>
          {!anomEval ? (
            <div className="text-xs text-slate-500">Anomaly evaluation results unavailable.</div>
          ) : (
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-4 text-xs">
              <div className="rounded-lg bg-slate-50 p-3 border border-slate-200">
                <div className="text-slate-500">Accuracy</div>
                <div className="mt-1 text-lg font-bold text-navy tabular-nums">{anomEval.accuracy_pct.toFixed(1)}%</div>
              </div>
              <div className="rounded-lg bg-slate-50 p-3 border border-slate-200">
                <div className="text-slate-500">F1 Score</div>
                <div className="mt-1 text-lg font-bold text-navy tabular-nums">{anomEval.f1.toFixed(3)}</div>
              </div>
              <div className="rounded-lg bg-slate-50 p-3 border border-slate-200">
                <div className="text-slate-500">FPR</div>
                <div className="mt-1 text-lg font-bold text-amber-700 tabular-nums">{(anomEval.fpr * 100).toFixed(1)}%</div>
              </div>
              <div className="rounded-lg bg-slate-50 p-3 border border-slate-200">
                <div className="text-slate-500">Recall</div>
                <div className="mt-1 text-lg font-bold text-emerald-700 tabular-nums">{(anomEval.recall * 100).toFixed(1)}%</div>
              </div>
            </div>
          )}
        </div>
      </section>

      {/* Confusion Matrix (10×10) */}
      {cmLabels.length > 0 && cmMatrix.length > 0 && (
        <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm overflow-x-auto">
          <h2 className="text-sm font-semibold text-navy">Classification Confusion Matrix (Actual × Predicted)</h2>
          <p className="text-xs text-slate-500 mb-3">Held-out 100-case deterministic benchmark</p>
          <table className="min-w-full text-[11px] border-collapse">
            <thead>
              <tr>
                <th className="px-2 py-1.5 text-left font-semibold text-slate-600 border-b border-slate-200">Actual \ Pred</th>
                {cmLabels.map((l) => (
                  <th key={l} className="px-1.5 py-1.5 text-center font-semibold text-slate-600 border-b border-slate-200 whitespace-nowrap">
                    {l.slice(0, 6)}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {cmLabels.map((rowLbl, rIdx) => (
                <tr key={rowLbl}>
                  <td className="px-2 py-1.5 font-medium text-navy border-b border-slate-100 whitespace-nowrap">{shortLabel(rowLbl)}</td>
                  {(cmMatrix[rIdx] || []).map((val, cIdx) => {
                    const isDiag = rIdx === cIdx;
                    return (
                      <td
                        key={`${rowLbl}-${cIdx}`}
                        className="px-1.5 py-1.5 text-center tabular-nums border-b border-slate-100"
                        style={
                          val > 0
                            ? {
                                backgroundColor: isDiag ? '#dbeafe' : '#fee2e2',
                                color: isDiag ? '#1e3a8a' : '#991b1b',
                                fontWeight: 700,
                              }
                            : { color: '#cbd5e1' }
                        }
                      >
                        {val}
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      )}
    </div>
  );
};
