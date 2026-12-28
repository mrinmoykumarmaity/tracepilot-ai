import React from 'react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import type { MinuteBucket } from '../types';

interface TimelineChartProps {
  timeline: MinuteBucket[];
  selectedMinute: string | null;
  onSelectMinute: (minuteIso: string | null) => void;
}

export const TimelineChart: React.FC<TimelineChartProps> = ({
  timeline,
  selectedMinute,
  onSelectMinute,
}) => {
  const handleBarClick = (data: unknown) => {
    const entry = data as { minute?: string } | null;
    if (!entry?.minute) return;
    onSelectMinute(selectedMinute === entry.minute ? null : entry.minute);
  };

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-4 text-xs text-slate-600">
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2.5 w-2.5 rounded-sm bg-rose-600" />
            Failed attempts
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2.5 w-2.5 rounded-sm bg-teal-600" />
            Succeeded attempts
          </span>
        </div>
        {selectedMinute && (
          <button
            type="button"
            onClick={() => onSelectMinute(null)}
            className="rounded-md border border-cobalt/30 bg-cobalt-soft px-2.5 py-1 text-xs font-medium text-cobalt hover:bg-blue-100"
          >
            Clear minute filter ({selectedMinute.slice(11, 16)} UTC)
          </button>
        )}
      </div>

      <div className="h-60 w-full">
        <ResponsiveContainer width="100%" height="100%">
          <BarChart
            data={timeline}
            margin={{ top: 8, right: 8, left: -12, bottom: 4 }}
            barCategoryGap="24%"
          >
            <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" vertical={false} />
            <XAxis
              dataKey="label"
              tick={{ fill: '#475569', fontSize: 12, fontFamily: 'JetBrains Mono, monospace' }}
              axisLine={{ stroke: '#CBD5E1' }}
              tickLine={false}
            />
            <YAxis
              allowDecimals={false}
              tick={{ fill: '#475569', fontSize: 12, fontFamily: 'JetBrains Mono, monospace' }}
              axisLine={false}
              tickLine={false}
            />
            <Tooltip
              cursor={{ fill: '#EFF6FF' }}
              contentStyle={{
                borderRadius: 10,
                border: '1px solid #CBD5E1',
                boxShadow: '0 8px 20px rgba(15,23,42,0.08)',
                fontSize: 12,
                fontFamily: 'Inter, sans-serif',
              }}
              labelFormatter={(label) => `${label} UTC`}
              formatter={(value: number, name: string) => [
                `${value} attempts`,
                name === 'failures' ? 'Failed' : 'Succeeded',
              ]}
            />
            <Bar
              dataKey="failures"
              stackId="a"
              name="failures"
              radius={[0, 0, 0, 0]}
              className="cursor-pointer"
              onClick={handleBarClick}
            >
              {timeline.map((bucket) => (
                <Cell
                  key={`f-${bucket.minute}`}
                  fill="#BE123C"
                  fillOpacity={
                    !selectedMinute || selectedMinute === bucket.minute ? 0.92 : 0.35
                  }
                />
              ))}
            </Bar>
            <Bar
              dataKey="successes"
              stackId="a"
              name="successes"
              radius={[4, 4, 0, 0]}
              className="cursor-pointer"
              onClick={handleBarClick}
            >
              {timeline.map((bucket) => (
                <Cell
                  key={`s-${bucket.minute}`}
                  fill="#0F766E"
                  fillOpacity={
                    !selectedMinute || selectedMinute === bucket.minute ? 0.88 : 0.35
                  }
                />
              ))}
            </Bar>
          </BarChart>
        </ResponsiveContainer>
      </div>

      {/* Keyboard-accessible minute selector buttons */}
      <div className="flex flex-wrap gap-1.5" role="group" aria-label="Filter by UTC minute">
        <button
          type="button"
          onClick={() => onSelectMinute(null)}
          className={`rounded-md border px-2.5 py-1 font-mono text-xs transition-colors ${
            selectedMinute === null
              ? 'border-cobalt bg-cobalt text-white'
              : 'border-slate-200 bg-white text-slate-700 hover:bg-slate-50'
          }`}
        >
          All minutes
        </button>
        {timeline.map((b) => {
          const active = selectedMinute === b.minute;
          return (
            <button
              key={b.minute}
              type="button"
              onClick={() => onSelectMinute(active ? null : b.minute)}
              aria-pressed={active}
              className={`rounded-md border px-2.5 py-1 font-mono text-xs transition-colors tabular-nums ${
                active
                  ? 'border-cobalt bg-cobalt text-white'
                  : b.failures > 0
                  ? 'border-rose-200 bg-rose-50/70 text-rose-800 hover:bg-rose-100'
                  : 'border-slate-200 bg-white text-slate-700 hover:bg-slate-50'
              }`}
            >
              {b.label} ({b.failures}/{b.attempts})
            </button>
          );
        })}
      </div>
    </div>
  );
};
