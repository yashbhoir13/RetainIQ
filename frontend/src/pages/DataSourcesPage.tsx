import React, { useEffect, useState } from 'react';
import { AlertTriangle, CheckCircle2, Plug, RefreshCw, Settings2, X } from 'lucide-react';
import { Badge, ChartCard, PageHeader, formatDateTime } from '../components/ui';
import { apiRequest } from '../services/api';

export const DataSourcesPage: React.FC = () => {
  const [data, setData] = useState<any>(null);
  const [configuring, setConfiguring] = useState<string | null>(null);
  const [form, setForm] = useState({
    api_key: '',
    host: 'https://app.posthog.com',
    webhook_secret: '',
    access_token: '',
    base_url: 'https://api.hubapi.com',
    is_test_mode: true,
  });
  const [feedback, setFeedback] = useState<{ type: 'ok' | 'err'; text: string } | null>(null);
  const [busy, setBusy] = useState(false);

  const load = async () => {
    const res = await apiRequest('/data-sources');
    setData(res);
  };

  useEffect(() => {
    load();
  }, []);

  const statusBadge = (st: string) => {
    if (st === 'connected') return <Badge variant="success"><CheckCircle2 className="h-3 w-3" />Connected</Badge>;
    if (st === 'awaiting_events') return <Badge variant="info">Awaiting events</Badge>;
    if (st === 'error') return <Badge variant="danger"><AlertTriangle className="h-3 w-3" />Error</Badge>;
    return <Badge variant="outline">Not configured</Badge>;
  };

  const freshnessBadge = (f: string) => {
    if (f === 'live') return <Badge variant="success">Live</Badge>;
    if (f === 'fresh') return <Badge variant="info">Fresh</Badge>;
    if (f === 'aging') return <Badge variant="warning">Aging</Badge>;
    if (f === 'stale') return <Badge variant="danger">Stale</Badge>;
    return <Badge variant="outline">No data</Badge>;
  };

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!configuring) return;
    setBusy(true);
    setFeedback(null);
    try {
      const res = await apiRequest(`/data-sources/${configuring}/configure`, {
        method: 'POST',
        body: JSON.stringify(form),
      });
      setFeedback({ type: res.verified ? 'ok' : 'err', text: res.message });
      setConfiguring(null);
      await load();
    } catch (err: any) {
      setFeedback({ type: 'err', text: err.message });
    } finally {
      setBusy(false);
    }
  };

  const handleSync = async (provider: string) => {
    setFeedback(null);
    try {
      const res = await apiRequest(`/data-sources/${provider}/sync`, { method: 'POST' });
      setFeedback({ type: 'ok', text: res.message || `Manual action completed for ${provider}` });
      await load();
    } catch (err: any) {
      setFeedback({ type: 'err', text: err.message });
    }
  };

  return (
    <div>
      <PageHeader
        title="Data Sources & Monitoring"
        description="Genuine connector status, ingestion health, freshness indicators, API errors, and webhook delivery logs. Providers never display Connected until actually verified."
        actions={
          <button
            onClick={load}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
          >
            <RefreshCw className="h-3.5 w-3.5" />
            Refresh Status
          </button>
        }
      />

      {feedback && (
        <div
          className={`mb-4 rounded-xl border px-4 py-3 text-xs ${
            feedback.type === 'ok'
              ? 'border-emerald-200 bg-emerald-50 text-emerald-800'
              : 'border-rose-200 bg-rose-50 text-rose-800'
          }`}
        >
          {feedback.text}
        </div>
      )}

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        {(data?.sources || []).map((s: any) => (
          <div key={s.id} className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
            <div className="flex items-start justify-between gap-3">
              <div className="flex items-center gap-2.5">
                <div className="rounded-lg bg-slate-100 p-2 text-slate-700">
                  <Plug className="h-4 w-4" />
                </div>
                <div>
                  <h3 className="text-sm font-semibold text-slate-900">{s.display_name}</h3>
                  <div className="text-[11px] font-mono text-slate-400">{s.provider}</div>
                </div>
              </div>
              <div className="flex flex-wrap items-center gap-1.5">
                {statusBadge(s.status)}
                {freshnessBadge(s.data_freshness)}
              </div>
            </div>

            <div className="mt-4 grid grid-cols-3 gap-2 text-xs">
              <div className="rounded-lg bg-slate-50 p-2.5">
                <div className="text-slate-500 text-[11px]">Ingested</div>
                <div className="mt-0.5 font-semibold text-slate-900 tabular-nums">{s.records_ingested}</div>
              </div>
              <div className="rounded-lg bg-slate-50 p-2.5">
                <div className="text-slate-500 text-[11px]">Duplicates</div>
                <div className="mt-0.5 font-semibold text-slate-900 tabular-nums">{s.duplicate_records}</div>
              </div>
              <div className="rounded-lg bg-slate-50 p-2.5">
                <div className="text-slate-500 text-[11px]">Failed</div>
                <div className="mt-0.5 font-semibold text-rose-700 tabular-nums">{s.records_failed}</div>
              </div>
            </div>

            <div className="mt-3 space-y-1 text-[11px] text-slate-500">
              <div>Last sync: {formatDateTime(s.last_successful_sync_at)}</div>
              <div>Latest event: {formatDateTime(s.latest_event_received_at)}</div>
              {s.last_error && (
                <div className="rounded bg-rose-50 px-2 py-1 text-rose-700">Error: {s.last_error}</div>
              )}
            </div>

            <div className="mt-4 flex flex-wrap gap-2">
              {s.provider !== 'retainiq_sdk' && (
                <button
                  onClick={() => setConfiguring(s.provider)}
                  className="inline-flex items-center gap-1 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
                >
                  <Settings2 className="h-3.5 w-3.5" />
                  Configure Credentials
                </button>
              )}
              {(s.provider === 'hubspot' || s.provider === 'retainiq_sdk') && (
                <button
                  onClick={() => handleSync(s.provider)}
                  className="inline-flex items-center gap-1 rounded-lg bg-indigo-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-indigo-500"
                >
                  <RefreshCw className="h-3.5 w-3.5" />
                  {s.provider === 'hubspot' ? 'Sync HubSpot Now' : 'Recompute Analytics'}
                </button>
              )}
            </div>
          </div>
        ))}
      </div>

      <div className="mt-6 grid grid-cols-1 gap-6 lg:grid-cols-3">
        <ChartCard title="ML Model Status" subtitle="Active churn model artifact">
          {data?.model_status?.has_active_model ? (
            <div className="space-y-1.5 text-xs">
              <div className="font-mono font-semibold text-indigo-700">{data.model_status.version_tag}</div>
              <div className="text-slate-600 capitalize">Algorithm: {data.model_status.algorithm.replace('_', ' ')}</div>
              <div className="text-slate-600">Dataset: {data.model_status.dataset_type}</div>
              <div className="text-slate-400">Trained: {formatDateTime(data.model_status.trained_at)}</div>
            </div>
          ) : (
            <div className="text-xs text-slate-400">No baseline model trained yet.</div>
          )}
        </ChartCard>

        <ChartCard
          title="Recent Webhook Deliveries"
          subtitle="Verified Stripe webhook audit trail"
          className="lg:col-span-2"
        >
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-slate-200 text-slate-500">
                <tr>
                  <th className="py-2 pr-2 font-medium">Event ID</th>
                  <th className="py-2 pr-2 font-medium">Type</th>
                  <th className="py-2 pr-2 font-medium">Sig</th>
                  <th className="py-2 pr-2 font-medium">Status</th>
                  <th className="py-2 font-medium">Received</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {(data?.recent_webhooks || []).map((w: any) => (
                  <tr key={w.id}>
                    <td className="py-2 pr-2 font-mono text-[11px]">{w.external_event_id}</td>
                    <td className="py-2 pr-2">{w.event_type}</td>
                    <td className="py-2 pr-2">
                      {w.signature_verified ? <Badge variant="success">Verified</Badge> : <Badge variant="danger">Unverified</Badge>}
                    </td>
                    <td className="py-2 pr-2">
                      <Badge variant="outline">{w.processing_status}</Badge>
                    </td>
                    <td className="py-2 text-slate-400">{formatDateTime(w.received_at)}</td>
                  </tr>
                ))}
                {(!data?.recent_webhooks || data.recent_webhooks.length === 0) && (
                  <tr>
                    <td colSpan={5} className="py-6 text-center text-slate-400">
                      No webhooks received yet. Send a signed Stripe test-mode event to <code className="font-mono">/api/v1/webhooks/stripe</code>.
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </ChartCard>
      </div>

      {/* Configure Modal */}
      {configuring && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4">
          <div className="fixed inset-0 bg-slate-900/50" onClick={() => setConfiguring(null)} />
          <div className="relative z-10 w-full max-w-md rounded-2xl bg-white p-6 shadow-2xl">
            <div className="flex items-center justify-between mb-4">
              <h3 className="text-base font-semibold text-slate-900 capitalize">Configure {configuring}</h3>
              <button onClick={() => setConfiguring(null)} className="rounded p-1 hover:bg-slate-100">
                <X className="h-4 w-4 text-slate-500" />
              </button>
            </div>
            <form onSubmit={handleSave} className="space-y-3 text-xs">
              {configuring === 'posthog' && (
                <>
                  <div>
                    <label className="mb-1 block font-medium text-slate-700">Project API Key</label>
                    <input
                      required
                      type="password"
                      value={form.api_key}
                      onChange={(e) => setForm({ ...form, api_key: e.target.value })}
                      placeholder="phc_..."
                      className="w-full rounded-lg border border-slate-300 px-3 py-2"
                    />
                  </div>
                  <div>
                    <label className="mb-1 block font-medium text-slate-700">PostHog Host</label>
                    <input
                      value={form.host}
                      onChange={(e) => setForm({ ...form, host: e.target.value })}
                      className="w-full rounded-lg border border-slate-300 px-3 py-2"
                    />
                  </div>
                </>
              )}
              {configuring === 'stripe' && (
                <>
                  <div>
                    <label className="mb-1 block font-medium text-slate-700">Webhook Signing Secret</label>
                    <input
                      required
                      type="password"
                      value={form.webhook_secret}
                      onChange={(e) => setForm({ ...form, webhook_secret: e.target.value })}
                      placeholder="whsec_..."
                      className="w-full rounded-lg border border-slate-300 px-3 py-2"
                    />
                  </div>
                  <label className="flex items-center gap-2 text-slate-700">
                    <input
                      type="checkbox"
                      checked={form.is_test_mode}
                      onChange={(e) => setForm({ ...form, is_test_mode: e.target.checked })}
                    />
                    Stripe Test Mode (labels incoming records as TEST)
                  </label>
                </>
              )}
              {configuring === 'hubspot' && (
                <>
                  <div>
                    <label className="mb-1 block font-medium text-slate-700">Private App Access Token</label>
                    <input
                      required
                      type="password"
                      value={form.access_token}
                      onChange={(e) => setForm({ ...form, access_token: e.target.value })}
                      placeholder="pat-..."
                      className="w-full rounded-lg border border-slate-300 px-3 py-2"
                    />
                  </div>
                  <div>
                    <label className="mb-1 block font-medium text-slate-700">Base URL</label>
                    <input
                      value={form.base_url}
                      onChange={(e) => setForm({ ...form, base_url: e.target.value })}
                      className="w-full rounded-lg border border-slate-300 px-3 py-2"
                    />
                  </div>
                </>
              )}
              <div className="pt-2 flex justify-end gap-2">
                <button
                  type="button"
                  onClick={() => setConfiguring(null)}
                  className="rounded-lg border border-slate-300 px-3 py-2 font-medium text-slate-700"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={busy}
                  className="rounded-lg bg-indigo-600 px-4 py-2 font-medium text-white hover:bg-indigo-500 disabled:opacity-60"
                >
                  {busy ? 'Verifying...' : 'Save & Verify'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
};
