import React, { useState } from 'react';
import { RefreshCw, Trash2, Filter } from 'lucide-react';
import type { CaseSummary } from '../types';
import { formatPercent, formatUtcRange } from '../utils/format';
import { ClassificationBadge, JobStateBadge } from '../components/StatusBadge';

interface CaseHistoryPageProps {
  cases: CaseSummary[];
  loading: boolean;
  hasMore: boolean;
  onRefresh: (from?: string, to?: string) => void;
  onLoadMore: () => void;
  onOpenCase: (caseId: string) => void;
  onDeleteCase: (caseId: string) => void;
}

export const CaseHistoryPage: React.FC<CaseHistoryPageProps> = ({
  cases,
  loading,
  hasMore,
  onRefresh,
  onLoadMore,
  onOpenCase,
  onDeleteCase,
}) => {
  const [fromFilter, setFromFilter] = useState('');
  const [toFilter, setToFilter] = useState('');

  const applyFilters = (e: React.FormEvent) => {
    e.preventDefault();
    onRefresh(fromFilter.trim() || undefined, toFilter.trim() || undefined);
  };

  return (
    <div className="animate-fade-in space-y-5">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h1 className="text-xl font-bold text-navy">Case History</h1>
          <p className="text-xs text-slate-500">
            Owner-scoped investigations with UTC window filtering and cursor pagination.
          </p>
        </div>
        <button
          type="button"
          onClick={() => onRefresh(fromFilter || undefined, toFilter || undefined)}
          disabled={loading}
          className="inline-flex items-center gap-1.5 self-start rounded-lg border border-slate-200 bg-white px-3.5 py-2 text-xs font-semibold text-navy hover:bg-slate-50"
        >
          <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} />
          Refresh
        </button>
      </div>

      <form
        onSubmit={applyFilters}
        className="flex flex-wrap items-end gap-3 rounded-xl border border-slate-200 bg-white p-4 shadow-card"
      >
        <div className="flex items-center gap-1.5 text-xs font-semibold text-slate-600 self-center pr-1">
          <Filter className="h-3.5 w-3.5 text-cobalt" />
          UTC Filter
        </div>
        <label className="flex flex-col gap-1 text-xs text-slate-600">
          From (ISO UTC)
          <input
            type="text"
            value={fromFilter}
            onChange={(e) => setFromFilter(e.target.value)}
            placeholder="2026-12-28T00:00:00Z"
            className="rounded-lg border border-slate-300 px-2.5 py-1.5 font-mono text-xs text-navy"
          />
        </label>
        <label className="flex flex-col gap-1 text-xs text-slate-600">
          To (ISO UTC)
          <input
            type="text"
            value={toFilter}
            onChange={(e) => setToFilter(e.target.value)}
            placeholder="2026-12-29T00:00:00Z"
            className="rounded-lg border border-slate-300 px-2.5 py-1.5 font-mono text-xs text-navy"
          />
        </label>
        <button
          type="submit"
          className="rounded-lg bg-cobalt px-3.5 py-1.5 text-xs font-semibold text-white hover:bg-cobalt-hover"
        >
          Apply
        </button>
        {(fromFilter || toFilter) && (
          <button
            type="button"
            onClick={() => {
              setFromFilter('');
              setToFilter('');
              onRefresh();
            }}
            className="rounded-lg border border-slate-200 px-3 py-1.5 text-xs font-medium text-slate-600 hover:bg-slate-50"
          >
            Reset
          </button>
        )}
      </form>

      <div className="rounded-xl border border-slate-200 bg-white shadow-card overflow-hidden">
        {cases.length === 0 ? (
          <div className="px-6 py-14 text-center text-sm text-slate-500">
            No investigations match the current account and filters.
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[740px] text-left text-sm">
              <thead className="bg-slate-50/80">
                <tr className="border-b border-slate-200 text-xs font-semibold uppercase tracking-wide text-slate-500">
                  <th className="px-4 py-3">Case ID</th>
                  <th className="px-4 py-3">Service & Window</th>
                  <th className="px-4 py-3">State</th>
                  <th className="px-4 py-3">Diagnosis</th>
                  <th className="px-4 py-3 text-right">Attempts</th>
                  <th className="px-4 py-3 text-right">Rate</th>
                  <th className="px-4 py-3 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {cases.map((c) => (
                  <tr key={c.id} className="hover:bg-slate-50/80">
                    <td className="px-4 py-3">
                      <button
                        type="button"
                        onClick={() => onOpenCase(c.id)}
                        className="font-mono text-xs font-semibold text-cobalt hover:underline"
                      >
                        {c.id}
                      </button>
                      {c.is_sample && (
                        <div className="mt-0.5 text-[10px] font-semibold uppercase text-amber-700">
                          Synthetic sample
                        </div>
                      )}
                    </td>
                    <td className="px-4 py-3">
                      <div className="font-mono text-xs font-medium text-navy">{c.service}</div>
                      <div className="font-mono text-[11px] text-slate-500">
                        {formatUtcRange(c.window_start, c.window_end)}
                      </div>
                    </td>
                    <td className="px-4 py-3">
                      <JobStateBadge state={c.state} />
                    </td>
                    <td className="px-4 py-3">
                      <ClassificationBadge classification={c.classification} />
                    </td>
                    <td className="px-4 py-3 text-right font-mono text-xs tabular-nums text-navy">
                      {c.attempts ?? '—'}
                    </td>
                    <td className="px-4 py-3 text-right font-mono text-xs tabular-nums text-slate-700">
                      {formatPercent(c.failure_rate_pct)}
                    </td>
                    <td className="px-4 py-3 text-right">
                      <button
                        type="button"
                        onClick={() => onDeleteCase(c.id)}
                        aria-label={`Delete ${c.id}`}
                        className="inline-flex items-center gap-1 rounded-md px-2 py-1 text-xs font-medium text-rose-700 hover:bg-rose-50"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                        Delete
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {hasMore && (
          <div className="border-t border-slate-100 p-3 text-center">
            <button
              type="button"
              onClick={onLoadMore}
              disabled={loading}
              className="rounded-lg border border-slate-200 bg-white px-4 py-1.5 text-xs font-semibold text-navy hover:bg-slate-50"
            >
              Load older cases
            </button>
          </div>
        )}
      </div>
    </div>
  );
};
