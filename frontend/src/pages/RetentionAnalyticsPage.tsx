import React, { useEffect, useState } from 'react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { FilterBar } from '../components/FilterBar';
import { ChartCard, PageHeader } from '../components/ui';
import { useFilters } from '../hooks/useFilters';
import { apiRequest, buildQuery } from '../services/api';

export const RetentionAnalyticsPage: React.FC = () => {
  const { filters } = useFilters();
  const [data, setData] = useState<any>(null);
  const [windowTab, setWindowTab] = useState<'daily' | 'weekly' | 'monthly'>('monthly');

  useEffect(() => {
    apiRequest(`/analytics/retention${buildQuery({ data_env: filters.data_env })}`)
      .then(setData)
      .catch(() => {});
  }, [filters.data_env]);

  const series =
    windowTab === 'daily'
      ? data?.daily_retention || []
      : windowTab === 'weekly'
      ? data?.weekly_retention || []
      : data?.monthly_retention || [];

  const heatColor = (val: number | null) => {
    if (val === null || val === undefined) return 'bg-slate-50 text-slate-300';
    if (val >= 80) return 'bg-indigo-600 text-white';
    if (val >= 60) return 'bg-indigo-500 text-white';
    if (val >= 40) return 'bg-indigo-300 text-indigo-950';
    if (val >= 20) return 'bg-indigo-100 text-indigo-900';
    return 'bg-rose-100 text-rose-800';
  };

  return (
    <div>
      <PageHeader
        title="Retention Analytics"
        description="Daily, weekly, and monthly retention curves, signup cohort heatmaps, and lifecycle breakdown."
      />
      <FilterBar compact />

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
        <ChartCard
          title="Retention Curve"
          subtitle="Share of eligible customers returning on or after each window"
          className="lg:col-span-2"
          action={
            <div className="flex rounded-lg bg-slate-100 p-0.5 text-xs font-medium">
              {(['daily', 'weekly', 'monthly'] as const).map((t) => (
                <button
                  key={t}
                  onClick={() => setWindowTab(t)}
                  className={`rounded-md px-2.5 py-1 capitalize ${
                    windowTab === t ? 'bg-white text-indigo-700 shadow-sm' : 'text-slate-600'
                  }`}
                >
                  {t}
                </button>
              ))}
            </div>
          }
        >
          <div className="h-64">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={series}>
                <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                <XAxis dataKey="period" tick={{ fontSize: 11 }} />
                <YAxis domain={[0, 100]} tick={{ fontSize: 11 }} unit="%" />
                <Tooltip />
                <Line
                  type="monotone"
                  dataKey="retention_rate"
                  name="Retention %"
                  stroke="#4f46e5"
                  strokeWidth={2.5}
                  dot={{ r: 4 }}
                />
              </LineChart>
            </ResponsiveContainer>
          </div>
        </ChartCard>

        <ChartCard title="Lifecycle Breakdown" subtitle="Current customer distribution by verified stage">
          <div className="h-64">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={data?.lifecycle || []} layout="vertical">
                <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                <XAxis type="number" tick={{ fontSize: 11 }} />
                <YAxis type="category" dataKey="stage" width={75} tick={{ fontSize: 11 }} />
                <Tooltip />
                <Bar dataKey="count" fill="#6366f1" radius={[0, 4, 4, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </ChartCard>
      </div>

      <ChartCard
        title="Cohort Retention Matrix"
        subtitle="Monthly signup cohorts tracked across elapsed 30-day activity windows"
        className="mt-6"
      >
        <div className="overflow-x-auto">
          <table className="w-full text-center text-xs border-separate border-spacing-1">
            <thead>
              <tr className="text-slate-500">
                <th className="text-left px-2 py-1 font-medium">Signup Cohort</th>
                <th className="px-2 py-1 font-medium">Size</th>
                {[0, 1, 2, 3, 4, 5].map((m) => (
                  <th key={m} className="px-2 py-1 font-medium">
                    M{m}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {(data?.cohort_matrix || []).map((row: any) => (
                <tr key={row.cohort}>
                  <td className="text-left font-mono font-medium text-slate-700 px-2">{row.cohort}</td>
                  <td className="font-semibold text-slate-600 tabular-nums">{row.size}</td>
                  {row.periods.map((val: number | null, i: number) => (
                    <td
                      key={i}
                      className={`rounded-md py-2 px-3 font-medium tabular-nums ${heatColor(val)}`}
                    >
                      {val === null ? '—' : `${val}%`}
                    </td>
                  ))}
                </tr>
              ))}
              {(!data?.cohort_matrix || data.cohort_matrix.length === 0) && (
                <tr>
                  <td colSpan={8} className="py-8 text-slate-400">
                    No cohort data yet. Ingest events across cohorts to populate this matrix.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </ChartCard>

      <div className="mt-6 grid grid-cols-1 gap-6 lg:grid-cols-2">
        <ChartCard title="Retention by Subscription Plan" subtitle="Verified non-churned rate per plan tier">
          <div className="h-56">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={data?.by_plan || []}>
                <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                <XAxis dataKey="plan" tick={{ fontSize: 11 }} />
                <YAxis domain={[0, 100]} unit="%" tick={{ fontSize: 11 }} />
                <Tooltip />
                <Bar dataKey="retention_rate" name="Retention %" fill="#10b981" radius={[4, 4, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </ChartCard>

        <ChartCard title="Retention by Acquisition Source" subtitle="Observed retention across collected sources">
          <div className="h-56">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={data?.by_source || []}>
                <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                <XAxis dataKey="source" tick={{ fontSize: 10 }} />
                <YAxis domain={[0, 100]} unit="%" tick={{ fontSize: 11 }} />
                <Tooltip />
                <Bar dataKey="retention_rate" name="Retention %" fill="#4f46e5" radius={[4, 4, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </ChartCard>
      </div>
    </div>
  );
};
