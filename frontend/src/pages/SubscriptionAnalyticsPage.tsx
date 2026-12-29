import React, { useEffect, useState } from 'react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { FilterBar } from '../components/FilterBar';
import { Badge, ChartCard, KpiCard, PageHeader, formatDateTime, formatMoney } from '../components/ui';
import { useFilters } from '../hooks/useFilters';
import { apiRequest, buildQuery } from '../services/api';

export const SubscriptionAnalyticsPage: React.FC = () => {
  const { filters } = useFilters();
  const [data, setData] = useState<any>(null);

  useEffect(() => {
    apiRequest(`/analytics/subscriptions${buildQuery({ data_env: filters.data_env })}`)
      .then(setData)
      .catch(() => {});
  }, [filters.data_env]);

  const s = data?.summary || {};

  return (
    <div>
      <PageHeader
        title="Subscription Analytics"
        description="Billing health from verified Stripe webhooks. Cancellations and payment failures are tracked strictly separately."
      />
      <FilterBar compact />

      {s.test_mode_records > 0 && (
        <div className="mb-4 rounded-xl border border-sky-200 bg-sky-50 px-4 py-2.5 text-xs text-sky-900">
          <strong>Test Mode Notice:</strong> {s.test_mode_records} subscription record(s) are clearly tagged as{' '}
          <Badge variant="info">TEST / DEMO</Badge> data.
        </div>
      )}

      <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        <KpiCard label="Active MRR" value={data?.has_billing_data ? formatMoney(s.mrr) : '—'} accent="indigo" />
        <KpiCard label="Active Subscriptions" value={s.active_subscriptions ?? 0} accent="emerald" />
        <KpiCard label="Cancellations" value={s.cancellations ?? 0} sublabel="Tracked separately from failures" accent="rose" />
        <KpiCard label="Failed Payments" value={s.failed_payments ?? 0} sublabel={`${s.payment_issues_past_due ?? 0} past due`} accent="amber" />
      </div>

      <div className="mt-4 grid grid-cols-3 gap-4">
        <KpiCard label="New Subscriptions" value={s.new_subscriptions ?? 0} />
        <KpiCard label="Upgrades" value={s.upgrades ?? 0} accent="emerald" />
        <KpiCard label="Downgrades" value={s.downgrades ?? 0} accent="amber" />
      </div>

      <div className="mt-6 grid grid-cols-1 gap-6 lg:grid-cols-2">
        <ChartCard title="MRR Movement Trend" subtitle="New, expansion, contraction, and churned MRR by month">
          <div className="h-64">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={data?.mrr_trend || []}>
                <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                <XAxis dataKey="month" tick={{ fontSize: 11 }} />
                <YAxis tick={{ fontSize: 11 }} />
                <Tooltip formatter={(v: any) => formatMoney(Number(v))} />
                <Legend wrapperStyle={{ fontSize: 11 }} />
                <Bar dataKey="new_mrr" name="New MRR" fill="#4f46e5" stackId="a" />
                <Bar dataKey="expansion_mrr" name="Expansion" fill="#10b981" stackId="a" />
                <Bar dataKey="churned_mrr" name="Churned MRR" fill="#f43f5e" />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </ChartCard>

        <ChartCard title="Subscriptions by Plan" subtitle="Active, past due, and canceled counts per plan tier">
          <div className="h-64">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={data?.by_plan || []}>
                <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                <XAxis dataKey="plan" tick={{ fontSize: 11 }} />
                <YAxis tick={{ fontSize: 11 }} />
                <Tooltip />
                <Legend wrapperStyle={{ fontSize: 11 }} />
                <Bar dataKey="active" name="Active" fill="#10b981" radius={[3, 3, 0, 0]} />
                <Bar dataKey="past_due" name="Past Due" fill="#f59e0b" radius={[3, 3, 0, 0]} />
                <Bar dataKey="canceled" name="Canceled" fill="#f43f5e" radius={[3, 3, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </ChartCard>
      </div>

      <div className="mt-6 grid grid-cols-1 gap-6 lg:grid-cols-2">
        <ChartCard title="Subscription Change History" subtitle="Upgrades, downgrades, renewals, and cancellations">
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-slate-200 text-slate-500">
                <tr>
                  <th className="py-2 pr-2 font-medium">Change</th>
                  <th className="py-2 pr-2 font-medium">Transition</th>
                  <th className="py-2 pr-2 font-medium">MRR Δ</th>
                  <th className="py-2 font-medium">Time</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {(data?.recent_history || []).map((h: any) => (
                  <tr key={h.id}>
                    <td className="py-2 pr-2 capitalize">
                      <Badge
                        variant={
                          h.change_type === 'canceled'
                            ? 'danger'
                            : h.change_type === 'upgraded'
                            ? 'success'
                            : h.change_type === 'payment_failed'
                            ? 'warning'
                            : 'outline'
                        }
                      >
                        {h.change_type}
                      </Badge>
                    </td>
                    <td className="py-2 pr-2 text-slate-700">
                      {h.previous_plan || '—'} → {h.new_plan}
                    </td>
                    <td className="py-2 pr-2 tabular-nums font-medium">
                      {h.mrr_delta >= 0 ? `+${formatMoney(h.mrr_delta)}` : formatMoney(h.mrr_delta)}
                    </td>
                    <td className="py-2 text-slate-400">{formatDateTime(h.occurred_at)}</td>
                  </tr>
                ))}
                {(!data?.recent_history || data.recent_history.length === 0) && (
                  <tr>
                    <td colSpan={4} className="py-6 text-center text-slate-400">
                      No subscription history yet.
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </ChartCard>

        <ChartCard title="Recent Invoices" subtitle="Invoice payment outcomes from billing events">
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-slate-200 text-slate-500">
                <tr>
                  <th className="py-2 pr-2 font-medium">Invoice ID</th>
                  <th className="py-2 pr-2 font-medium">Amount</th>
                  <th className="py-2 pr-2 font-medium">Status</th>
                  <th className="py-2 font-medium">Attempts</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {(data?.recent_invoices || []).map((inv: any) => (
                  <tr key={inv.id}>
                    <td className="py-2 pr-2 font-mono text-[11px]">{inv.external_invoice_id}</td>
                    <td className="py-2 pr-2 tabular-nums">{formatMoney(inv.amount_due)}</td>
                    <td className="py-2 pr-2">
                      <Badge variant={inv.status === 'paid' ? 'success' : 'danger'}>{inv.status}</Badge>
                    </td>
                    <td className="py-2 tabular-nums">{inv.attempt_count}</td>
                  </tr>
                ))}
                {(!data?.recent_invoices || data.recent_invoices.length === 0) && (
                  <tr>
                    <td colSpan={4} className="py-6 text-center text-slate-400">
                      No invoices recorded yet.
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </ChartCard>
      </div>
    </div>
  );
};
