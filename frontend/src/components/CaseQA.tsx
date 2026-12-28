import React, { useEffect, useState } from 'react';
import { MessageSquare, Send, AlertCircle, Loader2, Clock, Hash, Copy, Check } from 'lucide-react';
import { askCaseQuestion, fetchCaseMessages } from '../api';
import type { AIProviderChoice, QuestionResponse } from '../types';
import { ProviderSelect } from './ProviderSelect';

interface CaseQAProps {
  token: string;
  caseId: string;
  isSample: boolean;
  onSelectEvidenceRef: (ref: string) => void;
}

/** Pure React XSS-safe Markdown subset renderer (supports **bold**, `code`, bullet lists, newlines). */
function renderInlineMarkdown(text: string): React.ReactNode[] {
  const parts = text.split(/(\*\*[^*]+\*\*|`[^`]+`)/g);
  return parts.map((part, i) => {
    if (part.startsWith('**') && part.endsWith('**') && part.length > 4) {
      return (
        <strong key={i} className="font-semibold text-navy">
          {part.slice(2, -2)}
        </strong>
      );
    }
    if (part.startsWith('`') && part.endsWith('`') && part.length > 2) {
      return (
        <code
          key={i}
          className="rounded bg-slate-100 px-1 py-0.5 font-mono text-[11px] text-cobalt"
        >
          {part.slice(1, -1)}
        </code>
      );
    }
    return <React.Fragment key={i}>{part}</React.Fragment>;
  });
}

function SafeMarkdown({ content }: { content: string }) {
  const lines = content.split(/\r?\n/);
  const blocks: React.ReactNode[] = [];
  let listItems: string[] = [];

  const flushList = (keyBase: number) => {
    if (listItems.length > 0) {
      blocks.push(
        <ul key={`ul-${keyBase}`} className="list-disc space-y-1 pl-4 text-xs leading-relaxed text-slate-700">
          {listItems.map((item, idx) => (
            <li key={idx}>{renderInlineMarkdown(item)}</li>
          ))}
        </ul>
      );
      listItems = [];
    }
  };

  lines.forEach((raw, idx) => {
    const trimmed = raw.trim();
    if (/^[-*]\s+/.test(trimmed)) {
      listItems.push(trimmed.replace(/^[-*]\s+/, ''));
    } else {
      flushList(idx);
      if (trimmed.length > 0) {
        blocks.push(
          <p key={`p-${idx}`} className="text-xs leading-relaxed text-slate-700">
            {renderInlineMarkdown(trimmed)}
          </p>
        );
      }
    }
  });
  flushList(lines.length);

  return <div className="space-y-1.5">{blocks}</div>;
}

export const CaseQA: React.FC<CaseQAProps> = ({
  token,
  caseId,
  isSample,
  onSelectEvidenceRef,
}) => {
  const [question, setQuestion] = useState('');
  const [provider, setProvider] = useState<AIProviderChoice>(isSample ? 'auto' : 'ollama');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [copiedIdx, setCopiedIdx] = useState<number | null>(null);
  const [history, setHistory] = useState<{ q: string; res: QuestionResponse }[]>([]);

  useEffect(() => {
    let cancelled = false;
    setHistory([]);
    fetchCaseMessages(token, caseId)
      .then((data) => {
        if (cancelled) return;
        const pairs: { q: string; res: QuestionResponse }[] = [];
        let pendingQ: string | null = null;
        for (const msg of data.messages) {
          if (msg.role === 'user') {
            pendingQ = msg.content;
          } else if (msg.role === 'assistant' && pendingQ !== null) {
            pairs.push({
              q: pendingQ,
              res: {
                case_id: caseId,
                answer: msg.content,
                in_scope: msg.in_scope,
                scope_warning: msg.scope_warning || null,
                cited_evidence_ids: msg.cited_evidence_ids || [],
                cited_guide_refs: msg.cited_guide_refs || [],
                mode: msg.mode || 'rules_only',
                provider: msg.provider || 'rules_only',
                model: msg.model || null,
                latency_ms: msg.latency_ms ?? null,
                usage: msg.usage || null,
                fallback_reason: msg.fallback_reason || null,
                rag_source: msg.rag_source || null,
                variants: msg.variants || [],
              },
            });
            pendingQ = null;
          }
        }
        setHistory(pairs);
      })
      .catch(() => {
        // Fresh case or empty history
      });
    return () => {
      cancelled = true;
    };
  }, [token, caseId]);

  const suggestions = [
    'What caused this incident?',
    'Which evidence supports the root cause?',
    'What should I investigate next?',
    'Were network problems involved?',
    'How can I prevent this incident?',
  ];

  const handleAsk = async (text: string) => {
    const trimmed = text.trim();
    if (!trimmed) return;
    setLoading(true);
    setError(null);
    try {
      const chatHistory = history.slice(-4).flatMap((h) => [
        { role: 'user' as const, content: h.q },
        { role: 'assistant' as const, content: h.res.answer },
      ]);
      const res = await askCaseQuestion(token, caseId, trimmed, provider, chatHistory);
      setHistory((prev) => [...prev, { q: trimmed, res }]);
      setQuestion('');
    } catch (err) {
      setError((err as { message?: string }).message || 'Unable to answer question.');
    } finally {
      setLoading(false);
    }
  };

  const handleCopy = async (text: string, idx: number) => {
    try {
      await navigator.clipboard.writeText(text);
      setCopiedIdx(idx);
      window.setTimeout(() => setCopiedIdx(null), 1500);
    } catch {
      // clipboard unavailable
    }
  };

  return (
    <section className="rounded-xl border border-slate-200 bg-white p-4 shadow-card">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <MessageSquare className="h-4 w-4 text-cobalt" />
          <h3 className="text-sm font-semibold text-navy">Incident AI Chatbot</h3>
        </div>
        <ProviderSelect
          id="qa-provider-select"
          value={provider}
          onChange={setProvider}
          privateOnly={!isSample}
          disabled={loading}
          compact
        />
      </div>
      <p className="mt-1 text-xs text-slate-500">
        Grounded in this case&apos;s evidence and ChromaDB runbooks.{' '}
        {!isSample && <span className="font-medium text-teal-800">Private case — Ollama local only.</span>}
      </p>

      <div className="mt-3 flex flex-wrap gap-1.5">
        {suggestions.map((s) => (
          <button
            key={s}
            type="button"
            onClick={() => handleAsk(s)}
            disabled={loading}
            className="rounded-full border border-slate-200 bg-slate-50 px-2.5 py-1 text-xs text-slate-700 transition-colors hover:border-cobalt/40 hover:bg-cobalt-soft hover:text-cobalt disabled:opacity-50"
          >
            {s}
          </button>
        ))}
      </div>

      <form
        onSubmit={(e) => {
          e.preventDefault();
          handleAsk(question);
        }}
        className="mt-3 flex gap-2"
      >
        <input
          type="text"
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
          placeholder="Ask about root cause, evidence, PCAP, or next steps…"
          aria-label="Ask a follow-up question about this incident"
          className="flex-1 rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-navy placeholder:text-slate-400 focus:border-cobalt"
        />
        <button
          type="submit"
          disabled={loading || question.trim().length < 3}
          aria-label="Submit question"
          className="inline-flex items-center gap-1.5 rounded-lg bg-cobalt px-3.5 py-2 text-sm font-medium text-white hover:bg-cobalt-hover disabled:opacity-50"
        >
          {loading ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Send className="h-3.5 w-3.5" />}
          Ask
        </button>
      </form>

      {error && (
        <div role="alert" className="mt-2.5 flex items-center gap-1.5 text-xs text-rose-700">
          <AlertCircle className="h-3.5 w-3.5" />
          {error}
        </div>
      )}

      {history.length > 0 && (
        <div className="mt-4 max-h-[420px] space-y-3 overflow-y-auto border-t border-slate-100 pt-3">
          {history.map((entry, idx) => (
            <div key={idx} className="space-y-2 rounded-lg border border-slate-100 bg-slate-50/80 p-3">
              <div className="flex items-start justify-between gap-2">
                <div className="text-xs font-semibold text-navy">{entry.q}</div>
                <button
                  type="button"
                  onClick={() => handleCopy(entry.res.answer, idx)}
                  aria-label="Copy response"
                  className="inline-flex shrink-0 items-center gap-1 rounded border border-slate-200 bg-white px-1.5 py-0.5 text-[10px] font-medium text-slate-600 hover:text-navy"
                >
                  {copiedIdx === idx ? (
                    <>
                      <Check className="h-2.5 w-2.5 text-emerald-600" />
                      Copied
                    </>
                  ) : (
                    <>
                      <Copy className="h-2.5 w-2.5" />
                      Copy
                    </>
                  )}
                </button>
              </div>

              {entry.res.scope_warning && (
                <div className="rounded border border-amber-200 bg-amber-50 px-2 py-1 text-xs font-medium text-amber-800">
                  {entry.res.scope_warning}
                </div>
              )}

              {entry.res.fallback_reason && (
                <div className="text-[11px] font-mono text-amber-800">
                  Fallback: {entry.res.fallback_reason}
                </div>
              )}

              {entry.res.variants && entry.res.variants.length > 1 ? (
                <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                  {entry.res.variants.map((v) => (
                    <div key={v.provider} className="space-y-1.5 rounded-md border border-slate-200 bg-white p-2.5">
                      <div className="flex flex-wrap items-center justify-between gap-1 text-[10px]">
                        <span className="font-mono font-semibold uppercase text-cobalt">
                          {v.provider} · {v.model || 'n/a'}
                        </span>
                        {v.latency_ms !== null && (
                          <span className="font-mono text-slate-500">{v.latency_ms.toFixed(0)}ms</span>
                        )}
                      </div>
                      {v.answer ? (
                        <SafeMarkdown content={v.answer} />
                      ) : (
                        <p className="text-xs italic text-rose-700">{v.fallback_reason || 'Unavailable'}</p>
                      )}
                      {v.usage?.total_tokens !== null && v.usage?.total_tokens !== undefined && (
                        <div className="font-mono text-[10px] text-slate-500">
                          {v.usage.total_tokens} tokens ({v.usage.prompt_tokens ?? 0} in / {v.usage.completion_tokens ?? 0} out)
                        </div>
                      )}
                    </div>
                  ))}
                </div>
              ) : (
                <SafeMarkdown content={entry.res.answer} />
              )}

              <div className="flex flex-wrap items-center gap-1.5 pt-0.5">
                <span className="rounded border border-slate-200 bg-white px-1.5 py-0.5 font-mono text-[10px] font-medium text-slate-700">
                  {entry.res.provider}{entry.res.model ? `:${entry.res.model}` : ''}
                </span>
                {entry.res.rag_source && (
                  <span className="rounded border border-blue-200 bg-blue-50 px-1.5 py-0.5 font-mono text-[10px] text-blue-800">
                    rag:{entry.res.rag_source}
                  </span>
                )}
                {entry.res.latency_ms !== null && (
                  <span className="inline-flex items-center gap-0.5 font-mono text-[10px] text-slate-500">
                    <Clock className="h-2.5 w-2.5" />
                    {entry.res.latency_ms.toFixed(0)}ms
                  </span>
                )}
                {entry.res.usage?.total_tokens !== null && entry.res.usage?.total_tokens !== undefined && (
                  <span className="inline-flex items-center gap-0.5 font-mono text-[10px] text-slate-500">
                    <Hash className="h-2.5 w-2.5" />
                    {entry.res.usage.total_tokens} tok
                  </span>
                )}
                {entry.res.cited_evidence_ids.map((eid) => (
                  <button
                    key={eid}
                    type="button"
                    onClick={() => onSelectEvidenceRef(eid)}
                    className="rounded border border-cobalt/30 bg-white px-2 py-0.5 font-mono text-[10px] font-semibold text-cobalt hover:bg-cobalt-soft"
                  >
                    {eid}
                  </button>
                ))}
                {entry.res.cited_guide_refs.map((gref) => (
                  <span
                    key={gref}
                    className="rounded border border-teal-200 bg-teal-50 px-2 py-0.5 font-mono text-[10px] font-medium text-teal-800"
                  >
                    {gref}
                  </span>
                ))}
              </div>
            </div>
          ))}
        </div>
      )}
    </section>
  );
};
