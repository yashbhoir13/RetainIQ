import React, { useEffect, useState } from 'react';
import { Search, X } from 'lucide-react';
import { FilterBar } from '../components/FilterBar';
import { Badge, EnvBadge, PageHeader, formatDateTime, formatMoney } from '../components/ui';
import { useFilters } from '../hooks/useFilters';
import { apiRequest, buildQuery } from '../services/api';

export const CustomerIntelligencePage: React.FC = () => {
  const { filters } = useFilters();
  const [search, setSearch] = useState('');
  const [customers, setCustomers] = useState<any[]>([]);
  const [selected, setSelected] = useState<any>(null);
  const [loadingDetail, setLoadingDetail] = useState(false);

  const loadList = async () => {
    const q = buildQuery({
      search,
      data_env: filters.data_env,
      plan: filters.plan,
      segment: filters.segment,
      status: filters.status,
    });
    const res = await apiRequest(`/analytics/customers${q}`);
    setCustomers(res.customers || []);
  };

  useEffect(() => {
    const timer = setTimeout(loadList, 200);
    return () => clearTimeout(timer);
  }, [search, filters]);

  const openProfile = async (id: string) => {
    setLoadingDetail(true);
    try {
      const res = await apiRequest(`/analytics/customers/${id}`);
      setSelected(res);
    } finally {
      setLoadingDetail(false);
    }
  };

  const riskBadge = (cat?: string | null) => {
    if (cat === 'High') return <Badge variant="danger">High</Badge>;
    if (cat === 'Medium') return <Badge variant="warning">Medium</Badge>;
    if (cat === 'Low') return <Badge variant="success">Low</Badge>;
    return <Badge variant="outline">Unscored</Badge>;
  };

  return (
    <div>
      <PageHeader
        title="Customer Intelligence"
        description="Search customers and inspect profiles, activity timelines, subscriptions, feature usage, and churn-risk estimates."
      />
      <FilterBar compact />

      <div className="mb-4 flex items-center gap-2 rounded-xl border border-slate-200 bg-white px-3 py-2 shadow-sm">
        <Search className="h-4 w-4 text-slate-400" />
        <input
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          placeholder="Search by customer ID, pseudonymous ID, display name, or company..."
          className="w-full text-sm text-slate-800 placeholder-slate-400 focus:outline-none"
        />
      </div>

      <div className="overflow-hidden rounded-xl border border-slate-200 bg-white shadow-sm">
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="bg-slate-50 text-slate-500 border-b border-slate-200">
              <tr>
                <th className="px-4 py-3 font-medium">Customer</th>
                <th className="px-4 py-3 font-medium">Status</th>
                <th className="px-4 py-3 font-medium">Plan</th>
                <th className="px-4 py-3 font-medium">MRR</th>
                <th className="px-4 py-3 font-medium">Segment (RFM)</th>
                <th className="px-4 py-3 font-medium">Events</th>
                <th className="px-4 py-3 font-medium">Risk (ML Est.)</th>
                <th className="px-4 py-3 font-medium">Env</th>
                <th className="px-4 py-3 font-medium">Last Active</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {customers.map((c) => (
                <tr
                  key={c.id}
                  onClick={() => openProfile(c.id)}
                  className="cursor-pointer hover:bg-indigo-50/40 transition"
                >
                  <td className="px-4 py-3">
                    <div className="font-medium text-slate-900">{c.display_name}</div>
                    <div className="font-mono text-[10px] text-slate-400">{c.pseudonymous_id}</div>
                  </td>
                  <td className="px-4 py-3">
                    <Badge
                      variant={
                        c.status === 'churned'
                          ? 'danger'
                          : c.status === 'at_risk'
                          ? 'warning'
                          : c.status === 'active'
                          ? 'success'
                          : 'default'
                      }
                    >
                      {c.status}
                    </Badge>
                  </td>
                  <td className="px-4 py-3 capitalize">{c.plan}</td>
                  <td className="px-4 py-3 tabular-nums">{formatMoney(c.mrr_amount)}</td>
                  <td className="px-4 py-3">{c.segment_name}</td>
                  <td className="px-4 py-3 tabular-nums">{c.total_events}</td>
                  <td className="px-4 py-3">
                    <div className="flex items-center gap-1.5">
                      {riskBadge(c.risk_category)}
                      {c.risk_probability != null && (
                        <span className="tabular-nums text-[11px] text-slate-500">
                          {Math.round(c.risk_probability * 100)}%
                        </span>
                      )}
                    </div>
                  </td>
                  <td className="px-4 py-3">
                    <EnvBadge env={c.data_environment} isTest={c.is_test_data} />
                  </td>
                  <td className="px-4 py-3 text-slate-500 whitespace-nowrap">
                    {formatDateTime(c.last_seen_at)}
                  </td>
                </tr>
              ))}
              {customers.length === 0 && (
                <tr>
                  <td colSpan={9} className="py-10 text-center text-slate-400">
                    No matching customers found.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </div>

      {/* Customer Detail Drawer */}
      {(selected || loadingDetail) && (
        <div className="fixed inset-0 z-50 flex justify-end">
          <div className="fixed inset-0 bg-slate-900/40" onClick={() => setSelected(null)} />
          <div className="relative z-10 flex h-full w-full max-w-xl flex-col bg-white shadow-2xl">
            <div className="flex items-center justify-between border-b border-slate-200 px-6 py-4">
              <div>
                <h2 className="text-base font-semibold text-slate-900">
                  {selected?.customer?.display_name || 'Loading profile...'}
                </h2>
                <p className="font-mono text-xs text-slate-400">
                  {selected?.customer?.pseudonymous_id} · {selected?.customer?.country || 'Unknown region'}
                </p>
              </div>
              <button onClick={() => setSelected(null)} className="rounded-lg p-1.5 hover:bg-slate-100">
                <X className="h-5 w-5 text-slate-500" />
              </button>
            </div>

            {selected && (
              <div className="flex-1 overflow-y-auto p-6 space-y-6 text-xs">
                <div className="grid grid-cols-3 gap-3">
                  <div className="rounded-lg bg-slate-50 p-3">
                    <div className="text-slate-500">Plan / MRR</div>
                    <div className="mt-1 font-semibold text-slate-900 capitalize">
                      {selected.profile.current_plan} · {formatMoney(selected.profile.mrr_amount)}
                    </div>
                  </div>
                  <div className="rounded-lg bg-slate-50 p-3">
                    <div className="text-slate-500">RFM Segment</div>
                    <div className="mt-1 font-semibold text-slate-900">
                      {selected.segment.segment_name} ({selected.segment.rfm_code || '—'})
                    </div>
                  </div>
                  <div className="rounded-lg bg-slate-50 p-3">
                    <div className="text-slate-500">Events / Sessions</div>
                    <div className="mt-1 font-semibold text-slate-900 tabular-nums">
                      {selected.profile.total_events} / {selected.profile.total_sessions}
                    </div>
                  </div>
                </div>

                {selected.prediction && (
                  <div className="rounded-xl border border-indigo-200 bg-indigo-50/50 p-4 space-y-2">
                    <div className="flex items-center justify-between">
                      <span className="font-semibold text-indigo-900">Churn Risk Estimate</span>
                      {riskBadge(selected.prediction.risk_category)}
                    </div>
                    <div className="text-2xl font-semibold text-indigo-900 tabular-nums">
                      {Math.round(selected.prediction.churn_probability * 100)}% probability
                    </div>
                    <p className="text-[11px] text-indigo-700">{selected.prediction.disclaimer}</p>
                    <div className="text-[10px] text-slate-500">
                      Model: <span className="font-mono">{selected.prediction.model_version_tag}</span> · Completeness:{' '}
                      {Math.round(selected.prediction.data_completeness * 100)}%
                    </div>
                    <div className="pt-2 space-y-1">
                      {selected.prediction.contributing_features.map((cf: any) => (
                        <div key={cf.feature} className="flex items-center justify-between text-[11px]">
                          <span className="text-slate-700">{cf.label}</span>
                          <span className="font-mono text-slate-900">
                            {cf.value} ({cf.direction.replace('_', ' ')})
                          </span>
                        </div>
                      ))}
                    </div>
                  </div>
                )}

                <div>
                  <h3 className="mb-2 font-semibold text-slate-900">Feature Usage</h3>
                  <div className="flex flex-wrap gap-2">
                    {selected.feature_usage.map((f: any) => (
                      <Badge key={f.feature_key} variant="outline">
                        {f.feature_key}: {f.usage_count}×
                      </Badge>
                    ))}
                    {selected.feature_usage.length === 0 && (
                      <span className="text-slate-400">No feature events recorded yet.</span>
                    )}
                  </div>
                </div>

                <div>
                  <h3 className="mb-2 font-semibold text-slate-900">Subscription History</h3>
                  <div className="space-y-1.5">
                    {selected.subscription_history.map((h: any, idx: number) => (
                      <div key={idx} className="flex items-center justify-between rounded-lg border border-slate-100 px-3 py-2">
                        <span className="capitalize font-medium text-slate-800">
                          {h.change_type} ({h.previous_plan || '—'} → {h.new_plan})
                        </span>
                        <span className="text-slate-500">{formatDateTime(h.occurred_at)}</span>
                      </div>
                    ))}
                    {selected.subscription_history.length === 0 && (
                      <span className="text-slate-400">No billing history yet.</span>
                    )}
                  </div>
                </div>

                <div>
                  <h3 className="mb-2 font-semibold text-slate-900">Activity Timeline</h3>
                  <div className="space-y-1.5 max-h-64 overflow-y-auto">
                    {selected.timeline.map((ev: any) => (
                      <div key={ev.event_id} className="flex items-center justify-between rounded-lg bg-slate-50 px-3 py-2">
                        <div>
                          <div className="font-mono text-[11px] font-medium text-slate-800">{ev.event_name}</div>
                          <div className="text-[10px] text-slate-500">
                            {ev.page_or_feature || '—'} · {ev.source}
                          </div>
                        </div>
                        <span className="text-[10px] text-slate-400">{formatDateTime(ev.event_timestamp)}</span>
                      </div>
                    ))}
                  </div>
                </div>
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
};
