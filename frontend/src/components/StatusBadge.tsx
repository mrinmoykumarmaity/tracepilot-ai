import React from 'react';
import { classBadgeStyle } from '../utils/format';

export const ClassificationBadge: React.FC<{ classification: string | null }> = ({
  classification,
}) => {
  const s = classBadgeStyle(classification);
  return (
    <span
      className={`inline-flex items-center rounded-full border px-2.5 py-0.5 font-mono text-xs font-medium ${s.bg} ${s.text} ${s.border}`}
    >
      {s.label}
    </span>
  );
};

export const JobStateBadge: React.FC<{ state: string }> = ({ state }) => {
  const map: Record<string, string> = {
    completed: 'bg-teal-50 text-teal-800 border-teal-200',
    running: 'bg-blue-50 text-blue-800 border-blue-200',
    queued: 'bg-slate-100 text-slate-700 border-slate-200',
    failed: 'bg-rose-50 text-rose-800 border-rose-200',
  };
  const cls = map[state] || map.queued;
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-xs font-medium capitalize ${cls}`}
    >
      <span
        className={`h-1.5 w-1.5 rounded-full ${
          state === 'completed'
            ? 'bg-teal-600'
            : state === 'running'
            ? 'animate-pulse bg-blue-600'
            : state === 'failed'
            ? 'bg-rose-600'
            : 'bg-slate-500'
        }`}
      />
      {state}
    </span>
  );
};

export const ModePill: React.FC<{ mode: 'rules_only' | 'assisted' | null; isSample?: boolean }> = ({
  mode,
  isSample,
}) => (
  <div className="flex flex-wrap items-center gap-2">
    {isSample && (
      <span className="inline-flex items-center rounded-md border border-amber-200 bg-amber-50 px-2 py-0.5 text-[11px] font-semibold uppercase tracking-wide text-amber-800">
        Synthetic Sample
      </span>
    )}
    {mode === 'rules_only' && (
      <span className="inline-flex items-center rounded-md border border-slate-200 bg-slate-100 px-2 py-0.5 text-[11px] font-semibold uppercase tracking-wide text-slate-700">
        Rules-Only Mode
      </span>
    )}
    {mode === 'assisted' && (
      <span className="inline-flex items-center rounded-md border border-blue-200 bg-blue-50 px-2 py-0.5 text-[11px] font-semibold uppercase tracking-wide text-blue-800">
        AI-Assisted (Verified)
      </span>
    )}
  </div>
);
