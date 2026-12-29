import React, { useEffect, useState } from 'react';
import { Database, Play, ShieldCheck } from 'lucide-react';
import { Badge, ChartCard, PageHeader } from '../components/ui';
import { apiRequest } from '../services/api';

export const SqlAnalyticsLabPage: React.FC = () => {
  const [meta, setMeta] = useState<any>(null);
  const [query, setQuery] = useState(
    'SELECT segment_name, customer_count, retention_rate_pct, churned_count, total_monetary_value\nFROM vw_segment_performance\nORDER BY retention_rate_pct ASC;'
  );
  const [result, setResult] = useState<any>(null);
  const [error, setError] = useState<string | null>(null);
  const [running, setRunning] = useState(false);

  useEffect(() => {
    apiRequest('/sql-lab/meta').then(setMeta).catch(() => {});
  }, []);

  const runQuery = async (sqlOverride?: string) => {
    const q = sqlOverride ?? query;
    setRunning(true);
    setError(null);
    try {
      const res = await apiRequest('/sql-lab/execute', {
        method: 'POST',
        body: JSON.stringify({ query: q, limit: 200 }),
      });
      setResult(res);
    } catch (e: any) {
      setResult(null);
      setError(e.message);
    } finally {
      setRunning(false);
    }
  };

  return (
    <div>
      <PageHeader
        title="SQL Analytics Lab"
        description="Safe, read-only SQL workspace strictly scoped to your organization and approved analytical views."
        actions={
          <Badge variant="success">
            <ShieldCheck className="h-3 w-3" />
            Read-only · Org Isolated
          </Badge>
        }
      />

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-4">
        <div className="space-y-4">
          <ChartCard title="Approved Views" subtitle="Only these views may be queried">
            <div className="space-y-1.5">
              {(meta?.approved_views || []).map((v: string) => (
                <button
                  key={v}
                  onClick={() => setQuery(`SELECT * FROM ${v} LIMIT 50;`)}
                  className="flex w-full items-center gap-2 rounded-lg bg-slate-50 px-2.5 py-1.5 text-left font-mono text-[11px] text-slate-700 hover:bg-indigo-50 hover:text-indigo-700"
                >
                  <Database className="h-3 w-3 shrink-0" />
                  <span className="truncate">{v}</span>
                </button>
              ))}
            </div>
          </ChartCard>

          <ChartCard title="Business Questions" subtitle="Click to load & execute">
            <div className="space-y-2">
              {(meta?.sample_questions || []).map((q: any) => (
                <button
                  key={q.id}
                  onClick={() => {
                    setQuery(q.sql);
                    runQuery(q.sql);
                  }}
                  className="w-full rounded-lg border border-slate-200 p-2.5 text-left text-xs text-slate-700 hover:border-indigo-300 hover:bg-indigo-50/40"
                >
                  {q.title}
                </button>
              ))}
            </div>
          </ChartCard>
        </div>

        <div className="lg:col-span-3 space-y-4">
          <div className="rounded-xl border border-slate-200 bg-slate-950 p-4 shadow-sm">
            <textarea
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              rows={7}
              spellCheck={false}
              className="w-full resize-y bg-transparent font-mono text-xs text-emerald-300 focus:outline-none"
            />
            <div className="mt-3 flex items-center justify-between border-t border-slate-800 pt-3">
              <span className="text-[11px] text-slate-400">
                DDL/DML blocked (DROP, DELETE, UPDATE, INSERT, ALTER, PRAGMA rejected) · Max 1,000 rows
              </span>
              <button
                onClick={() => runQuery()}
                disabled={running}
                className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-4 py-1.5 text-xs font-medium text-white hover:bg-indigo-500 disabled:opacity-60"
              >
                <Play className="h-3.5 w-3.5" />
                {running ? 'Running...' : 'Run SELECT Query'}
              </button>
            </div>
          </div>

          {error && (
            <div className="rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-xs text-rose-800">
              {error}
            </div>
          )}

          {result && (
            <ChartCard
              title={`Results (${result.row_count} rows)`}
              subtitle={`Executed in ${result.execution_time_ms} ms · Tenant isolation enforced`}
            >
              <div className="overflow-x-auto max-h-96">
                <table className="w-full text-left text-xs">
                  <thead className="sticky top-0 bg-slate-50 border-b border-slate-200 text-slate-600">
                    <tr>
                      {result.columns.map((col: string) => (
                        <th key={col} className="px-3 py-2 font-mono text-[11px] font-medium whitespace-nowrap">
                          {col}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {result.rows.map((row: any, idx: number) => (
                      <tr key={idx} className="hover:bg-slate-50">
                        {result.columns.map((col: string) => (
                          <td key={col} className="px-3 py-2 font-mono text-[11px] text-slate-800 whitespace-nowrap">
                            {row[col] === null || row[col] === undefined ? '—' : String(row[col])}
                          </td>
                        ))}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </ChartCard>
          )}
        </div>
      </div>
    </div>
  );
};
