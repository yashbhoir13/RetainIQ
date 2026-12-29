import React, { useEffect, useState } from 'react';
import { RefreshCw } from 'lucide-react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { FilterBar } from '../components/FilterBar';
import { Badge, ChartCard, EnvBadge, PageHeader, formatMoney } from '../components/ui';
import { useFilters } from '../hooks/useFilters';
import { apiRequest, buildQuery } from '../services/api';

export const SegmentationPage: React.FC = () => {
  const { filters } = useFilters();
  const [data, setData] = useState<any>(null);
  const [selectedSegment, setSelectedSegment] = useState<string>('all');
  const [busy, setBusy] = useState(false);

  const load = async () => {
    const res = await apiRequest(`/analytics/segmentation${buildQuery({ data_env: filters.data_env })}`);
    setData(res);
  };

  useEffect(() => {
    load();
  }, [filters.data_env]);

  const recompute = async () => {
    setBusy(true);
    try {
      await apiRequest(`/analytics/segmentation/recompute${buildQuery({ data_env: filters.data_env })}`, {
        method: 'POST',
      });
      await load();
    } finally {
      setBusy(false);
    }
  };

  const customers = (data?.customers || []).filter(
    (c: any) => selectedSegment === 'all' || c.segment_name === selectedSegment
  );

  return (
    <div>
      <PageHeader
        title="Customer Segmentation (RFM)"
        description="Recency, Frequency, and Monetary scoring. Inactive customers are not classified as churned without verified cancellation."
        actions={
          <button
            onClick={recompute}
            disabled={busy}
            className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-indigo-500 disabled:opacity-60"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${busy ? 'animate-spin' : ''}`} />
            Recompute RFM
          </button>
        }
      />
      <FilterBar compact />

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <ChartCard title="Segment Distribution" subtitle="Customer count by RFM lifecycle segment">
          <div className="h-64">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={data?.segments || []} layout="vertical">
                <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                <XAxis type="number" tick={{ fontSize: 11 }} />
                <YAxis type="category" dataKey="segment_name" width={155} tick={{ fontSize: 10 }} />
                <Tooltip />
                <Bar dataKey="customer_count" name="Customers" fill="#6366f1" radius={[0, 4, 4, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </ChartCard>

        <ChartCard title="Segment Revenue Contribution" subtitle="Total observed lifetime revenue per segment">
          <div className="h-64">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={data?.segments || []} layout="vertical">
                <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                <XAxis type="number" tick={{ fontSize: 11 }} />
                <YAxis type="category" dataKey="segment_name" width={155} tick={{ fontSize: 10 }} />
                <Tooltip formatter={(v: any) => formatMoney(Number(v))} />
                <Bar dataKey="total_revenue" name="Lifetime Revenue" fill="#10b981" radius={[0, 4, 4, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </ChartCard>
      </div>

      <ChartCard
        title="Segment Activity Comparison & Underlying Customers"
        subtitle="Click a segment pill to inspect its underlying customer records"
        className="mt-6"
        action={
          <div className="flex flex-wrap gap-1.5">
            <button
              onClick={() => setSelectedSegment('all')}
              className={`rounded-full px-2.5 py-1 text-xs font-medium ${
                selectedSegment === 'all' ? 'bg-indigo-600 text-white' : 'bg-slate-100 text-slate-600'
              }`}
            >
              All ({data?.total_segmented ?? 0})
            </button>
            {(data?.segments || []).map((s: any) => (
              <button
                key={s.segment_name}
                onClick={() => setSelectedSegment(s.segment_name)}
                className={`rounded-full px-2.5 py-1 text-xs font-medium ${
                  selectedSegment === s.segment_name
                    ? 'bg-indigo-600 text-white'
                    : 'bg-slate-100 text-slate-600 hover:bg-slate-200'
                }`}
              >
                {s.segment_name} ({s.customer_count})
              </button>
            ))}
          </div>
        }
      >
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="border-b border-slate-200 text-slate-500">
              <tr>
                <th className="py-2 pr-3 font-medium">Customer</th>
                <th className="py-2 pr-3 font-medium">Segment</th>
                <th className="py-2 pr-3 font-medium">RFM Score</th>
                <th className="py-2 pr-3 font-medium">Recency (d)</th>
                <th className="py-2 pr-3 font-medium">Frequency</th>
                <th className="py-2 pr-3 font-medium">Monetary</th>
                <th className="py-2 pr-3 font-medium">Verified Churn</th>
                <th className="py-2 font-medium">Env</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {customers.slice(0, 60).map((c: any) => (
                <tr key={c.customer_id} className="hover:bg-slate-50">
                  <td className="py-2 pr-3 font-medium text-slate-900">{c.display_name}</td>
                  <td className="py-2 pr-3">
                    <Badge variant="purple">{c.segment_name}</Badge>
                  </td>
                  <td className="py-2 pr-3 font-mono text-[11px]">{c.rfm_code}</td>
                  <td className="py-2 pr-3 tabular-nums">{c.recency_days}d</td>
                  <td className="py-2 pr-3 tabular-nums">{c.frequency_count}</td>
                  <td className="py-2 pr-3 tabular-nums">{formatMoney(c.monetary_value)}</td>
                  <td className="py-2 pr-3">
                    {c.verified_churn ? <Badge variant="danger">Yes</Badge> : <Badge variant="outline">No</Badge>}
                  </td>
                  <td className="py-2">
                    <EnvBadge env={c.data_environment} />
                  </td>
                </tr>
              ))}
              {customers.length === 0 && (
                <tr>
                  <td colSpan={8} className="py-8 text-center text-slate-400">
                    No segmented customers found.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </ChartCard>
    </div>
  );
};
