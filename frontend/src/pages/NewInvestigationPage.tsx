import React, { useState } from 'react';
import { AlertCircle, FileText, Loader2, Network, Upload, Lock, ShieldCheck } from 'lucide-react';
import type { AIProviderChoice, SampleItem, SessionInfo } from '../types';
import { ProviderSelect } from '../components/ProviderSelect';

interface NewInvestigationPageProps {
  session: SessionInfo | null;
  uploadMode: string;
  samples: SampleItem[];
  aiProvider: AIProviderChoice;
  onChangeAIProvider: (p: AIProviderChoice) => void;
  onSubmitUpload: (params: {
    service: string;
    startUtc: string;
    endUtc: string;
    logFile: File;
    pcapFile?: File | null;
    aiProvider: AIProviderChoice;
  }) => Promise<void>;
  onLaunchSample: (sampleId: string, includePcap: boolean, aiProvider: AIProviderChoice) => Promise<void>;
  onGoLogin: () => void;
}

export const NewInvestigationPage: React.FC<NewInvestigationPageProps> = ({
  session,
  uploadMode,
  samples,
  aiProvider,
  onChangeAIProvider,
  onSubmitUpload,
  onLaunchSample,
  onGoLogin,
}) => {
  const [service, setService] = useState('support-bot');
  const [startUtc, setStartUtc] = useState('2026-12-28T10:00:00Z');
  const [endUtc, setEndUtc] = useState('2026-12-28T10:05:00Z');
  const [logFile, setLogFile] = useState<File | null>(null);
  const [pcapFile, setPcapFile] = useState<File | null>(null);
  const [includeSamplePcap, setIncludeSamplePcap] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const uploadsDisabled =
    uploadMode === 'sample_only' || !session || session.role === 'guest';

  const handleUpload = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    if (!logFile) {
      setError(
        'An application JSONL log is required. Packet captures alone cannot justify a failure diagnosis.'
      );
      return;
    }
    setSubmitting(true);
    try {
      // Hard privacy boundary: private uploaded logs always route strictly to local Ollama
      await onSubmitUpload({ service, startUtc, endUtc, logFile, pcapFile, aiProvider: 'ollama' });
    } catch (err) {
      setError((err as { message?: string }).message || 'Upload rejected.');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="animate-fade-in space-y-6">
      <div>
        <h1 className="text-xl font-bold text-navy">New Investigation</h1>
        <p className="text-xs text-slate-500">
          Submit a UTF-8 JSONL log (max 10 MiB / 50,000 rows) with an optional classic{' '}
          <span className="font-mono">.pcap</span> capture (max 25 MiB / 100,000 packets).
        </p>
      </div>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
        {/* Upload Form */}
        <section className="rounded-xl border border-slate-200 bg-white p-6 shadow-card lg:col-span-2">
          <div className="flex flex-wrap items-center justify-between gap-2 pb-4">
            <h2 className="text-base font-semibold text-navy">Private Log Upload</h2>
            <span className="inline-flex items-center gap-1 rounded border border-teal-200 bg-teal-50 px-2 py-0.5 text-[11px] font-medium text-teal-800">
              <ShieldCheck className="h-3.5 w-3.5" />
              Ollama Local Only (Never sent to Groq)
            </span>
          </div>

          {uploadsDisabled && (
            <div className="mb-4 flex flex-col gap-2 rounded-lg border border-amber-200 bg-amber-50 p-4 text-xs text-amber-900 sm:flex-row sm:items-center sm:justify-between">
              <div className="flex items-start gap-2">
                <Lock className="mt-0.5 h-4 w-4 shrink-0" />
                <div>
                  {uploadMode === 'sample_only'
                    ? 'Private uploads are disabled in sample-only demo mode.'
                    : 'Guest sessions are restricted to curated samples. Sign in as a demo user (e.g. alice@tracepilot.demo) to upload private files.'}
                </div>
              </div>
              {uploadMode !== 'sample_only' && (
                <button
                  type="button"
                  onClick={onGoLogin}
                  className="shrink-0 rounded-lg bg-amber-700 px-3 py-1.5 font-semibold text-white hover:bg-amber-800"
                >
                  Sign In
                </button>
              )}
            </div>
          )}

          <form onSubmit={handleUpload} className="space-y-4">
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
              <label className="flex flex-col gap-1 text-xs font-medium text-slate-700">
                Service Name
                <input
                  type="text"
                  required
                  disabled={uploadsDisabled || submitting}
                  value={service}
                  onChange={(e) => setService(e.target.value)}
                  className="rounded-lg border border-slate-300 px-3 py-2 font-mono text-xs text-navy disabled:bg-slate-50"
                />
              </label>
              <label className="flex flex-col gap-1 text-xs font-medium text-slate-700">
                Start Window (UTC)
                <input
                  type="text"
                  required
                  disabled={uploadsDisabled || submitting}
                  value={startUtc}
                  onChange={(e) => setStartUtc(e.target.value)}
                  placeholder="2026-12-28T10:00:00Z"
                  className="rounded-lg border border-slate-300 px-3 py-2 font-mono text-xs text-navy disabled:bg-slate-50"
                />
              </label>
              <label className="flex flex-col gap-1 text-xs font-medium text-slate-700">
                End Window (UTC, excl.)
                <input
                  type="text"
                  required
                  disabled={uploadsDisabled || submitting}
                  value={endUtc}
                  onChange={(e) => setEndUtc(e.target.value)}
                  placeholder="2026-12-28T10:05:00Z"
                  className="rounded-lg border border-slate-300 px-3 py-2 font-mono text-xs text-navy disabled:bg-slate-50"
                />
              </label>
            </div>

            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
              <label className="flex flex-col gap-2 rounded-xl border border-dashed border-slate-300 bg-slate-50/70 p-4 text-xs transition-colors hover:border-cobalt/50">
                <span className="flex items-center gap-2 font-semibold text-navy">
                  <FileText className="h-4 w-4 text-cobalt" />
                  Application Log (.jsonl) *
                </span>
                <span className="text-slate-500">
                  Required: timezone-aware <span className="font-mono">ts</span>,{' '}
                  <span className="font-mono">service</span>,{' '}
                  <span className="font-mono">attempt_id</span>, and{' '}
                  <span className="font-mono">status</span> or{' '}
                  <span className="font-mono">error_code</span>.
                </span>
                <input
                  type="file"
                  accept=".jsonl,.ndjson,.log,.txt"
                  disabled={uploadsDisabled || submitting}
                  onChange={(e) => setLogFile(e.target.files?.[0] || null)}
                  className="text-xs text-slate-700 file:mr-2 file:rounded file:border-0 file:bg-cobalt-soft file:px-2.5 file:py-1 file:text-xs file:font-semibold file:text-cobalt"
                />
                {logFile && (
                  <span className="font-mono text-[11px] text-teal-700">
                    Selected: {logFile.name} ({(logFile.size / 1024).toFixed(1)} KiB)
                  </span>
                )}
              </label>

              <label className="flex flex-col gap-2 rounded-xl border border-dashed border-slate-300 bg-slate-50/70 p-4 text-xs transition-colors hover:border-cobalt/50">
                <span className="flex items-center gap-2 font-semibold text-navy">
                  <Network className="h-4 w-4 text-slate-600" />
                  Packet Capture (.pcap, optional)
                </span>
                <span className="text-slate-500">
                  Classic PCAP metadata only. Archives and PCAPNG are rejected. Cannot establish encrypted HTTP status.
                </span>
                <input
                  type="file"
                  accept=".pcap"
                  disabled={uploadsDisabled || submitting}
                  onChange={(e) => setPcapFile(e.target.files?.[0] || null)}
                  className="text-xs text-slate-700 file:mr-2 file:rounded file:border-0 file:bg-slate-200 file:px-2.5 file:py-1 file:text-xs file:font-semibold file:text-navy"
                />
                {pcapFile && (
                  <span className="font-mono text-[11px] text-teal-700">
                    Selected: {pcapFile.name} ({(pcapFile.size / 1024).toFixed(1)} KiB)
                  </span>
                )}
              </label>
            </div>

            {error && (
              <div
                role="alert"
                className="flex items-start gap-2 rounded-lg border border-rose-200 bg-rose-50 px-3.5 py-2.5 text-xs text-rose-800"
              >
                <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
                <span>{error}</span>
              </div>
            )}

            <div className="flex flex-wrap items-center justify-between gap-3">
              <button
                type="submit"
                disabled={uploadsDisabled || submitting}
                className="inline-flex items-center gap-2 rounded-xl bg-cobalt px-5 py-2.5 text-sm font-semibold text-white hover:bg-cobalt-hover disabled:opacity-50"
              >
                {submitting ? (
                  <Loader2 className="h-4 w-4 animate-spin" />
                ) : (
                  <Upload className="h-4 w-4" />
                )}
                {submitting ? 'Validating & queueing…' : 'Start investigation'}
              </button>
              <ProviderSelect
                id="upload-provider-select"
                value="ollama"
                onChange={() => {}}
                privateOnly
                compact
              />
            </div>
          </form>
        </section>

        {/* Quick Sample Launcher */}
        <section className="space-y-3 rounded-xl border border-slate-200 bg-white p-5 shadow-card">
          <h2 className="text-base font-semibold text-navy">Or Run a Sample</h2>
          <ProviderSelect
            id="sample-provider-select"
            value={aiProvider}
            onChange={onChangeAIProvider}
          />
          <label className="flex items-center gap-2 text-xs text-slate-700 pt-1">
            <input
              type="checkbox"
              checked={includeSamplePcap}
              onChange={(e) => setIncludeSamplePcap(e.target.checked)}
              className="rounded border-slate-300 text-cobalt"
            />
            Attach matching synthetic PCAP (when available)
          </label>
          <div className="space-y-2.5 pt-1">
            {samples.map((s) => (
              <button
                key={s.sample_id}
                type="button"
                onClick={() => onLaunchSample(s.sample_id, includeSamplePcap, aiProvider)}
                className="w-full rounded-lg border border-slate-200 bg-slate-50 p-3 text-left transition-colors hover:border-cobalt/40 hover:bg-cobalt-soft/50"
              >
                <div className="font-mono text-xs font-semibold text-cobalt">{s.sample_id}</div>
                <div className="mt-0.5 text-xs font-medium text-navy">{s.title}</div>
              </button>
            ))}
          </div>
        </section>
      </div>
    </div>
  );
};
