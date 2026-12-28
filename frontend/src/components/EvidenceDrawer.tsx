import React, { useEffect } from 'react';
import { X } from 'lucide-react';
import type { EvidenceItem } from '../types';
import { formatUtcTime } from '../utils/format';

interface EvidenceDrawerProps {
  item: EvidenceItem | null;
  onClose: () => void;
}

export const EvidenceDetailBody: React.FC<{ item: EvidenceItem }> = ({ item }) => (
  <div className="space-y-4">
    <div className="flex items-start justify-between gap-2">
      <div>
        <span className="inline-flex items-center rounded bg-slate-900 px-2 py-0.5 font-mono text-xs font-semibold text-white">
          {item.ref}
        </span>
        <h4 className="mt-1.5 text-sm font-semibold text-navy">{item.title}</h4>
      </div>
      <span className="rounded-md border border-slate-200 bg-slate-50 px-2 py-0.5 text-[11px] font-medium uppercase text-slate-600">
        {item.kind.replace('_', ' ')}
      </span>
    </div>

    <p className="text-sm leading-relaxed text-slate-700">{item.summary}</p>

    {item.event_ts && (
      <div className="text-xs text-slate-500">
        Timestamp:{' '}
        <span className="font-mono font-medium text-navy">
          {formatUtcTime(item.event_ts)}
        </span>
      </div>
    )}

    <div className="grid grid-cols-1 gap-3">
      <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
        <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
          Source Locator
        </div>
        <pre className="mt-1.5 overflow-x-auto whitespace-pre-wrap break-words font-mono text-xs text-navy">
          {JSON.stringify(item.locator, null, 2)}
        </pre>
      </div>
      <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
        <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
          Redacted Facts
        </div>
        <pre className="mt-1.5 overflow-x-auto whitespace-pre-wrap break-words font-mono text-xs text-navy">
          {JSON.stringify(item.safe_facts, null, 2)}
        </pre>
      </div>
    </div>

    {item.kind === 'pcap_context' && (
      <div className="rounded-lg border border-amber-200 bg-amber-50 p-3 text-xs text-amber-900">
        <strong>Boundary note:</strong> Packet capture metadata provides supporting
        connection context only. Encrypted TLS traffic cannot establish an HTTP status code.
      </div>
    )}
  </div>
);

export const EvidenceDrawer: React.FC<EvidenceDrawerProps> = ({ item, onClose }) => {
  useEffect(() => {
    if (!item) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [item, onClose]);

  if (!item) return null;

  return (
    <div
      className="fixed inset-0 z-50 flex items-end bg-slate-900/40 backdrop-blur-[1px] md:hidden"
      role="dialog"
      aria-modal="true"
      aria-label={`Evidence ${item.ref} details`}
      onClick={onClose}
    >
      <div
        className="animate-slide-up max-h-[82vh] w-full overflow-y-auto rounded-t-2xl border-t border-slate-200 bg-white p-5 shadow-elevated"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="mb-3 flex items-center justify-between">
          <span className="text-xs font-semibold uppercase tracking-wider text-slate-500">
            Evidence Inspector
          </span>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close evidence drawer"
            className="rounded-md p-1.5 text-slate-500 hover:bg-slate-100 hover:text-navy"
          >
            <X className="h-4 w-4" />
          </button>
        </div>
        <EvidenceDetailBody item={item} />
      </div>
    </div>
  );
};
