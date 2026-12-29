import React, { useEffect, useState } from 'react';
import { ArrowRight } from 'lucide-react';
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
import { Badge, ChartCard, PageHeader } from '../components/ui';
import { useFilters } from '../hooks/useFilters';
import { apiRequest, buildQuery } from '../services/api';

export const ProductUsagePage: React.FC = () => {
  const { filters } = useFilters();
  const [data, setData] = useState<any>(null);

  useEffect(() => {
    apiRequest(`/analytics/product-usage${buildQuery({ data_env: filters.data_env })}`)
      .then(setData)
      .catch(() => {});
  }, [filters.data_env]);

  return (
    <div>
      <PageHeader
        title="Product Usage Analytics"
        description="Feature adoption rates, most/least used capabilities, conversion funnels, drop-off rates, and user journeys."
      />
      <FilterBar compact />

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <ChartCard title="Feature Adoption Rate (%)" subtitle="Percentage of customers using each product feature">
          <div className="h-64">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={data?.features || []} layout="vertical">
                <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                <XAxis type="number" domain={[0, 100]} unit="%" tick={{ fontSize: 11 }} />
                <YAxis type="category" dataKey="feature_name" width={135} tick={{ fontSize: 10 }} />
                <Tooltip />
                <Bar dataKey="adoption_rate" name="Adoption %" fill="#4f46e5" radius={[0, 4, 4, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </ChartCard>

        <ChartCard title="Conversion Funnel & Drop-off" subtitle="Progression from signup through core feature usage & billing">
          <div className="space-y-3">
            {(data?.funnel || []).map((step: any, idx: number) => (
              <div key={step.step}>
                <div className="flex items-center justify-between text-xs mb-1">
                  <span className="font-medium text-slate-800">
                    {idx + 1}. {step.step}
                  </span>
                  <span className="tabular-nums text-slate-600">
                    <strong>{step.users}</strong> users ({step.conversion_from_top_pct}%)
                    {idx > 0 && step.drop_off_pct > 0 && (
                      <span className="ml-2 text-rose-600">-{step.drop_off_pct}% drop</span>
                    )}
                  </span>
                </div>
                <div className="h-6 w-full rounded-lg bg-slate-100 overflow-hidden">
                  <div
                    className="h-full rounded-lg bg-indigo-500 transition-all"
                    style={{ width: `${Math.max(4, step.conversion_from_top_pct)}%` }}
                  />
                </div>
              </div>
            ))}
          </div>
        </ChartCard>
      </div>

      <div className="mt-6 grid grid-cols-1 gap-6 lg:grid-cols-3">
        <ChartCard title="Most-Used Features" subtitle="Ranked by total recorded interactions">
          <div className="space-y-2 text-xs">
            {(data?.most_used || []).map((f: any) => (
              <div key={f.feature_key} className="flex items-center justify-between rounded-lg bg-slate-50 px-3 py-2">
                <span className="font-medium text-slate-800">{f.feature_name}</span>
                <Badge variant="success">{f.total_uses} uses</Badge>
              </div>
            ))}
          </div>
        </ChartCard>

        <ChartCard title="Least-Used Features" subtitle="Opportunities for onboarding & discovery">
          <div className="space-y-2 text-xs">
            {(data?.least_used || []).map((f: any) => (
              <div key={f.feature_key} className="flex items-center justify-between rounded-lg bg-slate-50 px-3 py-2">
                <span className="font-medium text-slate-800">{f.feature_name}</span>
                <Badge variant="warning">{f.total_uses} uses</Badge>
              </div>
            ))}
          </div>
        </ChartCard>

        <ChartCard title="Top User Journeys" subtitle="Most frequent page/feature transitions within sessions">
          <div className="space-y-2 text-xs">
            {(data?.journeys || []).map((j: any, i: number) => (
              <div key={i} className="flex items-center justify-between rounded-lg bg-slate-50 px-3 py-2">
                <span className="flex items-center gap-1.5 truncate font-mono text-[11px] text-slate-700">
                  <span className="truncate">{j.from}</span>
                  <ArrowRight className="h-3 w-3 shrink-0 text-slate-400" />
                  <span className="truncate">{j.to}</span>
                </span>
                <Badge variant="outline">{j.count}×</Badge>
              </div>
            ))}
            {(!data?.journeys || data.journeys.length === 0) && (
              <div className="py-4 text-center text-slate-400">No session transitions yet.</div>
            )}
          </div>
        </ChartCard>
      </div>
    </div>
  );
};
