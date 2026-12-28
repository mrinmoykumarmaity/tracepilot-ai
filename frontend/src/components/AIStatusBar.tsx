import React from 'react';
import { Cpu, Database, RefreshCw, Zap } from 'lucide-react';
import type { AIStatusResponse } from '../types';

interface AIStatusBarProps {
  status: AIStatusResponse | null;
  loading: boolean;
  onRefresh: () => void;
}

export const AIStatusBar: React.FC<AIStatusBarProps> = ({ status, loading, onRefresh }) => {
  if (!status) {
    return (
      <div className="flex items-center justify-between rounded-xl border border-slate-200 bg-white px-4 py-2.5 text-xs text-slate-500 shadow-card">
        <span>Checking hybrid AI provider connectivity…</span>
        <button
          type="button"
          onClick={onRefresh}
          aria-label="Refresh AI provider status"
          className="rounded p-1 hover:bg-slate-100"
        >
          <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} />
        </button>
      </div>
    );
  }

  return (
    <section
      aria-label="Hybrid AI provider status"
      className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-200 bg-white px-4 py-2.5 text-xs shadow-card"
    >
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
        {/* Ollama */}
        <div className="flex items-center gap-1.5">
          <span
            className={`h-2 w-2 rounded-full ${
              status.ollama.reachable && status.ollama.model_available
                ? 'bg-teal-600'
                : status.ollama.reachable
                ? 'bg-amber-500'
                : 'bg-rose-500'
            }`}
          />
          <Cpu className="h-3.5 w-3.5 text-slate-500" />
          <span className="font-semibold text-navy">Ollama</span>
          <span className="font-mono text-[11px] text-slate-600">
            {status.ollama.configured_model}
          </span>
          {status.ollama.reachable ? (
            <span className="rounded bg-teal-50 px-1.5 py-0.5 font-mono text-[10px] font-medium text-teal-800">
              {status.ollama.latency_ms !== null ? `${status.ollama.latency_ms}ms` : 'ready'}
            </span>
          ) : (
            <span className="rounded bg-rose-50 px-1.5 py-0.5 text-[10px] font-medium text-rose-700">
              offline
            </span>
          )}
        </div>

        <span className="hidden h-4 w-px bg-slate-200 sm:inline-block" />

        {/* Groq */}
        <div className="flex items-center gap-1.5">
          <span
            className={`h-2 w-2 rounded-full ${
              status.groq.reachable
                ? 'bg-teal-600'
                : status.groq.configured
                ? 'bg-amber-500'
                : 'bg-slate-400'
            }`}
          />
          <Zap className="h-3.5 w-3.5 text-slate-500" />
          <span className="font-semibold text-navy">Groq</span>
          <span className="font-mono text-[11px] text-slate-600">
            {status.groq.configured_model}
          </span>
          <span className="rounded border border-amber-200 bg-amber-50 px-1.5 py-0.5 text-[10px] font-medium text-amber-800">
            synthetic only
          </span>
          {status.groq.reachable ? (
            <span className="rounded bg-teal-50 px-1.5 py-0.5 font-mono text-[10px] font-medium text-teal-800">
              {status.groq.latency_ms !== null ? `${status.groq.latency_ms}ms` : 'ready'}
            </span>
          ) : (
            <span className="rounded bg-slate-100 px-1.5 py-0.5 text-[10px] font-medium text-slate-600">
              {status.groq.error || 'off'}
            </span>
          )}
        </div>

        <span className="hidden h-4 w-px bg-slate-200 sm:inline-block" />

        {/* ChromaDB RAG */}
        <div className="flex items-center gap-1.5">
          <span
            className={`h-2 w-2 rounded-full ${
              status.rag.ready ? 'bg-cobalt' : 'bg-amber-500'
            }`}
          />
          <Database className="h-3.5 w-3.5 text-slate-500" />
          <span className="font-semibold text-navy">ChromaDB RAG</span>
          <span className="font-mono text-[11px] text-slate-600">
            {status.rag.ready
              ? `${status.rag.chunk_count} chunks · ${status.rag.embedding_backend}`
              : status.rag.reason || 'exact-class fallback'}
          </span>
        </div>
      </div>

      <button
        type="button"
        onClick={onRefresh}
        disabled={loading}
        aria-label="Refresh AI provider status"
        className="inline-flex items-center gap-1 rounded-md border border-slate-200 bg-slate-50 px-2 py-1 text-[11px] font-medium text-slate-700 hover:bg-slate-100"
      >
        <RefreshCw className={`h-3 w-3 ${loading ? 'animate-spin' : ''}`} />
        Refresh
      </button>
    </section>
  );
};
