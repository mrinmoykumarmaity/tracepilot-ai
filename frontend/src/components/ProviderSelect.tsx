import React from 'react';
import type { AIProviderChoice } from '../types';

interface ProviderSelectProps {
  value: AIProviderChoice;
  onChange: (val: AIProviderChoice) => void;
  privateOnly?: boolean;
  disabled?: boolean;
  id?: string;
  compact?: boolean;
}

export const ProviderSelect: React.FC<ProviderSelectProps> = ({
  value,
  onChange,
  privateOnly = false,
  disabled = false,
  id = 'ai-provider-select',
  compact = false,
}) => {
  return (
    <div className={compact ? 'inline-flex items-center gap-1.5' : 'flex flex-col gap-1'}>
      {!compact && (
        <label htmlFor={id} className="text-[11px] font-semibold uppercase tracking-wide text-slate-500">
          AI Provider
        </label>
      )}
      <select
        id={id}
        value={privateOnly ? 'ollama' : value}
        disabled={disabled || privateOnly}
        onChange={(e) => onChange(e.target.value as AIProviderChoice)}
        className={`rounded-lg border border-slate-300 bg-white font-medium text-navy focus:border-cobalt disabled:bg-slate-100 disabled:text-slate-500 ${
          compact ? 'px-2 py-1 text-xs' : 'px-3 py-2 text-xs'
        }`}
      >
        <option value="auto">Auto (Groq synthetic / Ollama private)</option>
        <option value="ollama">Ollama (Local & Private)</option>
        <option value="groq" disabled={privateOnly}>
          Groq (Fast Synthetic Only)
        </option>
        <option value="compare" disabled={privateOnly}>
          Compare Both (Ollama vs Groq)
        </option>
      </select>
    </div>
  );
};
