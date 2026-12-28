import React, { useCallback, useEffect, useState } from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  Cpu,
  Database,
  HardDrive,
  HeartPulse,
  Layers,
  RefreshCw,
  Server,
  ShieldAlert,
  Sparkles,
  XCircle,
} from 'lucide-react';
import { fetchSystemHealth } from '../api';
import type { SessionInfo, SystemHealthResponse } from '../types';

interface SystemHealthPageProps {
  session: SessionInfo | null;
  onGoLogin: () => void;
  onOpenCase: (caseId: string) => void;
}

const StatusPill: React.FC<{ ok: boolean; label: string }> = ({ ok, label }) => (
  <span
    className={`inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[11px] font-semibold ${
      ok
        ? 'border-emerald-200 bg-emerald-50 text-emerald-700'
        : 'border-red-200 bg-red-50 text-red-700'
    }`}
  >
    {ok ? <CheckCircle2 className="h-3 w-3" /> : <XCircle className="h-3 w-3" />}
    {label}
  </span>
);

export const SystemHealthPage: React.FC<SystemHealthPageProps> = ({
  session,
  onGoLogin,
  onOpenCase,
}) => {
  const [data, setData] = useState<SystemHealthResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadHealth = useCallback(async () => {
    if (!session?.access_token) return;
    setLoading(true);
    setError(null);
    try {
      const res = await fetchSystemHealth(session.access_token);
      setData(res);
    } catch (err) {
      setError((err as { message?: string }).message || 'Unable to load system health metrics.');
    } finally {
      setLoading(false);
    }
  }, [session]);

  useEffect(() => {
    loadHealth();
  }, [loadHealth]);

  if (!session) {
    return (
      <div className="space-y-4">
        <h1 className="text-2xl font-bold tracking-tight text-navy flex items-center gap-2.5">
          <HeartPulse className="h-6 w-6 text-cobalt" />
          System Health
        </h1>
        <div className="rounded-xl border border-amber-200 bg-amber-50 p-5 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
          <p className="text-sm text-amber-900">
            Operational health metrics (queue depth, disk availability, database latency, and recent failure codes) require authentication.
          </p>
          <button
            type="button"
            onClick={onGoLogin}
            className="rounded-lg bg-cobalt px-4 py-2 text-xs font-semibold text-white hover:opacity-95 shrink-0"
          >
            Sign In
          </button>
        </div>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-navy flex items-center gap-2.5">
            <HeartPulse className="h-6 w-6 text-cobalt" />
            System Health &amp; Reliability
          </h1>
          <p className="mt-1 text-sm text-slate-600">
            Live infrastructure status, queue telemetry, ML model readiness, AI fallback rates, and disk capacity.
          </p>
        </div>
        <div className="flex items-center gap-2">
          {data && (
            <StatusPill
              ok={data.status === 'healthy'}
              label={data.status === 'healthy' ? 'All Systems Healthy' : 'Degraded'}
            />
          )}
          <button
            type="button"
            onClick={loadHealth}
            disabled={loading}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs font-semibold text-navy hover:bg-slate-50 disabled:opacity-60"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} />
            Refresh
          </button>
        </div>
      </div>

      {error && (
        <div className="rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700" role="alert">
          {error}
        </div>
      )}

      {loading && !data && (
        <div className="rounded-xl border border-slate-200 bg-white p-8 text-center text-sm text-slate-500">
          Loading live health metrics...
        </div>
      )}

      {data && (
        <>
          {/* Core Component Cards */}
          <section className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm space-y-2">
              <div className="flex items-center justify-between">
                <span className="flex items-center gap-1.5 text-xs font-semibold text-slate-600">
                  <Server className="h-4 w-4 text-cobalt" /> API Service
                </span>
                <StatusPill ok={data.api.healthy} label={data.api.healthy ? 'Healthy' : 'Down'} />
              </div>
              <div className="text-lg font-bold text-navy tabular-nums">
                {Math.round(data.uptime_seconds)}s uptime
              </div>
              <div className="text-[11px] text-slate-500">
                env: {data.app_env} · mode: {data.upload_mode}
              </div>
            </div>

            <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm space-y-2">
              <div className="flex items-center justify-between">
                <span className="flex items-center gap-1.5 text-xs font-semibold text-slate-600">
                  <Database className="h-4 w-4 text-cobalt" /> Database
                </span>
                <StatusPill ok={data.database.healthy} label={data.database.healthy ? 'Connected' : 'Error'} />
              </div>
              <div className="text-lg font-bold text-navy tabular-nums">
                {data.database.latency_ms.toFixed(2)} ms
              </div>
              <div className="text-[11px] text-slate-500 uppercase">{data.database.dialect}</div>
            </div>

            <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm space-y-2">
              <div className="flex items-center justify-between">
                <span className="flex items-center gap-1.5 text-xs font-semibold text-slate-600">
                  <Cpu className="h-4 w-4 text-cobalt" /> Worker Daemon
                </span>
                <StatusPill ok={data.worker.healthy} label={data.worker.healthy ? 'Active' : 'Stale'} />
              </div>
              <div className="text-lg font-bold text-navy tabular-nums">
                {data.worker.heartbeat_age_s !== null ? `${data.worker.heartbeat_age_s.toFixed(1)}s ago` : `${data.worker.running_jobs ?? 0} running`}
              </div>
              <div className="text-[11px] text-slate-500">source: {data.worker.source}</div>
            </div>

            <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm space-y-2">
              <div className="flex items-center justify-between">
                <span className="flex items-center gap-1.5 text-xs font-semibold text-slate-600">
                  <Sparkles className="h-4 w-4 text-cobalt" /> ML Model
                </span>
                <StatusPill ok={data.ml_model.available} label={data.ml_model.available ? 'Loaded' : 'Unavailable'} />
              </div>
              <div className="text-lg font-bold text-navy font-mono">
                {data.ml_model.version || 'none'}
              </div>
              <div className="text-[11px] text-slate-500">
                {data.ml_model.algorithm}
                {data.ml_model.decision_threshold !== null ? ` · thr ${data.ml_model.decision_threshold}` : ''}
              </div>
            </div>
          </section>

          {/* Queue, Latency & Disk Row */}
          <section className="grid grid-cols-1 gap-5 lg:grid-cols-3">
            <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm space-y-3">
              <h2 className="text-sm font-semibold text-navy flex items-center gap-1.5">
                <Layers className="h-4 w-4 text-cobalt" /> Queue Depth
              </h2>
              <div className="grid grid-cols-2 gap-3 text-xs">
                <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
                  <div className="text-slate-500">Queued</div>
                  <div className="mt-1 text-xl font-bold text-navy tabular-nums">{data.queue.queued}</div>
                </div>
                <div className="rounded-lg border border-blue-200 bg-blue-50 p-3">
                  <div className="text-blue-700">Running</div>
                  <div className="mt-1 text-xl font-bold text-blue-900 tabular-nums">{data.queue.running}</div>
                </div>
                <div className="rounded-lg border border-emerald-200 bg-emerald-50 p-3">
                  <div className="text-emerald-700">Completed</div>
                  <div className="mt-1 text-xl font-bold text-emerald-900 tabular-nums">{data.queue.completed}</div>
                </div>
                <div className="rounded-lg border border-red-200 bg-red-50 p-3">
                  <div className="text-red-700">Failed</div>
                  <div className="mt-1 text-xl font-bold text-red-900 tabular-nums">{data.queue.failed}</div>
                </div>
              </div>
            </div>

            <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm space-y-3">
              <h2 className="text-sm font-semibold text-navy">Investigation Latency &amp; AI Providers</h2>
              <div className="grid grid-cols-3 gap-2 text-xs">
                <div className="rounded-lg bg-slate-50 border border-slate-200 p-2.5">
                  <div className="text-slate-500">Avg</div>
                  <div className="mt-0.5 font-bold text-navy tabular-nums">
                    {data.latency_ms.avg_ms !== null ? `${data.latency_ms.avg_ms.toFixed(0)} ms` : '—'}
                  </div>
                </div>
                <div className="rounded-lg bg-slate-50 border border-slate-200 p-2.5">
                  <div className="text-slate-500">P50</div>
                  <div className="mt-0.5 font-bold text-navy tabular-nums">
                    {data.latency_ms.p50_ms !== null ? `${data.latency_ms.p50_ms.toFixed(0)} ms` : '—'}
                  </div>
                </div>
                <div className="rounded-lg bg-slate-50 border border-slate-200 p-2.5">
                  <div className="text-slate-500">P95</div>
                  <div className="mt-0.5 font-bold text-navy tabular-nums">
                    {data.latency_ms.p95_ms !== null ? `${data.latency_ms.p95_ms.toFixed(0)} ms` : '—'}
                  </div>
                </div>
              </div>
              <div className="space-y-1.5 text-xs pt-1 border-t border-slate-100">
                <div className="flex items-center justify-between">
                  <span className="text-slate-600">Ollama ({data.ai_providers.ollama_model || 'n/a'})</span>
                  <StatusPill ok={data.ai_providers.ollama_reachable} label={data.ai_providers.ollama_reachable ? 'Online' : 'Offline'} />
                </div>
                <div className="flex items-center justify-between">
                  <span className="text-slate-600">Groq ({data.ai_providers.groq_model || 'n/a'})</span>
                  <StatusPill ok={data.ai_providers.groq_reachable} label={data.ai_providers.groq_reachable ? 'Online' : 'Offline'} />
                </div>
                <div className="flex items-center justify-between">
                  <span className="text-slate-600">ChromaDB ({data.chromadb.chunk_count} chunks)</span>
                  <StatusPill ok={data.chromadb.ready} label={data.chromadb.ready ? 'Ready' : 'Fallback'} />
                </div>
                <div className="flex items-center justify-between pt-1 text-slate-600">
                  <span>AI Fallback Frequency</span>
                  <span className="font-mono font-semibold text-navy">
                    {data.ai_providers.fallback_rate_pct}% ({data.ai_providers.fallback_calls}/{data.ai_providers.total_calls})
                  </span>
                </div>
              </div>
            </div>

            <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm space-y-3">
              <div className="flex items-center justify-between">
                <h2 className="text-sm font-semibold text-navy flex items-center gap-1.5">
                  <HardDrive className="h-4 w-4 text-cobalt" /> Disk Space
                </h2>
                <StatusPill ok={data.disk.healthy} label={data.disk.healthy ? 'OK' : 'Low Space'} />
              </div>
              {data.disk.total_gb !== null ? (
                <>
                  <div className="text-2xl font-bold text-navy tabular-nums">
                    {data.disk.free_gb?.toFixed(2)} GB free
                  </div>
                  <div className="h-2.5 w-full overflow-hidden rounded-full bg-slate-100">
                    <div
                      className={`h-full rounded-full ${
                        (data.disk.used_pct || 0) >= 90 ? 'bg-red-500' : (data.disk.used_pct || 0) >= 75 ? 'bg-amber-500' : 'bg-cobalt'
                      }`}
                      style={{ width: `${Math.min(100, data.disk.used_pct || 0)}%` }}
                    />
                  </div>
                  <div className="text-xs text-slate-500">
                    {data.disk.used_gb?.toFixed(2)} GB used of {data.disk.total_gb?.toFixed(2)} GB ({data.disk.used_pct}%)
                  </div>
                  {data.disk.scope && (
                    <div className="rounded-lg border border-slate-200 bg-slate-50 px-2.5 py-1.5 text-[11px] text-slate-500">
                      <span className="font-mono font-semibold text-slate-600">{data.disk.scope}</span>
                      {data.disk.note ? ` — ${data.disk.note}` : ''}
                    </div>
                  )}
                </>
              ) : (
                <div className="text-xs text-slate-500">Disk metrics unavailable.</div>
              )}
            </div>
          </section>

          {/* Recent Failures (owner-isolated error codes only) */}
          <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm overflow-x-auto">
            <h2 className="text-sm font-semibold text-navy flex items-center gap-1.5 mb-2">
              {data.recent_failures.length > 0 ? (
                <AlertTriangle className="h-4 w-4 text-amber-600" />
              ) : (
                <ShieldAlert className="h-4 w-4 text-emerald-600" />
              )}
              Your Recent Failed Investigations
            </h2>
            {data.recent_failures.length === 0 ? (
              <div className="text-xs text-slate-500 py-2">
                No failed investigations recorded for your account.
              </div>
            ) : (
              <table className="min-w-full text-xs">
                <thead>
                  <tr className="border-b border-slate-200 text-left text-slate-500">
                    <th className="py-2 pr-3 font-semibold">Case</th>
                    <th className="py-2 pr-3 font-semibold">Service</th>
                    <th className="py-2 pr-3 font-semibold">Error Code</th>
                    <th className="py-2 font-semibold">Timestamp (UTC)</th>
                  </tr>
                </thead>
                <tbody>
                  {data.recent_failures.map((f) => (
                    <tr key={f.case_id} className="border-b border-slate-100">
                      <td className="py-2 pr-3">
                        <button
                          type="button"
                          onClick={() => onOpenCase(f.case_id)}
                          className="font-mono font-semibold text-cobalt hover:underline"
                        >
                          {f.case_id}
                        </button>
                      </td>
                      <td className="py-2 pr-3 text-slate-700">{f.service}</td>
                      <td className="py-2 pr-3 font-mono text-red-700">{f.error_code}</td>
                      <td className="py-2 font-mono text-slate-500">{f.completed_at || '—'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </section>
        </>
      )}
    </div>
  );
};
