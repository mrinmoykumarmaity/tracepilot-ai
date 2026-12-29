import React, { useState } from 'react';
import {
  ArrowRight,
  CheckCircle2,
  Cpu,
  Database,
  FileSearch,
  FileText,
  Lock,
  Network,
  Play,
  ShieldCheck,
  Sparkles,
} from 'lucide-react';
import { ThemeToggle } from '../components/ThemeToggle';
import type { ThemeMode } from '../utils/theme';

interface LandingPageProps {
  theme: ThemeMode;
  onToggleTheme: () => void;
  onTryLiveDemo: () => void;
  onOpenWorkspace: () => void;
  onOpenLogin: () => void;
  launchingDemo: boolean;
}

type PreviewTab = 'logs' | 'classify' | 'anomaly' | 'evidence' | 'verify';

const PREVIEW_TABS: { id: PreviewTab; label: string }[] = [
  { id: 'logs', label: 'Logs' },
  { id: 'classify', label: 'Rules' },
  { id: 'anomaly', label: 'ML Anomaly' },
  { id: 'evidence', label: 'Evidence' },
  { id: 'verify', label: 'Verified Report' },
];

export const LandingPage: React.FC<LandingPageProps> = ({
  theme,
  onToggleTheme,
  onTryLiveDemo,
  onOpenWorkspace,
  onOpenLogin,
  launchingDemo,
}) => {
  const [previewTab, setPreviewTab] = useState<PreviewTab>('classify');

  return (
    <div className="min-h-screen bg-surface text-navy">
      {/* Navigation Bar */}
      <header className="sticky top-0 z-40 border-b border-slate-200 bg-white/95 backdrop-blur">
        <div className="mx-auto flex max-w-7xl items-center justify-between gap-4 px-4 py-3 sm:px-6 lg:px-8">
          <div className="flex items-center gap-2.5">
            <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-cobalt text-white shadow-sm">
              <ShieldCheck className="h-4.5 w-4.5" />
            </div>
            <div>
              <div className="text-sm font-bold tracking-tight text-navy">TracePilot</div>
              <div className="hidden text-[11px] text-slate-500 sm:block">Evidence-Backed Incident Investigation</div>
            </div>
          </div>

          <nav aria-label="Landing sections" className="hidden items-center gap-6 text-sm text-slate-600 lg:flex">
            <a href="#how-it-works" className="hover:text-navy transition-colors">How it works</a>
            <a href="#features" className="hover:text-navy transition-colors">Features</a>
            <a href="#evaluation" className="hover:text-navy transition-colors">Evaluation</a>
            <a href="#architecture" className="hover:text-navy transition-colors">Architecture</a>
            <a href="#privacy" className="hover:text-navy transition-colors">Privacy</a>
          </nav>

          <div className="flex items-center gap-2">
            <ThemeToggle theme={theme} onToggle={onToggleTheme} compact />
            <button
              type="button"
              onClick={onOpenLogin}
              className="hidden rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs font-semibold text-navy hover:bg-slate-50 sm:inline-flex"
            >
              Sign In
            </button>
            <button
              type="button"
              onClick={onOpenWorkspace}
              className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-semibold text-navy hover:bg-slate-50"
            >
              Open Workspace
            </button>
          </div>
        </div>
      </header>

      {/* Hero + Interactive INC-042 Preview */}
      <section className="mx-auto max-w-7xl px-4 py-12 sm:px-6 lg:px-8 lg:py-20">
        <div className="grid grid-cols-1 items-start gap-10 lg:grid-cols-12 lg:gap-12">
          <div className="space-y-6 lg:col-span-6">
            <h1 className="text-3xl font-bold leading-[1.12] tracking-[-0.025em] text-navy sm:text-5xl">
              Investigate application incidents with AI and evidence.
            </h1>
            <p className="max-w-xl text-base leading-relaxed text-slate-600 sm:text-lg">
              Analyze application logs and network captures, detect anomalies, identify root causes and generate evidence-backed incident reports.
            </p>

            <div className="flex flex-wrap items-center gap-3 pt-1">
              <button
                type="button"
                disabled={launchingDemo}
                onClick={onTryLiveDemo}
                className="inline-flex items-center gap-2 rounded-xl bg-cobalt px-5 py-3 text-sm font-semibold text-white shadow-sm transition-colors hover:bg-cobalt-hover disabled:opacity-60"
              >
                <Play className="h-4 w-4 fill-current" />
                {launchingDemo ? 'Launching…' : 'Launch TracePilot'}
              </button>
              <button
                type="button"
                onClick={onOpenWorkspace}
                className="inline-flex items-center gap-2 rounded-xl border border-slate-300 bg-white px-5 py-3 text-sm font-semibold text-navy transition-colors hover:bg-slate-50"
              >
                Open Workspace
                <ArrowRight className="h-4 w-4" />
              </button>
            </div>

            <div className="flex flex-wrap gap-x-6 gap-y-2 pt-2 text-xs text-slate-600">
              <span className="inline-flex items-center gap-1.5">
                <CheckCircle2 className="h-3.5 w-3.5 text-emerald-600" />
                No API key required · Sample-only guest access · Daily AI limits apply
              </span>
              <span className="inline-flex items-center gap-1.5">
                <Lock className="h-3.5 w-3.5 text-teal-600" />
                Private uploads stay local
              </span>
              <span className="inline-flex items-center gap-1.5">
                <ShieldCheck className="h-3.5 w-3.5 text-cobalt" />
                Deterministic rules-first verification
              </span>
            </div>
          </div>

          {/* Interactive Investigation Preview */}
          <div className="lg:col-span-6">
            <div className="overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-elevated">
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 bg-slate-50 px-4 py-3">
                <div className="flex items-center gap-2">
                  <span className="font-mono text-xs font-semibold text-cobalt">INC-042</span>
                  <span className="text-xs text-slate-500">support-bot</span>
                </div>
                <span className="rounded border border-amber-200 bg-amber-50 px-2 py-0.5 text-[11px] font-medium text-amber-800">
                  Synthetic preview
                </span>
              </div>

              <div className="flex flex-wrap gap-1 border-b border-slate-200 bg-white px-3 py-2">
                {PREVIEW_TABS.map((t) => (
                  <button
                    key={t.id}
                    type="button"
                    onClick={() => setPreviewTab(t.id)}
                    className={`rounded-md px-2.5 py-1.5 text-xs font-medium transition-colors ${
                      previewTab === t.id
                        ? 'bg-cobalt-soft text-cobalt'
                        : 'text-slate-600 hover:bg-slate-50 hover:text-navy'
                    }`}
                  >
                    {t.label}
                  </button>
                ))}
              </div>

              <div className="min-h-[250px] p-5 text-xs">
                {previewTab === 'logs' && (
                  <div className="space-y-2.5">
                    <div className="text-slate-600">
                      Bounded UTF-8 JSONL parser deduplicates attempts, drops invalid lines, and redacts sensitive fields before storage.
                    </div>
                    <pre className="overflow-x-auto rounded-lg border border-slate-200 bg-slate-50 p-3 font-mono text-[11px] leading-relaxed text-navy">
{`{"ts":"2026-12-28T10:01:25Z","service":"support-bot",
 "attempt_id":"a-058","status":429,"latency_ms":182,
 "retry_after_s":30,"peer":"api.example"}`}
                    </pre>
                    <div className="grid grid-cols-3 gap-2 font-mono text-[11px]">
                      <div className="rounded border border-slate-200 bg-slate-50 p-2">
                        <div className="text-slate-500">Accepted</div>
                        <div className="font-semibold text-navy tabular-nums">200 rows</div>
                      </div>
                      <div className="rounded border border-slate-200 bg-slate-50 p-2">
                        <div className="text-slate-500">PCAP</div>
                        <div className="font-semibold text-navy tabular-nums">4 pkts</div>
                      </div>
                      <div className="rounded border border-slate-200 bg-slate-50 p-2">
                        <div className="text-slate-500">Window</div>
                        <div className="font-semibold text-navy">10:00–10:05Z</div>
                      </div>
                    </div>
                  </div>
                )}

                {previewTab === 'classify' && (
                  <div className="space-y-4">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div>
                        <div className="text-slate-500">Deterministic classification</div>
                        <div className="mt-0.5 text-lg font-bold text-navy">Rate Limiting (HTTP 429)</div>
                      </div>
                      <span className="rounded-full border border-rose-200 bg-rose-50 px-2.5 py-1 text-[11px] font-semibold text-rose-700">
                        75.0% failure rate
                      </span>
                    </div>
                    <div className="grid grid-cols-3 gap-2.5 tabular-nums">
                      <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
                        <div className="text-slate-500">Attempts</div>
                        <div className="mt-1 font-mono text-lg font-bold text-navy">200</div>
                      </div>
                      <div className="rounded-lg border border-rose-200 bg-rose-50 p-3">
                        <div className="text-rose-700">Failures</div>
                        <div className="mt-1 font-mono text-lg font-bold text-rose-700">150</div>
                      </div>
                      <div className="rounded-lg border border-emerald-200 bg-emerald-50 p-3">
                        <div className="text-emerald-700">Successes</div>
                        <div className="mt-1 font-mono text-lg font-bold text-emerald-700">50</div>
                      </div>
                    </div>
                    <div className="rounded-lg border border-slate-200 bg-slate-50 p-3 font-mono text-[11px] text-slate-600">
                      10:00 (0/40) → 10:01 (36/40) → 10:02 (40/40) → 10:03 (40/40) → 10:04 (34/40)
                    </div>
                  </div>
                )}

                {previewTab === 'anomaly' && (
                  <div className="space-y-3">
                    <div className="flex items-center justify-between">
                      <span className="font-semibold text-navy">Isolation Forest (iforest-v1.2.0)</span>
                      <span className="rounded-full border border-rose-200 bg-rose-50 px-2.5 py-0.5 text-[11px] font-semibold text-rose-700">
                        Peak Severity: Critical
                      </span>
                    </div>
                    <p className="text-slate-600 leading-relaxed">
                      Calibrated on separate healthy baselines with a domain-pattern validation gate to prevent ungrounded false alarms on noisy healthy traffic.
                    </p>
                    <div className="grid grid-cols-2 gap-2.5 font-mono text-[11px]">
                      <div className="rounded border border-slate-200 bg-slate-50 p-2.5">
                        <div className="text-slate-500">Decision threshold</div>
                        <div className="mt-0.5 font-semibold text-navy">-0.036393</div>
                      </div>
                      <div className="rounded border border-slate-200 bg-slate-50 p-2.5">
                        <div className="text-slate-500">Independent FPR</div>
                        <div className="mt-0.5 font-semibold text-emerald-700">0.00% (0 / 60)</div>
                      </div>
                    </div>
                  </div>
                )}

                {previewTab === 'evidence' && (
                  <div className="space-y-2">
                    {[
                      { ref: 'E01', title: 'Aggregate Window Summary', desc: '150 of 200 unique attempts failed with HTTP 429 (75.0%).' },
                      { ref: 'E02', title: 'Line 58 · attempt a-058', desc: '10:01:25Z HTTP 429, latency 182 ms, retry_after_s=30.' },
                      { ref: 'E03', title: 'PCAP Handshake Context', desc: 'TCP SYN/SYN-ACK/ACK observed 1 s before a-058; encrypted status not inferred.' },
                    ].map((ev) => (
                      <div key={ev.ref} className="rounded-lg border border-slate-200 bg-slate-50 p-3">
                        <div className="flex items-center gap-2">
                          <span className="rounded border border-cobalt/30 bg-cobalt-soft px-1.5 py-0.5 font-mono text-[10px] font-semibold text-cobalt">
                            {ev.ref}
                          </span>
                          <span className="font-semibold text-navy">{ev.title}</span>
                        </div>
                        <p className="mt-1 text-slate-600">{ev.desc}</p>
                      </div>
                    ))}
                  </div>
                )}

                {previewTab === 'verify' && (
                  <div className="space-y-3">
                    <div className="flex items-center gap-2 text-emerald-700 font-semibold">
                      <CheckCircle2 className="h-4 w-4" />
                      Evidence verification gate passed
                    </div>
                    <p className="text-slate-600 leading-relaxed">
                      Every LLM claim is validated against allowed evidence IDs (`E01`–`E03`), versioned runbook citations (`R01:v1:s2`), and fixed action codes before publication. Invalid outputs automatically fall back to the verified rules-only report.
                    </p>
                    <div className="flex flex-wrap gap-2 font-mono text-[11px]">
                      <span className="rounded border border-teal-200 bg-teal-50 px-2 py-0.5 text-teal-800">R01:v1:s2</span>
                      <span className="rounded border border-blue-200 bg-blue-50 px-2 py-0.5 text-blue-800">CHECK_QUOTA</span>
                      <span className="rounded border border-slate-200 bg-slate-50 px-2 py-0.5 text-slate-700">PDF export ready</span>
                    </div>
                  </div>
                )}
              </div>
            </div>
          </div>
        </div>
      </section>

      {/* How It Works */}
      <section id="how-it-works" className="border-t border-slate-200 bg-white py-16">
        <div className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8">
          <div className="max-w-2xl">
            <h2 className="text-2xl font-bold tracking-tight text-navy">How TracePilot works</h2>
            <p className="mt-2 text-sm text-slate-600">
              A sequential, reproducible investigation pipeline backed by transactional worker queues and immutable evidence records.
            </p>
          </div>
          <div className="mt-8 grid grid-cols-1 gap-5 sm:grid-cols-2 lg:grid-cols-4">
            {[
              { step: '1', title: 'Ingest & redact', desc: 'Parse UTF-8 JSONL logs and optional classic PCAP metadata while scrubbing credentials and deduplicating attempts.' },
              { step: '2', title: 'Classify & detect', desc: 'Apply deterministic rules for exact failure counts, then score minute windows with Isolation Forest (iforest-v1.2.0).' },
              { step: '3', title: 'Retrieve runbooks', desc: 'Search versioned troubleshooting runbooks (R01–R08) in ChromaDB using local embeddings for grounded context.' },
              { step: '4', title: 'Verify & report', desc: 'Run the 9-node LangGraph workflow, validate every citation, persist the case in MySQL, and export a PDF report.' },
            ].map((item) => (
              <div key={item.step} className="rounded-xl border border-slate-200 bg-slate-50 p-5">
                <div className="flex h-7 w-7 items-center justify-center rounded-full bg-cobalt-soft font-mono text-xs font-bold text-cobalt">
                  {item.step}
                </div>
                <h3 className="mt-3 text-sm font-semibold text-navy">{item.title}</h3>
                <p className="mt-1.5 text-xs leading-relaxed text-slate-600">{item.desc}</p>
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* Core Features */}
      <section id="features" className="py-16">
        <div className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8">
          <div className="max-w-2xl">
            <h2 className="text-2xl font-bold tracking-tight text-navy">Built for real incident workflows</h2>
            <p className="mt-2 text-sm text-slate-600">
              Every diagnostic number is calculated in Python before an AI model writes a single sentence.
            </p>
          </div>
          <div className="mt-8 grid grid-cols-1 gap-5 md:grid-cols-2 lg:grid-cols-3">
            {[
              { icon: <FileSearch className="h-4.5 w-4.5 text-cobalt" />, title: 'Deterministic root-cause rules', desc: 'Handles 8 canonical failure classes, healthy controls, and inconclusive abstentions when signals are mixed.' },
              { icon: <Network className="h-4.5 w-4.5 text-cobalt" />, title: 'Offline PCAP metadata analysis', desc: 'Inspects classic .pcap TCP handshakes, resets, and DNS NXDOMAIN events without storing payloads or guessing encrypted HTTP status.' },
              { icon: <Cpu className="h-4.5 w-4.5 text-cobalt" />, title: 'Hybrid Ollama + Groq routing', desc: 'Run local Ollama for private uploads, Groq for fast synthetic samples, Auto fallback, or Compare Both side-by-side.' },
              { icon: <Sparkles className="h-4.5 w-4.5 text-cobalt" />, title: 'Anomaly detection with severity', desc: 'Isolation Forest scored on separate healthy baselines with Low, Medium, High, and Critical transparent severity rules.' },
              { icon: <Database className="h-4.5 w-4.5 text-cobalt" />, title: 'Grounded RAG & incident chatbot', desc: 'Ask follow-up questions with persisted history, ChromaDB citations, prompt-injection fences, and clickable evidence refs.' },
              { icon: <FileText className="h-4.5 w-4.5 text-cobalt" />, title: 'Downloadable PDF reports', desc: 'Generate structured reports containing timeline charts, anomaly summaries, verified explanations, and explicit limitations.' },
            ].map((f) => (
              <div key={f.title} className="rounded-xl border border-slate-200 bg-white p-5 shadow-card">
                <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-cobalt-soft">
                  {f.icon}
                </div>
                <h3 className="mt-3 text-sm font-semibold text-navy">{f.title}</h3>
                <p className="mt-1.5 text-xs leading-relaxed text-slate-600">{f.desc}</p>
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* Verified Evaluation Results */}
      <section id="evaluation" className="border-t border-slate-200 bg-white py-16">
        <div className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8">
          <div className="max-w-3xl">
            <h2 className="text-2xl font-bold tracking-tight text-navy">Verified evaluation results</h2>
            <p className="mt-2 text-sm text-slate-600">
              All metrics below are measured directly from reproducible local test suites and synthetic datasets — no fabricated production statistics or testimonials.
            </p>
          </div>
          <div className="mt-8 overflow-x-auto rounded-xl border border-slate-200">
            <table className="w-full min-w-[640px] text-left text-xs">
              <thead className="bg-slate-50 text-slate-600">
                <tr className="border-b border-slate-200">
                  <th className="px-4 py-3 font-semibold">Evaluation</th>
                  <th className="px-4 py-3 font-semibold">Dataset / Scope</th>
                  <th className="px-4 py-3 font-semibold">Measured Result</th>
                  <th className="px-4 py-3 font-semibold">Caveat / Note</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 bg-white">
                <tr>
                  <td className="px-4 py-3 font-medium text-navy">Deterministic classification</td>
                  <td className="px-4 py-3 text-slate-600">100 synthetic incidents (10 categories)</td>
                  <td className="px-4 py-3 font-mono font-semibold text-emerald-700">100.0% accuracy · 280/280 citations</td>
                  <td className="px-4 py-3 text-slate-600">Rules-only mode; labels isolated</td>
                </tr>
                <tr>
                  <td className="px-4 py-3 font-medium text-navy">ML anomaly (iforest-v1.2.0)</td>
                  <td className="px-4 py-3 text-slate-600">270 independent synthetic windows (seed 91827364)</td>
                  <td className="px-4 py-3 font-mono font-semibold text-emerald-700">95.19% acc · 0.9681 F1 · 0.00% FPR</td>
                  <td className="px-4 py-3 text-slate-600">DNS failures 20/30 (66.7%); synthetic only</td>
                </tr>
                <tr>
                  <td className="px-4 py-3 font-medium text-navy">Automated tests &amp; coverage</td>
                  <td className="px-4 py-3 text-slate-600">Unit + integration + router tests</td>
                  <td className="px-4 py-3 font-mono font-semibold text-navy">89/89 pass · 92% coverage</td>
                  <td className="px-4 py-3 text-slate-600">Excludes __init__, seed, worker main loop</td>
                </tr>
                <tr>
                  <td className="px-4 py-3 font-medium text-navy">Ollama warm direct inference</td>
                  <td className="px-4 py-3 text-slate-600">llama3.2 direct /api/generate (n=4 warm)</td>
                  <td className="px-4 py-3 font-mono font-semibold text-navy">p50 15.86 s · p95 20.36 s</td>
                  <td className="px-4 py-3 text-slate-600">Cold n=1: 27.01 s; Compare Both p95 pending</td>
                </tr>
              </tbody>
            </table>
          </div>
        </div>
      </section>

      {/* Architecture Overview & Stack */}
      <section id="architecture" className="py-16">
        <div className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8">
          <div className="grid grid-cols-1 gap-10 lg:grid-cols-12">
            <div className="lg:col-span-7 space-y-4">
              <h2 className="text-2xl font-bold tracking-tight text-navy">Architecture overview</h2>
              <p className="text-sm text-slate-600">
                Separated frontend, REST API, transactional worker daemon, relational storage, vector store, and local-first AI runtime orchestrated via Docker Compose.
              </p>
              <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 text-xs">
                {[
                  { title: 'Frontend', detail: 'React 19, Vite, TypeScript, Tailwind CSS, Recharts' },
                  { title: 'API Service', detail: 'FastAPI, Pydantic, Argon2id, JWT (iss/aud/exp), Rate Limiter' },
                  { title: 'Database', detail: 'MySQL 8.4 + Alembic (SQLite standalone supported)' },
                  { title: 'Worker & AI', detail: 'Python daemon, 9-node LangGraph, 15s lease & heartbeat' },
                  { title: 'RAG & ML', detail: 'ChromaDB (R01–R08), Scikit-learn Isolation Forest' },
                  { title: 'Providers', detail: 'Local Ollama (private) · Groq API (synthetic samples only)' },
                ].map((box) => (
                  <div key={box.title} className="rounded-xl border border-slate-200 bg-white p-4 shadow-card">
                    <div className="font-semibold text-cobalt">{box.title}</div>
                    <div className="mt-1 leading-relaxed text-slate-600">{box.detail}</div>
                  </div>
                ))}
              </div>
            </div>

            <div id="privacy" className="lg:col-span-5">
              <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-card space-y-4">
                <div className="flex items-center gap-2 text-navy font-semibold">
                  <Lock className="h-4.5 w-4.5 text-teal-600" />
                  Privacy &amp; security boundaries
                </div>
                <ul className="space-y-2.5 text-xs leading-relaxed text-slate-600">
                  <li className="flex gap-2">
                    <CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0 text-teal-600" />
                    <span><strong>Private uploads stay local:</strong> triple-enforced routing blocks private logs, PCAP summaries, retries, and chat from Groq.</span>
                  </li>
                  <li className="flex gap-2">
                    <CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0 text-teal-600" />
                    <span><strong>Guest access isolation:</strong> guest sessions are sample-only, blocked from private uploads, other users&apos; cases, registration, and admin health metrics.</span>
                  </li>
                  <li className="flex gap-2">
                    <CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0 text-teal-600" />
                    <span><strong>Prompt-injection &amp; secret defense:</strong> untrusted logs and runbooks are fenced inside XML delimiters, credentials are scrubbed from JSON logs, and keys never reach the browser.</span>
                  </li>
                </ul>
                <button
                  type="button"
                  onClick={onTryLiveDemo}
                  className="inline-flex w-full items-center justify-center gap-2 rounded-xl bg-cobalt px-4 py-2.5 text-sm font-semibold text-white hover:bg-cobalt-hover"
                >
                  <Play className="h-4 w-4 fill-current" />
                  Launch Investigation Workspace
                </button>
              </div>
            </div>
          </div>
        </div>
      </section>

      {/* Footer */}
      <footer className="border-t border-slate-200 bg-white py-8">
        <div className="mx-auto flex max-w-7xl flex-col items-start justify-between gap-4 px-4 text-xs text-slate-500 sm:flex-row sm:items-center sm:px-6 lg:px-8">
          <div className="flex items-center gap-2">
            <ShieldCheck className="h-4 w-4 text-cobalt" />
            <span className="font-semibold text-navy">TracePilot</span>
            <span>· Local-first incident investigation platform</span>
          </div>
          <div className="flex flex-wrap items-center gap-4">
            <button type="button" onClick={onOpenWorkspace} className="hover:text-navy">Workspace</button>
            <button type="button" onClick={onTryLiveDemo} className="hover:text-navy">Launch TracePilot</button>
            <button type="button" onClick={onOpenLogin} className="hover:text-navy">Sign In</button>
            <span>Sample-only guest access · Daily AI limits apply</span>
          </div>
        </div>
      </footer>
    </div>
  );
};
