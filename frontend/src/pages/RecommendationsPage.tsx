import React, { useEffect, useState } from 'react';
import { CheckCircle2, RefreshCw, ShieldAlert, XCircle } from 'lucide-react';
import { FilterBar } from '../components/FilterBar';
import { Badge, PageHeader, formatDateTime } from '../components/ui';
import { useFilters } from '../hooks/useFilters';
import { apiRequest, buildQuery } from '../services/api';

export const RecommendationsPage: React.FC = () => {
  const { filters } = useFilters();
  const [statusFilter, setStatusFilter] = useState('all');
  const [items, setItems] = useState<any[]>([]);
  const [busy, setBusy] = useState(false);

  const load = async () => {
    const q = buildQuery({ status: statusFilter, data_env: filters.data_env });
    const res = await apiRequest(`/recommendations${q}`);
    setItems(res.recommendations || []);
  };

  useEffect(() => {
    load();
  }, [statusFilter, filters.data_env]);

  const generate = async () => {
    setBusy(true);
    try {
      await apiRequest(`/recommendations/generate${buildQuery({ data_env: filters.data_env })}`, {
        method: 'POST',
      });
      await load();
    } finally {
      setBusy(false);
    }
  };

  const updateStatus = async (id: string, status: string) => {
    const note = window.prompt(`Optional note when marking as ${status}:`) || undefined;
    await apiRequest(`/recommendations/${id}/status`, {
      method: 'PATCH',
      body: JSON.stringify({ status, note }),
    });
    await load();
  };

  const prioVariant = (p: string) => {
    if (p === 'Critical') return 'danger';
    if (p === 'High') return 'warning';
    if (p === 'Medium') return 'info';
    return 'outline';
  };

  return (
    <div>
      <PageHeader
        title="Retention Recommendations"
        description="Transparent rule-based recommendations grounded in observed records. Explicit human approval is always required — no automatic emails, discounts, or billing changes."
        actions={
          <button
            onClick={generate}
            disabled={busy}
            className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-indigo-500 disabled:opacity-60"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${busy ? 'animate-spin' : ''}`} />
            Run Recommendation Rules
          </button>
        }
      />

      <FilterBar compact />

      <div className="mb-4 flex items-center gap-2">
        {['all', 'Pending', 'Approved', 'Completed', 'Dismissed'].map((s) => (
          <button
            key={s}
            onClick={() => setStatusFilter(s)}
            className={`rounded-full px-3 py-1 text-xs font-medium ${
              statusFilter === s ? 'bg-slate-900 text-white' : 'bg-white border border-slate-200 text-slate-600'
            }`}
          >
            {s === 'all' ? 'All statuses' : s}
          </button>
        ))}
      </div>

      <div className="space-y-3">
        {items.map((r) => (
          <div key={r.id} className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div className="space-y-1">
                <div className="flex flex-wrap items-center gap-2">
                  <h3 className="text-sm font-semibold text-slate-900">{r.title}</h3>
                  <Badge variant={prioVariant(r.priority)}>{r.priority}</Badge>
                  <Badge variant={r.status === 'Completed' ? 'success' : r.status === 'Approved' ? 'info' : 'outline'}>
                    {r.status}
                  </Badge>
                  <Badge variant="purple">{r.customer_segment}</Badge>
                </div>
                <div className="text-xs text-slate-500">
                  Customer: <strong className="text-slate-800">{r.customer_name}</strong> · Rule:{' '}
                  <span className="font-mono text-[11px]">{r.rule_key}</span>
                </div>
              </div>

              <div className="flex flex-wrap gap-1.5">
                {r.status === 'Pending' && (
                  <>
                    <button
                      onClick={() => updateStatus(r.id, 'Approved')}
                      className="inline-flex items-center gap-1 rounded-lg bg-indigo-600 px-2.5 py-1.5 text-xs font-medium text-white hover:bg-indigo-500"
                    >
                      <CheckCircle2 className="h-3.5 w-3.5" />
                      Approve
                    </button>
                    <button
                      onClick={() => updateStatus(r.id, 'Dismissed')}
                      className="inline-flex items-center gap-1 rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs font-medium text-slate-600 hover:bg-slate-50"
                    >
                      <XCircle className="h-3.5 w-3.5" />
                      Dismiss
                    </button>
                  </>
                )}
                {r.status === 'Approved' && (
                  <button
                    onClick={() => updateStatus(r.id, 'Completed')}
                    className="rounded-lg bg-emerald-600 px-2.5 py-1.5 text-xs font-medium text-white hover:bg-emerald-500"
                  >
                    Mark Completed
                  </button>
                )}
              </div>
            </div>

            <div className="mt-3 grid grid-cols-1 gap-3 md:grid-cols-2 text-xs">
              <div className="rounded-lg bg-slate-50 p-3">
                <div className="font-medium text-slate-500 mb-0.5">Reason (Observed Evidence)</div>
                <div className="text-slate-800">{r.reason}</div>
              </div>
              <div className="rounded-lg bg-indigo-50/60 p-3">
                <div className="font-medium text-indigo-700 mb-0.5 flex items-center gap-1">
                  <ShieldAlert className="h-3.5 w-3.5" />
                  Recommended Action (Manual Review)
                </div>
                <div className="text-slate-800">{r.recommended_action}</div>
              </div>
            </div>

            {r.action_history?.length > 0 && (
              <div className="mt-3 border-t border-slate-100 pt-2 text-[11px] text-slate-500 space-y-1">
                {r.action_history.map((a: any, i: number) => (
                  <div key={i}>
                    {formatDateTime(a.acted_at)}: <strong>{a.previous_status}</strong> → <strong>{a.new_status}</strong>
                    {a.note ? ` — "${a.note}"` : ''}
                  </div>
                ))}
              </div>
            )}
          </div>
        ))}

        {items.length === 0 && (
          <div className="rounded-xl border border-dashed border-slate-300 bg-white p-10 text-center text-xs text-slate-500">
            No recommendations matching this filter. Click &ldquo;Run Recommendation Rules&rdquo; after ingesting customer data.
          </div>
        )}
      </div>
    </div>
  );
};
