import React, { useState } from 'react';
import { Radio, RefreshCw, Sparkles } from 'lucide-react';
import { PageKey } from '../components/AppLayout';
import { Badge, EnvBadge, PageHeader, formatDateTime } from '../components/ui';
import { apiRequest } from '../services/api';
import { LiveEventItem } from '../types';

export const LiveActivityPage: React.FC<{
  events: LiveEventItem[];
  connected: boolean;
  onRefresh: (items: LiveEventItem[]) => void;
  onNavigate: (page: PageKey) => void;
}> = ({ events, connected, onRefresh, onNavigate }) => {
  const [filterName, setFilterName] = useState('');

  const manualRefresh = async () => {
    const res = await apiRequest('/events/recent?limit=60');
    onRefresh(res.events || []);
  };

  const filtered = events.filter((e) => {
    if (!filterName.trim()) return true;
    const q = filterName.toLowerCase();
    return (
      e.event_name.toLowerCase().includes(q) ||
      e.distinct_id.toLowerCase().includes(q) ||
      (e.source || '').toLowerCase().includes(q)
    );
  });

  return (
    <div>
      <PageHeader
        title="Live Activity Stream"
        description="Real-time incoming customer events streamed via Server-Sent Events (SSE) as soon as FastAPI persists them."
        actions={
          <>
            <Badge variant={connected ? 'success' : 'warning'}>
              <Radio className="h-3 w-3" />
              {connected ? 'SSE Connected' : 'Connecting...'}
            </Badge>
            <button
              onClick={manualRefresh}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
            >
              <RefreshCw className="h-3.5 w-3.5" />
              Reload
            </button>
            <button
              onClick={() => onNavigate('demo')}
              className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-indigo-500"
            >
              <Sparkles className="h-3.5 w-3.5" />
              Trigger Live Event
            </button>
          </>
        }
      />

      <div className="mb-4">
        <input
          value={filterName}
          onChange={(e) => setFilterName(e.target.value)}
          placeholder="Filter stream by event name, customer distinct ID, or source..."
          className="w-full max-w-md rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs shadow-sm focus:border-indigo-500 focus:outline-none"
        />
      </div>

      <div className="overflow-hidden rounded-xl border border-slate-200 bg-white shadow-sm">
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="bg-slate-50 text-slate-500 border-b border-slate-200">
              <tr>
                <th className="px-4 py-3 font-medium">Event ID</th>
                <th className="px-4 py-3 font-medium">Customer / Distinct ID</th>
                <th className="px-4 py-3 font-medium">Event Type</th>
                <th className="px-4 py-3 font-medium">Page / Feature</th>
                <th className="px-4 py-3 font-medium">Source</th>
                <th className="px-4 py-3 font-medium">Env</th>
                <th className="px-4 py-3 font-medium">Status</th>
                <th className="px-4 py-3 font-medium">Timestamp</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {filtered.map((ev) => (
                <tr key={ev.event_id} className="hover:bg-slate-50">
                  <td className="px-4 py-2.5 font-mono text-[10px] text-slate-500 max-w-[140px] truncate">
                    {ev.event_id}
                  </td>
                  <td className="px-4 py-2.5 font-mono text-[11px] text-slate-800">{ev.distinct_id}</td>
                  <td className="px-4 py-2.5">
                    <Badge variant="purple">{ev.event_name}</Badge>
                  </td>
                  <td className="px-4 py-2.5 text-slate-600">{ev.page_or_feature || '—'}</td>
                  <td className="px-4 py-2.5 text-slate-600">{ev.source}</td>
                  <td className="px-4 py-2.5">
                    <EnvBadge env={ev.data_environment} isTest={ev.is_test_data} />
                  </td>
                  <td className="px-4 py-2.5">
                    <Badge variant="success">{ev.processing_status}</Badge>
                  </td>
                  <td className="px-4 py-2.5 text-slate-400 whitespace-nowrap">
                    {formatDateTime(ev.event_timestamp)}
                  </td>
                </tr>
              ))}
              {filtered.length === 0 && (
                <tr>
                  <td colSpan={8} className="py-10 text-center text-slate-400">
                    Waiting for events... Open &ldquo;PulseFlow Demo App&rdquo; to fire real browser events.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
};
