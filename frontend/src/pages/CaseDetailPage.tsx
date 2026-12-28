import React, { useCallback, useEffect, useState } from 'react';
import {
  AlertTriangle,
  ArrowLeft,
  BookOpen,
  CheckCircle2,
  Clock,
  Cpu,
  Database,
  Download,
  FileWarning,
  Hash,
  Info,
  Loader2,
  Sparkles,
  Trash2,
} from 'lucide-react';
import {
  downloadCasePdf,
  fetchCaseEvidence,
  fetchCaseReport,
  fetchCaseStatus,
  reanalyzeCase,
} from '../api';
import type { AIProviderChoice, CaseStatus, EvidenceItem, VerifiedReport } from '../types';
import { addOneMinuteIso, formatPercent, formatUtcRange, formatUtcTime } from '../utils/format';
import { ClassificationBadge, JobStateBadge, ModePill } from '../components/StatusBadge';
import { TimelineChart } from '../components/TimelineChart';
import { EvidenceDetailBody, EvidenceDrawer } from '../components/EvidenceDrawer';
import { CaseQA } from '../components/CaseQA';
import { ProviderSelect } from '../components/ProviderSelect';

interface CaseDetailPageProps {
  token: string;
  caseId: string;
  onBack: () => void;
  onRequestDelete: (caseId: string) => void;
}

const STAGES = [
  'queued',
  'parsing',
  'classification',
  'retrieval',
  'explanation',
  'verification',
  'publishing',
  'completed',
];

export const CaseDetailPage: React.FC<CaseDetailPageProps> = ({
  token,
  caseId,
  onBack,
  onRequestDelete,
}) => {
  const [status, setStatus] = useState<CaseStatus | null>(null);
  const [report, setReport] = useState<VerifiedReport | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [selectedMinute, setSelectedMinute] = useState<string | null>(null);
  const [attemptRows, setAttemptRows] = useState<EvidenceItem[]>([]);
  const [rowsLoading, setRowsLoading] = useState(false);
  const [activeEvidence, setActiveEvidence] = useState<EvidenceItem | null>(null);
  const [mobileDrawerOpen, setMobileDrawerOpen] = useState(false);
  const [pdfDownloading, setPdfDownloading] = useState(false);
  const [reanalyzeProvider, setReanalyzeProvider] = useState<AIProviderChoice>('compare');
  const [reanalyzing, setReanalyzing] = useState(false);

  // Poll GET /api/v1/cases/{id} every 2s until terminal state
  useEffect(() => {
    let cancelled = false;
    let timer: number | undefined;

    const poll = async () => {
      try {
        const s = await fetchCaseStatus(token, caseId);
        if (cancelled) return;
        setStatus(s);
        setError(null);

        if (s.state === 'completed' && s.report_ready) {
          const rep = await fetchCaseReport(token, caseId);
          if (cancelled) return;
          setReport(rep);
          setReanalyzeProvider(rep.is_sample ? 'compare' : 'ollama');
          if (rep.evidence.length > 0) {
            setActiveEvidence((prev) => prev ?? rep.evidence[0]);
          }
          return;
        }
        if (s.state === 'failed') {
          return;
        }
        timer = window.setTimeout(poll, 2000);
      } catch (err) {
        if (cancelled) return;
        setError((err as { message?: string }).message || 'Unable to load case.');
      }
    };

    setStatus(null);
    setReport(null);
    setSelectedMinute(null);
    setActiveEvidence(null);
    setError(null);
    poll();

    return () => {
      cancelled = true;
      if (timer) window.clearTimeout(timer);
    };
  }, [token, caseId]);

  const loadRows = useCallback(async () => {
    if (!report) return;
    setRowsLoading(true);
    try {
      const opts: { kind: string; from?: string; to?: string; limit: number } = {
        kind: 'attempt_row',
        limit: 100,
      };
      if (selectedMinute) {
        opts.from = selectedMinute;
        opts.to = addOneMinuteIso(selectedMinute);
      }
      const res = await fetchCaseEvidence(token, caseId, opts);
      setAttemptRows(res.items);
    } catch {
      setAttemptRows([]);
    } finally {
      setRowsLoading(false);
    }
  }, [token, caseId, report, selectedMinute]);

  useEffect(() => {
    loadRows();
  }, [loadRows]);

  const handleSelectEvidence = (item: EvidenceItem) => {
    setActiveEvidence(item);
    if (window.innerWidth < 768) {
      setMobileDrawerOpen(true);
    }
  };

  const handleSelectEvidenceRef = (ref: string) => {
    if (!report) return;
    const found = report.evidence.find((e) => e.ref === ref);
    if (found) handleSelectEvidence(found);
  };

  const handleReanalyze = async () => {
    if (!report) return;
    setReanalyzing(true);
    setError(null);
    try {
      const updated = await reanalyzeCase(
        token,
        caseId,
        report.is_sample ? reanalyzeProvider : 'ollama'
      );
      setReport(updated);
    } catch (err) {
      setError((err as { message?: string }).message || 'AI re-analysis failed.');
    } finally {
      setReanalyzing(false);
    }
  };

  const handleDownloadPdf = async () => {
    setPdfDownloading(true);
    try {
      const blob = await downloadCasePdf(token, caseId);
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `tracepilot-${caseId}.pdf`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
    } catch (err) {
      setError((err as { message?: string }).message || 'PDF download failed.');
    } finally {
      setPdfDownloading(false);
    }
  };

  if (error && !status) {
    return (
      <div className="space-y-4">
        <button
          type="button"
          onClick={onBack}
          className="inline-flex items-center gap-1.5 text-sm font-medium text-cobalt hover:underline"
        >
          <ArrowLeft className="h-4 w-4" />
          Back to workspace
        </button>
        <div role="alert" className="rounded-xl border border-rose-200 bg-rose-50 p-6 text-rose-900">
          <div className="flex items-center gap-2 font-semibold">
            <AlertTriangle className="h-5 w-5" />
            Unable to load investigation
          </div>
          <p className="mt-2 text-sm">{error}</p>
        </div>
      </div>
    );
  }

  if (!report) {
    const stageIdx = status ? Math.max(0, STAGES.indexOf(status.stage)) : 0;
    return (
      <div className="animate-fade-in space-y-5">
        <button
          type="button"
          onClick={onBack}
          className="inline-flex items-center gap-1.5 text-sm font-medium text-cobalt hover:underline"
        >
          <ArrowLeft className="h-4 w-4" />
          Back to workspace
        </button>

        <section className="rounded-2xl border border-slate-200 bg-white p-6 shadow-card sm:p-8">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <div className="font-mono text-lg font-bold text-navy">{caseId}</div>
              {status && (
                <div className="mt-1 font-mono text-xs text-slate-500">
                  {status.service} · {formatUtcRange(status.window_start, status.window_end)}
                </div>
              )}
            </div>
            {status && <JobStateBadge state={status.state} />}
          </div>

          {status?.state === 'failed' ? (
            <div className="mt-6 rounded-xl border border-rose-200 bg-rose-50 p-5 text-rose-900">
              <div className="flex items-center gap-2 font-semibold">
                <FileWarning className="h-5 w-5" />
                Investigation failed ({status.error_code || 'ERROR'})
              </div>
              <p className="mt-2 text-sm">{status.error_message}</p>
            </div>
          ) : (
            <div className="mt-8 space-y-4">
              <div className="flex items-center gap-2.5 text-sm font-medium text-cobalt">
                <Loader2 className="h-4 w-4 animate-spin" />
                Processing investigation (polling every 2 seconds)… Current stage:{' '}
                <span className="font-mono font-semibold">{status?.stage || 'queued'}</span>
              </div>
              <div className="grid grid-cols-2 gap-2 sm:grid-cols-4 lg:grid-cols-8">
                {STAGES.map((st, idx) => {
                  const done = idx < stageIdx;
                  const active = idx === stageIdx;
                  return (
                    <div
                      key={st}
                      className={`rounded-lg border px-2.5 py-2 text-center font-mono text-[11px] capitalize ${
                        done
                          ? 'border-teal-200 bg-teal-50 text-teal-800'
                          : active
                          ? 'border-cobalt bg-cobalt-soft font-semibold text-cobalt'
                          : 'border-slate-200 bg-slate-50 text-slate-400'
                      }`}
                    >
                      {st}
                    </div>
                  );
                })}
              </div>
            </div>
          )}
        </section>
      </div>
    );
  }

  const activeBucket = selectedMinute
    ? report.timeline.find((b) => b.minute === selectedMinute) || null
    : null;
  const shownAttempts = activeBucket ? activeBucket.attempts : report.attempts;
  const shownFailures = activeBucket ? activeBucket.failures : report.failures;
  const shownSuccesses = activeBucket ? activeBucket.successes : report.successes;
  const shownRate = activeBucket ? activeBucket.failure_rate_pct : report.failure_rate_pct;
  const aiRuns = report.ai_runs || [];

  return (
    <div className="animate-fade-in space-y-5">
      {/* Top Action Bar */}
      <div className="flex flex-col gap-3 lg:flex-row lg:items-start lg:justify-between">
        <div className="space-y-2">
          <button
            type="button"
            onClick={onBack}
            className="inline-flex items-center gap-1.5 text-xs font-semibold text-cobalt hover:underline"
          >
            <ArrowLeft className="h-3.5 w-3.5" />
            Back to Workspace
          </button>
          <div className="flex flex-wrap items-center gap-2.5">
            <h1 className="font-mono text-2xl font-bold tracking-tight text-navy">
              {report.case_id}
            </h1>
            <ClassificationBadge classification={report.classification} />
            <ModePill mode={report.mode} isSample={report.is_sample} />
          </div>
          <div className="flex flex-wrap items-center gap-x-4 gap-y-1 font-mono text-xs text-slate-600">
            <span>Service: <strong className="text-navy">{report.service}</strong></span>
            <span>{formatUtcRange(report.window_start, report.window_end)}</span>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <ProviderSelect
            id="detail-reanalyze-provider"
            value={reanalyzeProvider}
            onChange={setReanalyzeProvider}
            privateOnly={!report.is_sample}
            disabled={reanalyzing}
            compact
          />
          <button
            type="button"
            onClick={handleReanalyze}
            disabled={reanalyzing}
            className="inline-flex items-center gap-1.5 rounded-lg border border-cobalt/30 bg-cobalt-soft px-3 py-2 text-xs font-semibold text-cobalt hover:bg-cobalt hover:text-white disabled:opacity-60"
          >
            {reanalyzing ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
            ) : (
              <Sparkles className="h-3.5 w-3.5" />
            )}
            {reanalyzing ? 'Analyzing…' : 'Run AI'}
          </button>
          <button
            type="button"
            onClick={handleDownloadPdf}
            disabled={pdfDownloading}
            className="inline-flex items-center gap-1.5 rounded-lg bg-cobalt px-4 py-2 text-xs font-semibold text-white shadow-sm hover:bg-cobalt-hover disabled:opacity-60"
          >
            {pdfDownloading ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
            ) : (
              <Download className="h-3.5 w-3.5" />
            )}
            Download PDF
          </button>
          <button
            type="button"
            onClick={() => onRequestDelete(report.case_id)}
            className="inline-flex items-center gap-1.5 rounded-lg border border-rose-200 bg-white px-3.5 py-2 text-xs font-semibold text-rose-700 hover:bg-rose-50"
          >
            <Trash2 className="h-3.5 w-3.5" />
            Delete
          </button>
        </div>
      </div>

      {/* Inline error banner */}
      {error && (
        <div role="alert" className="flex items-center gap-2 rounded-lg border border-rose-200 bg-rose-50 px-4 py-2.5 text-xs text-rose-800">
          <AlertTriangle className="h-4 w-4 shrink-0" />
          <span>{error}</span>
        </div>
      )}

      {/* Fallback notice */}
      {report.fallback_reason && (
        <div className="flex items-start gap-2 rounded-lg border border-amber-200 bg-amber-50 px-4 py-2.5 text-xs text-amber-900">
          <Info className="mt-0.5 h-4 w-4 shrink-0" />
          <span>
            AI routing event: <span className="font-mono font-semibold">{report.fallback_reason}</span>. Deterministic counts, classification, and evidence remain unchanged.
          </span>
        </div>
      )}

      {/* KPI Strip */}
      <section aria-label="Incident counts" className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-card">
          <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
            {activeBucket ? `Attempts (${activeBucket.label})` : 'Total Attempts'}
          </div>
          <div className="mt-1 font-mono text-3xl font-bold tabular-nums text-navy">
            {shownAttempts}
          </div>
          <div className="mt-0.5 text-[11px] text-slate-500">
            Unique attempts (incl. retries)
          </div>
        </div>
        <div className="rounded-xl border border-rose-200 bg-rose-50/40 p-4 shadow-card">
          <div className="text-[11px] font-semibold uppercase tracking-wider text-rose-700">
            Failures
          </div>
          <div className="mt-1 font-mono text-3xl font-bold tabular-nums text-rose-800">
            {shownFailures}
          </div>
          <div className="mt-0.5 text-[11px] text-rose-700/80">
            {activeBucket ? `In ${activeBucket.label} UTC` : 'Status ≥ 400 or error_code'}
          </div>
        </div>
        <div className="rounded-xl border border-teal-200 bg-teal-50/40 p-4 shadow-card">
          <div className="text-[11px] font-semibold uppercase tracking-wider text-teal-800">
            Successes
          </div>
          <div className="mt-1 font-mono text-3xl font-bold tabular-nums text-teal-800">
            {shownSuccesses}
          </div>
          <div className="mt-0.5 text-[11px] text-teal-700/80">HTTP &lt; 400 attempts</div>
        </div>
        <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-card">
          <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
            Failure Rate
          </div>
          <div className="mt-1 font-mono text-3xl font-bold tabular-nums text-navy">
            {formatPercent(shownRate)}
          </div>
          <div className="mt-0.5 text-[11px] text-slate-500">
            {activeBucket ? 'Filtered minute' : report.first_affected_minute ? `First affected: ${report.first_affected_minute} UTC` : 'No failures in window'}
          </div>
        </div>
      </section>

      {/* Side-by-Side AI Comparison Panel (when Compare Both or Groq->Ollama fallback ran) */}
      {aiRuns.length >= 2 && (
        <section className="rounded-xl border border-blue-200 bg-blue-50/40 p-5 shadow-card space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <Sparkles className="h-4 w-4 text-cobalt" />
              <h2 className="text-sm font-semibold text-navy">
                Side-by-Side AI Provider Comparison
              </h2>
            </div>
            <span className="font-mono text-[11px] text-slate-600">
              Identical evidence + RAG context · Classification locked to {report.classification}
            </span>
          </div>
          <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
            {aiRuns.map((run, idx) => (
              <div
                key={`${run.provider}-${idx}`}
                className="flex flex-col justify-between rounded-xl border border-slate-200 bg-white p-4 space-y-3"
              >
                <div className="space-y-2">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <span className="rounded bg-navy px-2 py-0.5 font-mono text-[11px] font-semibold uppercase text-white">
                        {run.provider}
                      </span>
                      <span className="font-mono text-xs text-slate-600">
                        {run.model || 'n/a'}
                      </span>
                    </div>
                    <span
                      className={`rounded-full border px-2 py-0.5 text-[10px] font-semibold ${
                        run.verified
                          ? 'border-teal-200 bg-teal-50 text-teal-800'
                          : 'border-rose-200 bg-rose-50 text-rose-800'
                      }`}
                    >
                      {run.verified ? 'Verified' : 'Fallback / Error'}
                    </span>
                  </div>

                  {run.verified ? (
                    <>
                      <p className="text-xs font-medium text-navy">{run.finding}</p>
                      {run.root_cause_explanation && (
                        <div className="rounded-lg border border-slate-100 bg-slate-50 p-2.5 text-xs leading-relaxed text-slate-700">
                          <span className="font-semibold text-navy">Root cause: </span>
                          {run.root_cause_explanation}
                        </div>
                      )}
                      <div className="flex flex-wrap gap-1.5">
                        {run.evidence_ids.map((eid) => (
                          <button
                            key={eid}
                            type="button"
                            onClick={() => handleSelectEvidenceRef(eid)}
                            className="rounded border border-cobalt/30 bg-cobalt-soft px-1.5 py-0.5 font-mono text-[10px] font-semibold text-cobalt"
                          >
                            {eid}
                          </button>
                        ))}
                        {run.guide_refs.map((gref) => (
                          <span
                            key={gref}
                            className="rounded border border-teal-200 bg-teal-50 px-1.5 py-0.5 font-mono text-[10px] text-teal-800"
                          >
                            {gref}
                          </span>
                        ))}
                      </div>
                    </>
                  ) : (
                    <div className="rounded-lg border border-rose-200 bg-rose-50 p-2.5 text-xs text-rose-800">
                      {run.error || run.fallback_reason || 'Provider failed verification.'}
                    </div>
                  )}
                </div>

                <div className="flex flex-wrap items-center gap-3 border-t border-slate-100 pt-2 font-mono text-[11px] text-slate-500">
                  <span className="inline-flex items-center gap-1">
                    <Clock className="h-3 w-3" />
                    {run.latency_ms !== null ? `${run.latency_ms.toFixed(0)} ms` : '—'}
                  </span>
                  <span className="inline-flex items-center gap-1">
                    <Hash className="h-3 w-3" />
                    {run.usage?.total_tokens !== null && run.usage?.total_tokens !== undefined
                      ? `${run.usage.total_tokens} tok (${run.usage.prompt_tokens ?? 0}/${run.usage.completion_tokens ?? 0})`
                      : 'tokens n/a'}
                  </span>
                </div>
              </div>
            ))}
          </div>
        </section>
      )}

      {/* Phase 4: ML Anomaly Detection & Historical Comparison Card */}
      {report.anomaly_summary && (
        <section className="rounded-xl border border-slate-200 bg-white p-4 shadow-card space-y-2.5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-sm font-semibold text-navy">ML Anomaly Detection</span>
              <span
                className={`rounded-full border px-2 py-0.5 text-[11px] font-semibold ${
                  report.anomaly_summary.severity === 'Critical'
                    ? 'border-red-200 bg-red-50 text-red-700'
                    : report.anomaly_summary.severity === 'High'
                    ? 'border-orange-200 bg-orange-50 text-orange-700'
                    : report.anomaly_summary.severity === 'Medium'
                    ? 'border-amber-200 bg-amber-50 text-amber-700'
                    : report.anomaly_summary.severity === 'Low'
                    ? 'border-blue-200 bg-blue-50 text-blue-700'
                    : 'border-slate-200 bg-slate-50 text-slate-600'
                }`}
              >
                {report.anomaly_summary.severity
                  ? `Severity: ${report.anomaly_summary.severity}`
                  : report.anomaly_summary.available
                  ? 'Normal'
                  : 'Baseline unavailable'}
              </span>
              {report.anomaly_summary.model_version && (
                <span className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-[10px] text-slate-600">
                  {report.anomaly_summary.model_version}
                </span>
              )}
            </div>
            <span className="text-[11px] text-slate-500">
              {report.anomaly_summary.status}
              {report.anomaly_summary.max_anomaly_score !== null && report.anomaly_summary.max_anomaly_score !== undefined
                ? ` · Min score: ${report.anomaly_summary.max_anomaly_score.toFixed(4)}`
                : ''}
            </span>
          </div>
          {report.anomaly_summary.explanation && (
            <p className="text-xs leading-relaxed text-slate-700">{report.anomaly_summary.explanation}</p>
          )}
          {report.anomaly_summary.patterns && report.anomaly_summary.patterns.length > 0 && (
            <div className="flex flex-wrap gap-1.5">
              {report.anomaly_summary.patterns.map((p) => (
                <span key={p} className="rounded border border-amber-200 bg-amber-50 px-2 py-0.5 font-mono text-[10px] font-medium text-amber-800">
                  {p.replace(/_/g, ' ')}
                </span>
              ))}
            </div>
          )}
          {report.historical_comparison && report.historical_comparison.available && (
            <div className="rounded-lg border border-slate-100 bg-slate-50 px-3 py-2 text-xs text-slate-700">
              <span className="font-semibold text-navy">Historical comparison: </span>
              {report.historical_comparison.summary}
            </div>
          )}
        </section>
      )}

      {/* Main Side-by-Side Desktop Layout */}
      <div className="grid grid-cols-1 gap-5 xl:grid-cols-12">
        {/* LEFT COLUMN */}
        <div className="space-y-5 xl:col-span-7">
          <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-card">
            <div className="flex flex-wrap items-center justify-between gap-2 pb-3">
              <div>
                <h2 className="text-sm font-semibold text-navy">Attempts Per Minute (UTC)</h2>
                <p className="text-xs text-slate-500">
                  Click a bar or minute button to filter KPIs and redacted source rows together.
                </p>
              </div>
              {activeBucket && (
                <span className="rounded-md border border-cobalt/30 bg-cobalt-soft px-2.5 py-1 font-mono text-xs font-medium text-cobalt">
                  Active: {activeBucket.label} UTC
                </span>
              )}
            </div>

            <TimelineChart
              timeline={report.timeline}
              selectedMinute={selectedMinute}
              onSelectMinute={setSelectedMinute}
            />

            <div className="mt-4 overflow-x-auto border-t border-slate-100 pt-3">
              <table className="w-full min-w-[460px] text-left text-xs">
                <caption className="sr-only">
                  Per-minute attempt counts for {report.case_id} in UTC
                </caption>
                <thead>
                  <tr className="border-b border-slate-200 text-[11px] font-semibold uppercase tracking-wide text-slate-500">
                    <th className="py-2 pr-3">Minute (UTC)</th>
                    <th className="py-2 pr-3 text-right">Attempts</th>
                    <th className="py-2 pr-3 text-right">Failures</th>
                    <th className="py-2 pr-3 text-right">Successes</th>
                    <th className="py-2 text-right">Failure Rate</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100 font-mono tabular-nums">
                  {report.timeline.map((b) => {
                    const isSel = selectedMinute === b.minute;
                    return (
                      <tr
                        key={b.minute}
                        onClick={() => setSelectedMinute(isSel ? null : b.minute)}
                        className={`cursor-pointer transition-colors ${
                          isSel ? 'bg-cobalt-soft font-semibold text-cobalt' : 'hover:bg-slate-50 text-navy'
                        }`}
                      >
                        <td className="py-2 pr-3">{b.label}</td>
                        <td className="py-2 pr-3 text-right">{b.attempts}</td>
                        <td className="py-2 pr-3 text-right text-rose-700">{b.failures}</td>
                        <td className="py-2 pr-3 text-right text-teal-700">{b.successes}</td>
                        <td className="py-2 text-right">{formatPercent(b.failure_rate_pct)}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </section>

          <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-card">
            <div className="flex flex-wrap items-center justify-between gap-2 pb-3">
              <div>
                <h2 className="text-sm font-semibold text-navy">
                  Redacted Source Attempts
                  {activeBucket && (
                    <span className="ml-2 font-mono text-xs font-medium text-cobalt">
                      ({activeBucket.label} UTC)
                    </span>
                  )}
                </h2>
                <p className="text-xs text-slate-500">
                  Showing {attemptRows.length} redacted row(s) with credentials, cookies, and query strings removed.
                </p>
              </div>
              {rowsLoading && <Loader2 className="h-4 w-4 animate-spin text-cobalt" />}
            </div>

            {attemptRows.length === 0 ? (
              <div className="rounded-lg bg-slate-50 py-6 text-center text-xs text-slate-500">
                No attempt rows match this filter.
              </div>
            ) : (
              <div className="max-h-72 overflow-auto rounded-lg border border-slate-200">
                <table className="w-full min-w-[540px] text-left text-xs">
                  <thead className="sticky top-0 bg-slate-50 text-[11px] font-semibold uppercase tracking-wide text-slate-500">
                    <tr className="border-b border-slate-200">
                      <th className="px-3 py-2">Line</th>
                      <th className="px-3 py-2">Time (UTC)</th>
                      <th className="px-3 py-2">Attempt</th>
                      <th className="px-3 py-2">Signal</th>
                      <th className="px-3 py-2 text-right">Latency</th>
                      <th className="px-3 py-2 text-right">Retry-After</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100 font-mono tabular-nums">
                    {attemptRows.map((row) => {
                      const f = row.safe_facts;
                      const isFail = Boolean(f.is_failure);
                      return (
                        <tr
                          key={row.ref}
                          onClick={() => handleSelectEvidence(row)}
                          className={`cursor-pointer hover:bg-cobalt-soft/50 ${
                            isFail ? 'bg-rose-50/30' : ''
                          }`}
                        >
                          <td className="px-3 py-2 text-slate-500">{String(f.line_number ?? '—')}</td>
                          <td className="px-3 py-2 text-slate-700">{formatUtcTime(row.event_ts)}</td>
                          <td className="px-3 py-2 font-medium text-navy">{String(f.attempt_id ?? '—')}</td>
                          <td className={`px-3 py-2 font-medium ${isFail ? 'text-rose-700' : 'text-teal-700'}`}>
                            {f.status !== null && f.status !== undefined
                              ? `HTTP ${f.status}`
                              : String(f.error_code ?? '—')}
                          </td>
                          <td className="px-3 py-2 text-right text-slate-700">
                            {f.latency_ms !== null && f.latency_ms !== undefined ? `${f.latency_ms} ms` : '—'}
                          </td>
                          <td className="px-3 py-2 text-right text-amber-800">
                            {f.retry_after_s !== null && f.retry_after_s !== undefined ? `${f.retry_after_s}s` : '—'}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </section>

          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <section className="rounded-xl border border-slate-200 bg-white p-4 shadow-card">
              <h3 className="text-sm font-semibold text-navy">Input Quality</h3>
              <dl className="mt-3 grid grid-cols-2 gap-y-2 text-xs">
                <dt className="text-slate-500">Accepted rows</dt>
                <dd className="text-right font-mono font-semibold text-teal-700 tabular-nums">
                  {report.input_quality.accepted_rows}
                </dd>
                <dt className="text-slate-500">Skipped lines</dt>
                <dd className="text-right font-mono font-semibold text-amber-800 tabular-nums">
                  {report.input_quality.skipped_lines}
                </dd>
                <dt className="text-slate-500">Duplicates</dt>
                <dd className="text-right font-mono text-navy tabular-nums">
                  {report.input_quality.duplicate_rows}
                </dd>
                <dt className="text-slate-500">Conflicts excl.</dt>
                <dd className="text-right font-mono text-navy tabular-nums">
                  {report.input_quality.conflicting_duplicate_rows}
                </dd>
                <dt className="text-slate-500">PCAP attached</dt>
                <dd className="text-right font-mono text-navy">
                  {report.input_quality.pcap_attached
                    ? `Yes (${report.input_quality.pcap_packets_inspected} pkts)`
                    : 'No'}
                </dd>
              </dl>
              {report.input_quality.skipped_samples.length > 0 && (
                <div className="mt-3 rounded-md bg-amber-50 p-2 text-[11px] text-amber-900">
                  Skipped line numbers:{' '}
                  <span className="font-mono font-medium">
                    {report.input_quality.skipped_samples.map((s) => s.line_number).join(', ')}
                  </span>
                </div>
              )}
            </section>

            <section className="rounded-xl border border-slate-200 bg-white p-4 shadow-card">
              <div className="flex items-center justify-between gap-2">
                <h3 className="text-sm font-semibold text-navy">Anomaly Highlights</h3>
                <span className="rounded border border-slate-200 bg-slate-50 px-1.5 py-0.5 text-[10px] font-semibold uppercase text-slate-600">
                  P1 · {report.anomaly_summary.method}
                </span>
              </div>
              <div className="mt-2.5 text-xs font-semibold text-slate-800">
                {report.anomaly_summary.status}
              </div>
              <p className="mt-1.5 text-xs leading-relaxed text-slate-500">
                {report.anomaly_summary.note}
              </p>
            </section>
          </div>
        </div>

        {/* RIGHT COLUMN */}
        <div className="space-y-5 xl:col-span-5">
          {/* Primary Finding & Root Cause Explanation */}
          <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-card space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="text-[11px] font-semibold uppercase tracking-wider text-cobalt">
                Primary Diagnosis
              </div>
              <div className="flex flex-wrap items-center gap-1.5 font-mono text-[10px] text-slate-600">
                <span className="inline-flex items-center gap-1 rounded border border-slate-200 bg-slate-50 px-1.5 py-0.5">
                  <Cpu className="h-2.5 w-2.5" />
                  {report.versions.ai_provider}
                  {report.versions.ai_model ? `:${report.versions.ai_model}` : ''}
                </span>
                {report.ai_latency_ms !== null && report.ai_latency_ms !== undefined && (
                  <span className="inline-flex items-center gap-0.5 rounded border border-slate-200 bg-slate-50 px-1.5 py-0.5">
                    <Clock className="h-2.5 w-2.5" />
                    {report.ai_latency_ms.toFixed(0)}ms
                  </span>
                )}
                {report.ai_usage?.total_tokens !== null && report.ai_usage?.total_tokens !== undefined && (
                  <span className="inline-flex items-center gap-0.5 rounded border border-slate-200 bg-slate-50 px-1.5 py-0.5">
                    <Hash className="h-2.5 w-2.5" />
                    {report.ai_usage.total_tokens} tok
                  </span>
                )}
              </div>
            </div>

            <h2 className="text-lg font-bold text-navy">{report.classification_label}</h2>
            <p className="text-sm leading-relaxed text-slate-700">{report.finding}</p>

            {report.root_cause_explanation && (
              <div className="rounded-lg border border-blue-200 bg-blue-50/50 p-3 text-xs leading-relaxed text-slate-800">
                <div className="mb-1 text-[10px] font-semibold uppercase tracking-wider text-cobalt">
                  Evidence-Backed Root Cause Explanation
                </div>
                {report.root_cause_explanation}
              </div>
            )}

            {report.rag_context && (
              <div className="flex flex-wrap items-center gap-1.5 text-[11px] text-slate-500">
                <Database className="h-3 w-3 text-cobalt" />
                <span>RAG: <strong className="font-mono text-navy">{report.rag_context.source}</strong></span>
                {report.rag_context.embedding_backend && (
                  <span className="font-mono text-[10px]">({report.rag_context.embedding_backend})</span>
                )}
                {report.rag_context.matched_refs.map((m) => (
                  <span key={m.guide_ref} className="rounded border border-slate-200 bg-slate-50 px-1.5 py-0.5 font-mono text-[10px] text-slate-700">
                    {m.guide_ref}{m.similarity !== null ? ` (${m.similarity})` : ''}
                  </span>
                ))}
              </div>
            )}

            {report.missing_evidence_request && (
              <div className="rounded-lg border border-amber-200 bg-amber-50 p-3 text-xs font-medium text-amber-900">
                <strong>Missing evidence requested:</strong> {report.missing_evidence_request}
              </div>
            )}

            {report.competing_signals.length > 0 && (
              <div className="border-t border-slate-100 pt-3">
                <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                  Failure Signal Breakdown
                </div>
                <div className="mt-2 space-y-2">
                  {report.competing_signals.map((sig) => (
                    <div key={sig.classification} className="space-y-1">
                      <div className="flex items-center justify-between text-xs">
                        <span className="font-mono font-medium text-navy">{sig.classification}</span>
                        <span className="font-mono tabular-nums text-slate-600">
                          {sig.count} ({formatPercent(sig.share_pct)})
                        </span>
                      </div>
                      <div className="h-1.5 w-full overflow-hidden rounded-full bg-slate-100">
                        <div
                          className="h-full rounded-full bg-rose-600"
                          style={{ width: `${Math.min(100, sig.share_pct)}%` }}
                        />
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </section>

          {/* Evidence Explorer search/summary + Clickable Evidence Cards */}
          <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-card space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="text-sm font-semibold text-navy">Supporting Evidence Explorer</h2>
              <span className="font-mono text-[10px] text-slate-500">
                {report.evidence.length} curated item(s)
              </span>
            </div>
            <div className="space-y-2">
              {report.evidence.map((ev) => {
                const isSelected = activeEvidence?.ref === ev.ref;
                return (
                  <button
                    key={ev.ref}
                    type="button"
                    onClick={() => handleSelectEvidence(ev)}
                    className={`w-full rounded-lg border p-3 text-left transition-all ${
                      isSelected
                        ? 'border-cobalt bg-cobalt-soft/60 ring-1 ring-cobalt/30'
                        : 'border-slate-200 bg-slate-50/60 hover:border-slate-300 hover:bg-slate-50'
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="inline-flex items-center gap-2">
                        <span className="rounded bg-navy px-1.5 py-0.5 font-mono text-[11px] font-semibold text-white">
                          {ev.ref}
                        </span>
                        <span className="text-xs font-semibold text-navy">{ev.title}</span>
                      </span>
                      <span className="text-[10px] font-semibold uppercase text-slate-500">
                        {ev.kind.replace('_', ' ')}
                      </span>
                    </div>
                    <p className="mt-1.5 text-xs leading-relaxed text-slate-700">{ev.summary}</p>
                  </button>
                );
              })}
            </div>

            {activeEvidence && (
              <div className="hidden border-t border-slate-100 pt-4 md:block">
                <EvidenceDetailBody item={activeEvidence} />
              </div>
            )}
          </section>

          {/* Cited Next Steps */}
          <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-card space-y-3">
            <div className="flex items-center gap-2">
              <BookOpen className="h-4 w-4 text-teal-700" />
              <h2 className="text-sm font-semibold text-navy">Recommended Next Steps</h2>
            </div>

            {report.actions.length > 0 ? (
              report.actions.map((act) => (
                <div
                  key={act.guide_ref}
                  className="rounded-lg border border-teal-200 bg-teal-50/50 p-3.5"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="text-xs font-semibold text-teal-950">{act.title}</span>
                    <span className="rounded border border-teal-300 bg-white px-2 py-0.5 font-mono text-[10px] font-semibold text-teal-800">
                      {act.source} · {act.version} · §{act.section}
                    </span>
                  </div>
                  <p className="mt-1.5 text-xs leading-relaxed text-teal-900">{act.summary}</p>
                </div>
              ))
            ) : (
              <div className="flex items-start gap-2 rounded-lg border border-slate-200 bg-slate-50 p-3 text-xs text-slate-600">
                <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-slate-400" />
                <span>
                  {report.classification === 'healthy'
                    ? 'Zero failures detected — no remediation step is required.'
                    : 'No approved runbook action was attached; gather the requested missing evidence before changing production configuration.'}
                </span>
              </div>
            )}

            <div className="border-t border-slate-100 pt-3">
              <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                Limitations
              </div>
              <ul className="mt-1.5 list-disc space-y-1 pl-4 text-xs text-slate-600">
                {report.limitations.map((lim, i) => (
                  <li key={i}>{lim}</li>
                ))}
              </ul>
            </div>

            <div className="border-t border-slate-100 pt-2.5 font-mono text-[10px] text-slate-400">
              {report.versions.rules_version} · {report.versions.runbook_version} ·{' '}
              {report.versions.index_version} · ai:{report.versions.ai_provider}
            </div>
          </section>

          {/* 8-Agent LangGraph Workflow Trace & tracepilot_dual Check */}
          {report.agent_trace && report.agent_trace.length > 0 && (
            <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-card space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h2 className="text-sm font-semibold text-navy">LangGraph Multi-Agent Workflow ({report.agent_trace?.length || 0} Agents)</h2>
                {report.dual_router && (
                  <span className="rounded border border-cobalt/30 bg-cobalt-soft px-2 py-0.5 font-mono text-[10px] font-semibold text-cobalt">
                    tracepilot_dual: {report.dual_router.mode}
                  </span>
                )}
              </div>
              <ol className="space-y-1.5">
                {report.agent_trace.map((step, i) => (
                  <li
                    key={`${step.agent}-${i}`}
                    className="flex items-start justify-between gap-2 rounded-lg border border-slate-100 bg-slate-50/80 px-3 py-2 text-xs"
                  >
                    <div className="min-w-0">
                      <div className="flex items-center gap-1.5">
                        <span className="font-mono text-[10px] font-semibold text-slate-400">
                          {i + 1}.
                        </span>
                        <span className="font-semibold text-navy">{step.agent}</span>
                      </div>
                      <div className="mt-0.5 text-[11px] text-slate-600">{step.summary}</div>
                    </div>
                    <div className="shrink-0 text-right">
                      <span
                        className={`inline-block rounded px-1.5 py-0.5 text-[10px] font-semibold capitalize ${
                          step.status === 'completed'
                            ? 'bg-teal-50 text-teal-800'
                            : step.status === 'fallback'
                            ? 'bg-amber-50 text-amber-800'
                            : 'bg-slate-200 text-slate-600'
                        }`}
                      >
                        {step.status}
                      </span>
                      <div className="mt-0.5 font-mono text-[10px] text-slate-400">
                        {step.duration_ms.toFixed(0)}ms
                      </div>
                    </div>
                  </li>
                ))}
              </ol>
            </section>
          )}

          {/* Hybrid Incident AI Chatbot */}
          <CaseQA
            token={token}
            caseId={report.case_id}
            isSample={report.is_sample}
            onSelectEvidenceRef={handleSelectEvidenceRef}
          />
        </div>
      </div>

      <EvidenceDrawer
        item={mobileDrawerOpen ? activeEvidence : null}
        onClose={() => setMobileDrawerOpen(false)}
      />
    </div>
  );
};
