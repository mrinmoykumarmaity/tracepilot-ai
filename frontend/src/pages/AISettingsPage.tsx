import React, { useEffect, useState } from 'react';
import {
  Activity,
  Cpu,
  Database,
  Loader2,
  RefreshCw,
  Search,
  ShieldCheck,
  Zap,
} from 'lucide-react';
import { fetchAIMetrics, reindexRAG, searchRAG } from '../api';
import type { AIMetricsResponse, AIStatusResponse, RAGSearchResponse } from '../types';

interface AISettingsPageProps {
  status: AIStatusResponse | null;
  statusLoading: boolean;
  onRefreshStatus: () => void;
}

export const AISettingsPage: React.FC<AISettingsPageProps> = ({
  status,
  statusLoading,
  onRefreshStatus,
}) => {
  const [metrics, setMetrics] = useState<AIMetricsResponse | null>(null);
  const [metricsLoading, setMetricsLoading] = useState(false);
  const [reindexing, setReindexing] = useState(false);
  const [reindexMsg, setReindexMsg] = useState<string | null>(null);

  const [query, setQuery] = useState('HTTP 429 quota Retry-After');
  const [failureClass, setFailureClass] = useState('all');
  const [searching, setSearching] = useState(false);
  const [ragRes, setRagRes] = useState<RAGSearchResponse | null>(null);
  const [ragErr, setRagErr] = useState<string | null>(null);

  const loadMetrics = async () => {
    setMetricsLoading(true);
    try {
      const m = await fetchAIMetrics();
      setMetrics(m);
    } catch {
      // ignore transient
    } finally {
      setMetricsLoading(false);
    }
  };

  useEffect(() => {
    loadMetrics();
  }, []);

  const handleReindex = async () => {
    setReindexing(true);
    setReindexMsg(null);
    try {
      const res = await reindexRAG();
      setReindexMsg(`Indexed ${res.indexed} runbook chunks (${res.embedding_backend || res.status}).`);
      onRefreshStatus();
    } catch (err) {
      setReindexMsg((err as { message?: string }).message || 'Reindex failed.');
    } finally {
      setReindexing(false);
    }
  };

  const handleSearch = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!query.trim()) return;
    setSearching(true);
    setRagErr(null);
    try {
      const res = await searchRAG(query.trim(), failureClass, 5);
      setRagRes(res);
    } catch (err) {
      setRagErr((err as { message?: string }).message || 'Search failed.');
    } finally {
      setSearching(false);
    }
  };

  return (
    <div className="animate-fade-in space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold text-navy">AI Provider &amp; RAG Settings</h1>
          <p className="text-xs text-slate-500">
            Live connectivity, privacy routing policy, ChromaDB semantic search, and real persisted metrics. Zero API keys are displayed.
          </p>
        </div>
        <button
          type="button"
          onClick={() => {
            onRefreshStatus();
            loadMetrics();
          }}
          className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3.5 py-2 text-xs font-semibold text-navy hover:bg-slate-50"
        >
          <RefreshCw className={`h-3.5 w-3.5 ${statusLoading || metricsLoading ? 'animate-spin' : ''}`} />
          Refresh all
        </button>
      </div>

      {/* Provider Cards */}
      <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
        {/* Ollama */}
        <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-card space-y-2.5">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2 font-semibold text-navy">
              <Cpu className="h-4 w-4 text-cobalt" />
              Ollama (Local)
            </div>
            <span
              className={`rounded-full px-2 py-0.5 text-[10px] font-semibold ${
                status?.ollama.reachable ? 'bg-teal-50 text-teal-800 border border-teal-200' : 'bg-rose-50 text-rose-800 border border-rose-200'
              }`}
            >
              {status?.ollama.reachable ? 'Connected' : 'Offline'}
            </span>
          </div>
          <dl className="space-y-1 text-xs">
            <div className="flex justify-between">
              <dt className="text-slate-500">Chat Model</dt>
              <dd className="font-mono font-medium text-navy">{status?.ollama.configured_model || '—'}</dd>
            </div>
            <div className="flex justify-between">
              <dt className="text-slate-500">Embed Model</dt>
              <dd className="font-mono font-medium text-navy">{status?.ollama.embed_model || '—'}</dd>
            </div>
            <div className="flex justify-between">
              <dt className="text-slate-500">Ping Latency</dt>
              <dd className="font-mono text-slate-700">
                {status?.ollama.latency_ms !== null && status?.ollama.latency_ms !== undefined ? `${status.ollama.latency_ms} ms` : '—'}
              </dd>
            </div>
            <div className="flex justify-between">
              <dt className="text-slate-500">Scope</dt>
              <dd className="font-medium text-teal-800">Private + Samples</dd>
            </div>
          </dl>
          {status?.ollama.available_models && status.ollama.available_models.length > 0 && (
            <div className="border-t border-slate-100 pt-2">
              <div className="text-[10px] font-semibold uppercase text-slate-400">Installed Models</div>
              <div className="mt-1 flex flex-wrap gap-1">
                {status.ollama.available_models.map((m) => (
                  <span key={m} className="rounded border border-slate-200 bg-slate-50 px-1.5 py-0.5 font-mono text-[10px] text-slate-700">
                    {m}
                  </span>
                ))}
              </div>
            </div>
          )}
        </section>

        {/* Groq */}
        <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-card space-y-2.5">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2 font-semibold text-navy">
              <Zap className="h-4 w-4 text-amber-600" />
              Groq (Cloud)
            </div>
            <span
              className={`rounded-full px-2 py-0.5 text-[10px] font-semibold ${
                status?.groq.reachable ? 'bg-teal-50 text-teal-800 border border-teal-200' : 'bg-slate-100 text-slate-700 border border-slate-200'
              }`}
            >
              {status?.groq.reachable ? 'Connected' : status?.groq.error || 'Disabled'}
            </span>
          </div>
          <dl className="space-y-1 text-xs">
            <div className="flex justify-between">
              <dt className="text-slate-500">Model</dt>
              <dd className="font-mono font-medium text-navy">{status?.groq.configured_model || '—'}</dd>
            </div>
            <div className="flex justify-between">
              <dt className="text-slate-500">API Key Configured</dt>
              <dd className="font-mono text-slate-700">{status?.groq.configured ? 'Yes (hidden)' : 'No'}</dd>
            </div>
            <div className="flex justify-between">
              <dt className="text-slate-500">Ping Latency</dt>
              <dd className="font-mono text-slate-700">
                {status?.groq.latency_ms !== null && status?.groq.latency_ms !== undefined ? `${status.groq.latency_ms} ms` : '—'}
              </dd>
            </div>
            <div className="flex justify-between">
              <dt className="text-slate-500">Privacy Scope</dt>
              <dd className="font-medium text-amber-800">Synthetic Samples Only</dd>
            </div>
          </dl>
          <div className="flex items-start gap-1.5 rounded-lg border border-teal-200 bg-teal-50 px-2.5 py-2 text-[11px] leading-snug text-teal-900">
            <ShieldCheck className="mt-0.5 h-3.5 w-3.5 shrink-0" />
            <span>
              Private uploads are blocked server-side via{' '}
              <span className="font-mono font-semibold">Source.PRIVATE</span>.
            </span>
          </div>
        </section>

        {/* ChromaDB */}
        <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-card space-y-2.5">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2 font-semibold text-navy">
              <Database className="h-4 w-4 text-cobalt" />
              ChromaDB Vector Index
            </div>
            <span
              className={`rounded-full px-2 py-0.5 text-[10px] font-semibold ${
                status?.rag.ready ? 'bg-cobalt-soft text-cobalt border border-blue-200' : 'bg-amber-50 text-amber-800 border border-amber-200'
              }`}
            >
              {status?.rag.ready ? 'Ready' : 'Fallback'}
            </span>
          </div>
          <dl className="space-y-1 text-xs">
            <div className="flex justify-between">
              <dt className="text-slate-500">Collection</dt>
              <dd className="font-mono text-navy">{status?.rag.collection || '—'}</dd>
            </div>
            <div className="flex justify-between">
              <dt className="text-slate-500">Runbook Chunks</dt>
              <dd className="font-mono font-semibold text-navy">{status?.rag.chunk_count ?? 0}</dd>
            </div>
            <div className="flex justify-between">
              <dt className="text-slate-500">Embeddings</dt>
              <dd className="font-mono text-slate-700">{status?.rag.embedding_backend || '—'}</dd>
            </div>
          </dl>
          <button
            type="button"
            disabled={reindexing}
            onClick={handleReindex}
            className="w-full rounded-lg border border-cobalt/30 bg-cobalt-soft px-3 py-1.5 text-xs font-semibold text-cobalt hover:bg-cobalt hover:text-white disabled:opacity-50"
          >
            {reindexing ? 'Reindexing…' : 'Rebuild Runbook Index'}
          </button>
          {reindexMsg && <div className="text-[11px] font-mono text-teal-800">{reindexMsg}</div>}
        </section>
      </div>

      {/* Interactive Semantic Search Explorer */}
      <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-card space-y-4">
        <div>
          <h2 className="text-base font-semibold text-navy">Runbook Semantic Search (ChromaDB)</h2>
          <p className="text-xs text-slate-500">
            Test live vector retrieval over the approved troubleshooting runbooks (private incident logs are never indexed here).
          </p>
        </div>

        <form onSubmit={handleSearch} className="flex flex-wrap gap-2">
          <input
            type="text"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Describe a failure symptom (e.g. expired TLS certificate, HTTP 429)…"
            className="min-w-[240px] flex-1 rounded-lg border border-slate-300 px-3 py-2 text-xs text-navy"
          />
          <select
            value={failureClass}
            onChange={(e) => setFailureClass(e.target.value)}
            aria-label="Filter failure class"
            className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs text-navy"
          >
            <option value="all">All runbooks</option>
            <option value="rate_limit">rate_limit</option>
            <option value="auth_rejected">auth_rejected</option>
            <option value="upstream_503">upstream_503</option>
            <option value="request_timeout">request_timeout</option>
            <option value="dns_name_error">dns_name_error</option>
            <option value="tcp_refused">tcp_refused</option>
            <option value="tls_cert_error">tls_cert_error</option>
            <option value="db_pool_timeout">db_pool_timeout</option>
          </select>
          <button
            type="submit"
            disabled={searching}
            className="inline-flex items-center gap-1.5 rounded-lg bg-cobalt px-4 py-2 text-xs font-semibold text-white hover:bg-cobalt-hover disabled:opacity-60"
          >
            {searching ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Search className="h-3.5 w-3.5" />}
            Search
          </button>
        </form>

        {ragErr && <div className="text-xs text-rose-700">{ragErr}</div>}

        {ragRes && (
          <div className="space-y-2.5">
            <div className="text-xs text-slate-500">
              Source: <span className="font-mono font-semibold text-cobalt">{ragRes.source}</span> · {ragRes.count} match(es)
            </div>
            {ragRes.results.map((r) => (
              <div key={r.guide_ref} className="rounded-lg border border-slate-200 bg-slate-50/70 p-3 space-y-1">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <span className="rounded bg-navy px-1.5 py-0.5 font-mono text-[10px] font-semibold text-white">
                      {r.guide_ref}
                    </span>
                    <span className="text-xs font-semibold text-navy">{r.heading}</span>
                  </div>
                  <span className="rounded border border-teal-200 bg-teal-50 px-2 py-0.5 font-mono text-[10px] font-semibold text-teal-800">
                    similarity {r.similarity}
                  </span>
                </div>
                <p className="text-xs leading-relaxed text-slate-700">{r.text}</p>
              </div>
            ))}
          </div>
        )}
      </section>

      {/* Real Persisted Provider Performance Telemetry */}
      <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-card space-y-4">
        <div className="flex items-center gap-2">
          <Activity className="h-4 w-4 text-cobalt" />
          <h2 className="text-base font-semibold text-navy">Measured Provider Performance Telemetry</h2>
        </div>

        {!metrics || metrics.summary.length === 0 ? (
          <div className="rounded-lg border border-dashed border-slate-300 bg-slate-50 px-4 py-8 text-center text-xs text-slate-500">
            No persisted provider calls yet. Run an investigation or ask the incident chatbot to record real latency and token metrics.
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[520px] text-left text-xs">
              <thead>
                <tr className="border-b border-slate-200 text-[11px] font-semibold uppercase text-slate-500">
                  <th className="py-2 pr-4">Provider</th>
                  <th className="py-2 pr-4">Model</th>
                  <th className="py-2 pr-4 text-right">Calls</th>
                  <th className="py-2 pr-4 text-right">Avg Latency</th>
                  <th className="py-2 text-right">Total Tokens</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 font-mono tabular-nums">
                {metrics.summary.map((row) => (
                  <tr key={`${row.provider}-${row.model}`}>
                    <td className="py-2.5 pr-4 font-semibold uppercase text-navy">{row.provider}</td>
                    <td className="py-2.5 pr-4 text-slate-700">{row.model}</td>
                    <td className="py-2.5 pr-4 text-right text-navy">{row.calls}</td>
                    <td className="py-2.5 pr-4 text-right text-slate-700">
                      {row.avg_latency_ms !== null ? `${row.avg_latency_ms} ms` : '—'}
                    </td>
                    <td className="py-2.5 text-right text-slate-700">{row.total_tokens}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
};
