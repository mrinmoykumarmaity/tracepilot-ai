import React from 'react';
import {
  ArrowRight,
  FileSearch,
  Loader2,
  Play,
  PlusCircle,
  ShieldAlert,
  Sparkles,
} from 'lucide-react';
import type { AIProviderChoice, AIStatusResponse, CaseSummary, SampleItem } from '../types';
import { formatPercent, formatUtcRange } from '../utils/format';
import { ClassificationBadge, JobStateBadge } from '../components/StatusBadge';
import { AIStatusBar } from '../components/AIStatusBar';
import { ProviderSelect } from '../components/ProviderSelect';

interface WorkspacePageProps {
  samples: SampleItem[];
  recentCases: CaseSummary[];
  launchingSampleId: string | null;
  aiStatus: AIStatusResponse | null;
  aiStatusLoading: boolean;
  onRefreshAIStatus: () => void;
  aiProvider: AIProviderChoice;
  onChangeAIProvider: (p: AIProviderChoice) => void;
  onTrySample: (sampleId: string) => void;
  onNewInvestigation: () => void;
  onOpenCase: (caseId: string) => void;
  onViewHistory: () => void;
  error: string | null;
}

export const WorkspacePage: React.FC<WorkspacePageProps> = ({
  samples,
  recentCases,
  launchingSampleId,
  aiStatus,
  aiStatusLoading,
  onRefreshAIStatus,
  aiProvider,
  onChangeAIProvider,
  onTrySample,
  onNewInvestigation,
  onOpenCase,
  onViewHistory,
  error,
}) => {
  return (
    <div className="animate-fade-in space-y-5">
      {/* Live Hybrid AI Provider Connectivity Bar */}
      <AIStatusBar
        status={aiStatus}
        loading={aiStatusLoading}
        onRefresh={onRefreshAIStatus}
      />

      {/* Hero Workspace Banner */}
      <section className="rounded-2xl border border-slate-200 bg-white p-6 shadow-card lg:p-8">
        <div className="flex flex-col gap-6 lg:flex-row lg:items-center lg:justify-between">
          <div className="max-w-2xl space-y-3">
            <div className="inline-flex items-center gap-2 rounded-full border border-cobalt/20 bg-cobalt-soft px-3 py-1 text-xs font-semibold text-cobalt">
              <Sparkles className="h-3.5 w-3.5" />
              Hybrid LangGraph AI (Ollama + Groq) · ChromaDB RAG · Deterministic Rules
            </div>
            <h1 className="text-2xl font-bold tracking-tight text-navy sm:text-3xl">
              What failed? Which records prove it? What should you check next?
            </h1>
            <p className="text-sm leading-relaxed text-slate-600 sm:text-base">
              Deterministic rules classify every incident first. Choose local{' '}
              <strong>Ollama</strong> (private &amp; offline), fast <strong>Groq</strong>{' '}
              (synthetic samples only), <strong>Auto</strong> routing with automatic
              fallback, or <strong>Compare Both</strong> side-by-side.
            </p>
          </div>

          <div className="flex flex-col gap-2.5 lg:min-w-[260px]">
            <ProviderSelect
              id="workspace-provider-select"
              value={aiProvider}
              onChange={onChangeAIProvider}
            />
            <button
              type="button"
              disabled={launchingSampleId !== null}
              onClick={() => onTrySample('INC-042')}
              className="inline-flex items-center justify-center gap-2 rounded-xl bg-cobalt px-5 py-3 text-sm font-semibold text-white shadow-sm transition-all hover:bg-cobalt-hover disabled:opacity-60"
            >
              {launchingSampleId === 'INC-042' ? (
                <Loader2 className="h-4 w-4 animate-spin" />
              ) : (
                <Play className="h-4 w-4 fill-current" />
              )}
              Try sample incident
            </button>
            <button
              type="button"
              onClick={onNewInvestigation}
              className="inline-flex items-center justify-center gap-2 rounded-xl border border-slate-300 bg-white px-5 py-2.5 text-sm font-semibold text-navy transition-colors hover:bg-slate-50"
            >
              <PlusCircle className="h-4 w-4" />
              New investigation
            </button>
          </div>
        </div>

        {error && (
          <div
            role="alert"
            className="mt-4 flex items-start gap-2 rounded-lg border border-rose-200 bg-rose-50 px-3.5 py-2.5 text-sm text-rose-800"
          >
            <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0" />
            <span>{error}</span>
          </div>
        )}
      </section>

      {/* Curated Synthetic Sample Cases */}
      <section className="space-y-3">
        <div>
          <h2 className="text-base font-semibold text-navy">Curated Sample Incidents</h2>
          <p className="text-xs text-slate-500">
            Synthetic datasets processed end-to-end by the live worker queue using your selected AI provider mode.
          </p>
        </div>

        <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
          {samples.map((s) => {
            const busy = launchingSampleId === s.sample_id;
            return (
              <div
                key={s.sample_id}
                className="flex flex-col justify-between rounded-xl border border-slate-200 bg-white p-5 shadow-card transition-shadow hover:shadow-md"
              >
                <div className="space-y-2.5">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <span className="rounded border border-amber-200 bg-amber-50 px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wide text-amber-800">
                      Synthetic
                    </span>
                    <span className="rounded border border-slate-200 bg-slate-50 px-2 py-0.5 font-mono text-[10px] font-medium text-slate-700">
                      {s.service}
                    </span>
                    {s.has_pcap && (
                      <span className="rounded border border-blue-200 bg-blue-50 px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wide text-blue-700">
                        + PCAP
                      </span>
                    )}
                  </div>
                  <h3 className="text-sm font-semibold text-navy">{s.title}</h3>
                  <p className="text-xs leading-relaxed text-slate-600">{s.description}</p>
                  <div className="font-mono text-[11px] text-slate-500">
                    {formatUtcRange(s.window_start, s.window_end)}
                  </div>
                </div>

                <button
                  type="button"
                  disabled={launchingSampleId !== null}
                  onClick={() => onTrySample(s.sample_id)}
                  className="mt-4 inline-flex w-full items-center justify-center gap-1.5 rounded-lg border border-cobalt/30 bg-cobalt-soft px-3.5 py-2 text-xs font-semibold text-cobalt transition-colors hover:bg-cobalt hover:text-white disabled:opacity-50"
                >
                  {busy ? (
                    <>
                      <Loader2 className="h-3.5 w-3.5 animate-spin" />
                      Queueing…
                    </>
                  ) : (
                    <>
                      Run {s.sample_id} ({aiProvider})
                      <ArrowRight className="h-3.5 w-3.5" />
                    </>
                  )}
                </button>
              </div>
            );
          })}
        </div>
      </section>

      {/* Recent Investigations */}
      <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-card">
        <div className="flex items-center justify-between gap-2 pb-4">
          <div className="flex items-center gap-2">
            <FileSearch className="h-4 w-4 text-cobalt" />
            <h2 className="text-base font-semibold text-navy">Recent Investigations</h2>
          </div>
          {recentCases.length > 0 && (
            <button
              type="button"
              onClick={onViewHistory}
              className="text-xs font-semibold text-cobalt hover:underline"
            >
              View all history →
            </button>
          )}
        </div>

        {recentCases.length === 0 ? (
          <div className="rounded-lg border border-dashed border-slate-300 bg-slate-50 px-6 py-10 text-center">
            <p className="text-sm font-medium text-navy">No investigations yet in this session</p>
            <p className="mt-1 text-xs text-slate-500">
              Click <strong>Try sample incident</strong> above to generate INC-042 without registering.
            </p>
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[600px] text-left text-sm">
              <thead>
                <tr className="border-b border-slate-200 text-xs font-semibold uppercase tracking-wide text-slate-500">
                  <th className="py-2.5 pr-4">Case ID</th>
                  <th className="py-2.5 pr-4">Service</th>
                  <th className="py-2.5 pr-4">State</th>
                  <th className="py-2.5 pr-4">Classification</th>
                  <th className="py-2.5 pr-4 text-right">Failures / Attempts</th>
                  <th className="py-2.5 text-right">Failure Rate</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {recentCases.map((c) => (
                  <tr
                    key={c.id}
                    onClick={() => onOpenCase(c.id)}
                    className="cursor-pointer transition-colors hover:bg-slate-50"
                  >
                    <td className="py-3 pr-4 font-mono text-xs font-semibold text-cobalt">
                      {c.id}
                      {c.is_sample && (
                        <span className="ml-2 rounded bg-amber-50 px-1.5 py-0.5 font-sans text-[10px] font-medium text-amber-800">
                          sample
                        </span>
                      )}
                    </td>
                    <td className="py-3 pr-4 font-mono text-xs text-slate-700">{c.service}</td>
                    <td className="py-3 pr-4">
                      <JobStateBadge state={c.state} />
                    </td>
                    <td className="py-3 pr-4">
                      <ClassificationBadge classification={c.classification} />
                    </td>
                    <td className="py-3 pr-4 text-right font-mono text-xs tabular-nums text-navy">
                      {c.attempts !== null ? `${c.failures ?? 0} / ${c.attempts}` : '—'}
                    </td>
                    <td className="py-3 text-right font-mono text-xs tabular-nums text-slate-700">
                      {formatPercent(c.failure_rate_pct)}
                    </td>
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
