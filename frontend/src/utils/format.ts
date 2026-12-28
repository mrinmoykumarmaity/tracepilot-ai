export function formatUtcRange(startIso: string, endIso: string): string {
  const s = startIso.replace('.000Z', 'Z');
  const e = endIso.replace('.000Z', 'Z');
  if (s.slice(0, 10) === e.slice(0, 10)) {
    return `${s.slice(0, 10)} · ${s.slice(11, 16)}–${e.slice(11, 16)} UTC (end excl.)`;
  }
  return `${s} → ${e} UTC (end excl.)`;
}

export function formatUtcTime(iso: string | null): string {
  if (!iso) return '—';
  return iso.replace('T', ' ').replace('.000Z', 'Z').replace('Z', ' UTC');
}

export function formatPercent(value: number | null | undefined): string {
  if (value === null || value === undefined || Number.isNaN(value)) return '—';
  return Number.isInteger(value) ? `${value}%` : `${value.toFixed(1)}%`;
}

export function addOneMinuteIso(minuteIso: string): string {
  const dt = new Date(minuteIso);
  dt.setUTCMinutes(dt.getUTCMinutes() + 1);
  return dt.toISOString().replace('.000Z', 'Z');
}

export function classBadgeStyle(classification: string | null): {
  bg: string;
  text: string;
  border: string;
  label: string;
} {
  switch (classification) {
    case 'healthy':
      return {
        bg: 'bg-teal-50',
        text: 'text-teal-800',
        border: 'border-teal-200',
        label: 'Healthy',
      };
    case 'inconclusive':
      return {
        bg: 'bg-amber-50',
        text: 'text-amber-800',
        border: 'border-amber-200',
        label: 'Inconclusive',
      };
    case 'rate_limit':
    case 'auth_rejected':
    case 'upstream_503':
    case 'request_timeout':
    case 'dns_name_error':
    case 'tcp_refused':
    case 'tls_cert_error':
    case 'db_pool_timeout':
      return {
        bg: 'bg-rose-50',
        text: 'text-rose-800',
        border: 'border-rose-200',
        label: classification,
      };
    default:
      return {
        bg: 'bg-slate-100',
        text: 'text-slate-700',
        border: 'border-slate-200',
        label: classification || 'Pending',
      };
  }
}

export function generateIdempotencyKey(): string {
  return `tp-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`;
}
