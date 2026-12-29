import React, { useEffect, useState } from 'react';
import {
  Activity,
  AlertTriangle,
  Database,
  DollarSign,
  RefreshCw,
  Sparkles,
  TrendingUp,
  UserCheck,
  Users,
} from 'lucide-react';
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Legend,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { FilterBar } from '../components/FilterBar';
import { PageKey } from '../components/AppLayout';
import {
  Badge,
  ChartCard,
  EmptyState,
  EnvBadge,
  KpiCard,
  PageHeader,
  formatDateTime,
  formatMoney,
} from '../components/ui';
import { useFilters } from '../hooks/useFilters';
import { apiRequest, buildQuery } from '../services/api';

export const ExecutiveOverviewPage: React.FC<{ onNavigate: (page: PageKey) => void }> = ({
  onNavigate,
}) => {
  const { filters, setAvailableOptions } = useFilters();
  const [data, setData] = useState<any>(null);
  const [loading, setLoading] = useState(true);
  const [busyDemo, setBusyDemo] = useState(false);

  const load = async () => {
    setLoading(true);
    try {
      const q = buildQuery({
        data_env: filters.data_env,
        plan: filters.plan,
        segment: filters.segment,
        source: filters.source,
        country: filters.country,
        status: filters.status,
        date_from: filters.date_from,
        date_to: filters.date_to,
      });
      const res = await apiRequest(`/analytics/overview${q}`);
      setData(res);
      if (res.available_filters) setAvailableOptions(res.available_filters);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load();
  }, [filters]);

  const handleSeedDemo = async () => {
    setBusyDemo(true);
    try {
      await apiRequest('/admin/demo-data/populate', { method: 'POST' });
      await load();
    } finally {
      setBusyDemo(false);
    }
  };

  const s = data?.summary || {};
  const f = data?.formulas || {};
  const activePie = [
    { name: 'Active (≤30d)', value: s.active_customers || 0, color: '#10b981' },
    { name: 'Inactive (>30d)', value: s.inactive_customers || 0, color: '#f59e0b' },
    { name: 'Verified Churned', value: s.churned_customers || 0, color: '#f43f5e' },
  ].filter((d) => d.value > 0);

  return (
    <div>
      <PageHeader
        title="Executive Overview"
        description="Real-time customer health, retention trends, revenue performance, and churn risk signals."
        actions={
          <>
            <button
              onClick={load}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
            >
              <RefreshCw className="h-3.5 w-3.5" />
              Refresh
            </button>
            <button
              onClick={() => onNavigate('demo')}
              className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-3 py-1.5 text-xs font-medium text-white shadow-sm hover:bg-indigo-500"
            >
              <Sparkles className="h-3.5 w-3.5" />
              Open Demo SaaS App
            </button>
          </>
        }
      />

      <FilterBar />

      {!loading && s.total_customers === 0 ? (
        <EmptyState
          icon={<Database className="h-6 w-6" />}
          title="No customer records ingested yet"
          description="RetainIQ never silently injects fake production records. Generate real browser events using the instrumented PulseFlow Demo SaaS app, connect Stripe/PostHog, or explicitly populate a labeled synthetic demo dataset to explore all 11 views."
          action={
            <div className="flex flex-wrap justify-center gap-2">
              <button
                onClick={() => onNavigate('demo')}
                className="rounded-lg bg-indigo-600 px-4 py-2 text-xs font-medium text-white hover:bg-indigo-500"
              >
                Launch PulseFlow Demo SaaS (Real Events)
              </button>
              <button
                onClick={handleSeedDemo}
                disabled={busyDemo}
                className="rounded-lg border border-slate-300 bg-white px-4 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-60"
              >
                {busyDemo ? 'Populating labeled DEMO dataset...' : 'Populate Labeled Demo Dataset'}
              </button>
            </div>
          }
        />
      ) : (
        <>
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <KpiCard
              label="Total Customers"
              value={s.total_customers ?? 0}
              sublabel={`${s.new_customers ?? 0} new · ${s.returning_customers ?? 0} returning`}
              icon={<Users className="h-4 w-4" />}
            />
            <KpiCard
              label="Active Customers (30d)"
              value={s.active_customers ?? 0}
              sublabel={`${s.inactive_customers ?? 0} inactive (not marked churned)`}
              accent="emerald"
              icon={<UserCheck className="h-4 w-4" />}
            />
            <KpiCard
              label="Retention Rate"
              value={`${s.retention_rate ?? 0}%`}
              sublabel={`Churn rate: ${s.churn_rate ?? 0}% (${s.churned_customers ?? 0} verified)`}
              formula={f.retention_rate}
              accent="indigo"
              icon={<TrendingUp className="h-4 w-4" />}
            />
            <KpiCard
              label="High-Risk (ML Estimate)"
              value={s.at_risk_customers ?? 0}
              sublabel="Estimated risk — not verified churn"
              accent="amber"
              icon={<AlertTriangle className="h-4 w-4" />}
            />
          </div>

          <div className="mt-4 grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <KpiCard
              label="Monthly Recurring Revenue"
              value={data?.has_billing_data ? formatMoney(s.mrr) : 'No billing data'}
              sublabel={data?.has_billing_data ? `ARPC: ${formatMoney(s.arpc)}` : 'Connect Stripe webhooks'}
              formula={f.mrr}
              icon={<DollarSign className="h-4 w-4" />}
            />
            <KpiCard
              label="Estimated CLV"
              value={data?.has_billing_data ? formatMoney(s.clv) : '—'}
              sublabel="Assumes 80% gross margin"
              formula={f.clv}
            />
            <KpiCard
              label="Feature Adoption Rate"
              value={`${s.feature_adoption_rate ?? 0}%`}
              sublabel={`Avg sessions/cust: ${s.avg_sessions_per_customer ?? 0}`}
              formula={f.feature_adoption_rate}
            />
            <KpiCard
              label="Renewal Rate"
              value={data?.has_billing_data ? `${s.subscription_renewal_rate ?? 0}%` : '—'}
              sublabel={`Avg days inactive: ${s.avg_days_since_last_activity ?? 0}d`}
              formula={f.subscription_renewal_rate}
            />
          </div>

          <div className="mt-6 grid grid-cols-1 gap-6 lg:grid-cols-3">
            <ChartCard
              title="Retention & Churn Trend"
              subtitle="Cumulative verified retention vs. churn rate by signup month"
              className="lg:col-span-2"
            >
              <div className="h-64">
                <ResponsiveContainer width="100%" height="100%">
                  <AreaChart data={data?.trend || []}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                    <XAxis dataKey="month" tick={{ fontSize: 11 }} />
                    <YAxis domain={[0, 100]} tick={{ fontSize: 11 }} unit="%" />
                    <Tooltip />
                    <Legend wrapperStyle={{ fontSize: 12 }} />
                    <Area
                      type="monotone"
                      dataKey="retention_rate"
                      name="Retention %"
                      stroke="#4f46e5"
                      fill="#e0e7ff"
                      strokeWidth={2}
                    />
                    <Area
                      type="monotone"
                      dataKey="churn_rate"
                      name="Churn %"
                      stroke="#f43f5e"
                      fill="#ffe4e6"
                      strokeWidth={2}
                    />
                  </AreaChart>
                </ResponsiveContainer>
              </div>
            </ChartCard>

            <ChartCard title="Active vs. Inactive Customers" subtitle="Inactivity is tracked separately from churn">
              <div className="h-64">
                <ResponsiveContainer width="100%" height="100%">
                  <PieChart>
                    <Pie
                      data={activePie}
                      dataKey="value"
                      nameKey="name"
                      cx="50%"
                      cy="50%"
                      innerRadius={52}
                      outerRadius={82}
                      paddingAngle={3}
                    >
                      {activePie.map((entry, idx) => (
                        <Cell key={idx} fill={entry.color} />
                      ))}
                    </Pie>
                    <Tooltip />
                    <Legend wrapperStyle={{ fontSize: 11 }} />
                  </PieChart>
                </ResponsiveContainer>
              </div>
            </ChartCard>
          </div>

          <div className="mt-6 grid grid-cols-1 gap-6 lg:grid-cols-2">
            <ChartCard title="Customer Growth" subtitle="Monthly new signups and total active base">
              <div className="h-60">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={data?.trend || []}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                    <XAxis dataKey="month" tick={{ fontSize: 11 }} />
                    <YAxis tick={{ fontSize: 11 }} />
                    <Tooltip />
                    <Legend wrapperStyle={{ fontSize: 11 }} />
                    <Bar dataKey="new_customers" name="New Customers" fill="#6366f1" radius={[4, 4, 0, 0]} />
                    <Bar dataKey="churned" name="Verified Churned" fill="#fb7185" radius={[4, 4, 0, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </ChartCard>

            <ChartCard
              title="Latest Event Activity"
              subtitle="Most recent validated events stored in database"
              action={
                <button
                  onClick={() => onNavigate('live')}
                  className="text-xs font-medium text-indigo-600 hover:text-indigo-500"
                >
                  Open Live Stream →
                </button>
              }
            >
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead>
                    <tr className="border-b border-slate-100 text-slate-500">
                      <th className="py-2 pr-3 font-medium">Event</th>
                      <th className="py-2 pr-3 font-medium">Actor</th>
                      <th className="py-2 pr-3 font-medium">Env</th>
                      <th className="py-2 font-medium">Time</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {(data?.latest_events || []).map((ev: any) => (
                      <tr key={ev.event_id} className="hover:bg-slate-50">
                        <td className="py-2 pr-3 font-mono text-[11px] text-slate-800">
                          {ev.event_name}
                        </td>
                        <td className="py-2 pr-3 text-slate-600 truncate max-w-[120px]">
                          {ev.distinct_id}
                        </td>
                        <td className="py-2 pr-3">
                          <EnvBadge env={ev.data_environment} />
                        </td>
                        <td className="py-2 text-slate-400 whitespace-nowrap">
                          {formatDateTime(ev.event_timestamp)}
                        </td>
                      </tr>
                    ))}
                    {(!data?.latest_events || data.latest_events.length === 0) && (
                      <tr>
                        <td colSpan={4} className="py-6 text-center text-slate-400">
                          No events captured yet.
                        </td>
                      </tr>
                    )}
                  </tbody>
                </table>
              </div>
            </ChartCard>
          </div>
        </>
      )}
    </div>
  );
};
