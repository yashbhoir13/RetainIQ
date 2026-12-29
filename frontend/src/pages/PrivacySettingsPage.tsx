import React, { useEffect, useState } from 'react';
import { KeyRound, Plus, ShieldCheck, Trash2 } from 'lucide-react';
import { Badge, ChartCard, PageHeader, formatDateTime } from '../components/ui';
import { apiRequest } from '../services/api';

export const PrivacySettingsPage: React.FC = () => {
  const [keys, setKeys] = useState<any[]>([]);
  const [auditLogs, setAuditLogs] = useState<any[]>([]);
  const [keyName, setKeyName] = useState('');
  const [newPlaintext, setNewPlaintext] = useState<string | null>(null);
  const [retentionDays, setRetentionDays] = useState(365);
  const [msg, setMsg] = useState<string | null>(null);

  const load = async () => {
    const k = await apiRequest('/auth/api-keys').catch(() => []);
    setKeys(k || []);
    const a = await apiRequest('/privacy/audit-logs?limit=30').catch(() => ({ logs: [] }));
    setAuditLogs(a.logs || []);
  };

  useEffect(() => {
    load();
  }, []);

  const createKey = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!keyName.trim()) return;
    const res = await apiRequest('/auth/api-keys', {
      method: 'POST',
      body: JSON.stringify({ name: keyName.trim() }),
    });
    setNewPlaintext(res.plaintext_key);
    setKeyName('');
    await load();
  };

  const revokeKey = async (id: string) => {
    await apiRequest(`/auth/api-keys/${id}`, { method: 'DELETE' });
    await load();
  };

  const saveRetention = async () => {
    const res = await apiRequest('/privacy/retention-policy', {
      method: 'PUT',
      body: JSON.stringify({ data_retention_days: retentionDays }),
    });
    setMsg(`Retention updated to ${res.data_retention_days} days (${res.deleted_expired_events} expired events purged).`);
    await load();
  };

  const clearDemo = async () => {
    const res = await apiRequest('/admin/demo-data/clear', { method: 'DELETE' });
    setMsg(`Removed ${res.customers_removed} labeled demo customer record(s).`);
  };

  return (
    <div>
      <PageHeader
        title="Privacy, DPDP Controls & Ingestion API Keys"
        description="Manage X-API-Key credentials for SDK event capture, retention policies aligned with India's DPDP framework, demo data cleanup, and immutable audit logs."
      />

      {msg && (
        <div className="mb-4 rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-2.5 text-xs text-emerald-800">
          {msg}
        </div>
      )}

      {newPlaintext && (
        <div className="mb-4 rounded-xl border border-amber-300 bg-amber-50 p-4 text-xs">
          <div className="font-semibold text-amber-900">Copy your new API key now (shown once):</div>
          <code className="mt-1 block rounded bg-white p-2 font-mono text-slate-900 border border-amber-200 select-all">
            {newPlaintext}
          </code>
        </div>
      )}

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <ChartCard title="Ingestion API Keys (X-API-Key)" subtitle="Used by retainiq-sdk.js and server-side POST /api/v1/events">
          <form onSubmit={createKey} className="mb-4 flex gap-2">
            <input
              value={keyName}
              onChange={(e) => setKeyName(e.target.value)}
              placeholder="e.g. Production Web App"
              className="flex-1 rounded-lg border border-slate-300 px-3 py-1.5 text-xs"
            />
            <button
              type="submit"
              className="inline-flex items-center gap-1 rounded-lg bg-indigo-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-indigo-500"
            >
              <Plus className="h-3.5 w-3.5" />
              Create Key
            </button>
          </form>

          <div className="space-y-2 text-xs">
            {keys.map((k) => (
              <div key={k.id} className="flex items-center justify-between rounded-lg bg-slate-50 px-3 py-2">
                <div>
                  <div className="flex items-center gap-2 font-medium text-slate-800">
                    <KeyRound className="h-3.5 w-3.5 text-slate-400" />
                    {k.name}
                    {!k.is_active && <Badge variant="danger">Revoked</Badge>}
                  </div>
                  <div className="font-mono text-[10px] text-slate-500">{k.key_prefix}</div>
                </div>
                {k.is_active && (
                  <button
                    onClick={() => revokeKey(k.id)}
                    className="rounded p-1.5 text-slate-400 hover:bg-rose-50 hover:text-rose-600"
                    title="Revoke key"
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                  </button>
                )}
              </div>
            ))}
          </div>
        </ChartCard>

        <ChartCard title="DPDP Retention & Demo Data Controls" subtitle="Automated event retention policy & demo hygiene">
          <div className="space-y-4 text-xs">
            <div>
              <label className="mb-1 block font-medium text-slate-700">Raw Event Retention Period (days)</label>
              <div className="flex gap-2">
                <input
                  type="number"
                  min={30}
                  max={3650}
                  value={retentionDays}
                  onChange={(e) => setRetentionDays(Number(e.target.value))}
                  className="w-32 rounded-lg border border-slate-300 px-3 py-1.5"
                />
                <button
                  onClick={saveRetention}
                  className="rounded-lg bg-slate-900 px-3 py-1.5 font-medium text-white hover:bg-slate-800"
                >
                  Apply & Purge Expired
                </button>
              </div>
            </div>

            <div className="border-t border-slate-100 pt-4">
              <div className="font-medium text-slate-700 mb-1 flex items-center gap-1.5">
                <ShieldCheck className="h-4 w-4 text-emerald-600" />
                Clear Labeled Synthetic Demo Dataset
              </div>
              <p className="text-slate-500 mb-2">
                Removes only records tagged <code className="font-mono">data_environment='demo'</code>. Live and Stripe test-mode records remain untouched.
              </p>
              <button
                onClick={clearDemo}
                className="rounded-lg border border-rose-300 bg-white px-3 py-1.5 font-medium text-rose-700 hover:bg-rose-50"
              >
                Clear Demo Data
              </button>
            </div>
          </div>
        </ChartCard>
      </div>

      <ChartCard title="Audit Log" subtitle="Sensitive operations recorded for security & compliance" className="mt-6">
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="border-b border-slate-200 text-slate-500">
              <tr>
                <th className="py-2 pr-3 font-medium">Action</th>
                <th className="py-2 pr-3 font-medium">Resource</th>
                <th className="py-2 pr-3 font-medium">Details</th>
                <th className="py-2 font-medium">Timestamp</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {auditLogs.map((a) => (
                <tr key={a.id}>
                  <td className="py-2 pr-3 font-mono text-[11px] text-indigo-700">{a.action}</td>
                  <td className="py-2 pr-3 text-slate-600">{a.resource_type}</td>
                  <td className="py-2 pr-3 font-mono text-[10px] text-slate-500 truncate max-w-md">
                    {JSON.stringify(a.details)}
                  </td>
                  <td className="py-2 text-slate-400 whitespace-nowrap">{formatDateTime(a.created_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </ChartCard>
    </div>
  );
};
