import React, { useEffect, useState } from 'react';
import { AlertCircle, BrainCircuit, Play, RefreshCw } from 'lucide-react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { FilterBar } from '../components/FilterBar';
import { Badge, ChartCard, PageHeader, formatDateTime, formatMoney } from '../components/ui';
import { useFilters } from '../hooks/useFilters';
import { apiRequest, buildQuery } from '../services/api';

export const ChurnIntelligencePage: React.FC = () => {
  const { filters } = useFilters();
  const [data, setData] = useState<any>(null);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);

  const load = async () => {
    const res = await apiRequest(`/ml/overview${buildQuery({ data_env: filters.data_env })}`);
    setData(res);
  };

  useEffect(() => {
    load();
  }, [filters.data_env]);

  const handleTrain = async () => {
    setBusy(true);
    setMsg(null);
    try {
      const res = await apiRequest('/ml/train-baseline', { method: 'POST' });
      setMsg(`Trained baseline models on ${res.dataset_source}. Active: ${res.active_model}`);
      await load();
    } catch (e: any) {
      setMsg(e.message);
    } finally {
      setBusy(false);
    }
  };

  const handlePredict = async () => {
    setBusy(true);
    setMsg(null);
    try {
      const res = await apiRequest(`/ml/predict${buildQuery({ data_env: filters.data_env })}`, {
        method: 'POST',
      });
      setMsg(`Scored ${res.scored_customers} customers with ${res.model_version_tag}`);
      await load();
    } catch (e: any) {
      setMsg(e.message);
    } finally {
      setBusy(false);
    }
  };

  const importanceData = Object.entries(data?.active_model?.feature_importance || {})
    .slice(0, 8)
    .map(([k, v]) => ({ feature: k.replace(/_/g, ' '), weight: Number(v) }));

  const riskColors: Record<string, string> = { Low: '#10b981', Medium: '#f59e0b', High: '#f43f5e' };

  return (
    <div>
      <PageHeader
        title="Churn Intelligence (ML)"
        description="Leakage-safe churn risk estimation, baseline model evaluation, and explainable risk drivers."
        actions={
          <>
            <button
              onClick={handleTrain}
              disabled={busy}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-60"
            >
              <BrainCircuit className="h-3.5 w-3.5" />
              Train Historical Baseline
            </button>
            <button
              onClick={handlePredict}
              disabled={busy}
              className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-indigo-500 disabled:opacity-60"
            >
              <Play className="h-3.5 w-3.5" />
              Score Eligible Customers
            </button>
          </>
        }
      />

      <FilterBar compact />

      <div className="mb-5 flex items-start gap-2.5 rounded-xl border border-amber-200 bg-amber-50/80 px-4 py-3 text-xs text-amber-900">
        <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-amber-600" />
        <div>
          <strong>Important Model Disclaimer:</strong> {data?.disclaimer} Historical benchmark training data is strictly
          isolated from live customer events. Production-domain readiness:{' '}
          <strong>
            {data?.readiness?.live_customers ?? 0}/{data?.readiness?.required_live_customers ?? 200}
          </strong>{' '}
          live customers,{' '}
          <strong>
            {data?.readiness?.verified_churn_outcomes ?? 0}/{data?.readiness?.required_verified_churn ?? 30}
          </strong>{' '}
          verified churn labels.
        </div>
      </div>

      {msg && (
        <div className="mb-4 rounded-lg border border-indigo-200 bg-indigo-50 px-4 py-2 text-xs text-indigo-800">
          {msg}
        </div>
      )}

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
        <ChartCard title="Risk Category Distribution" subtitle="Latest model-estimated churn risk tier">
          <div className="h-56">
            <ResponsiveContainer width="100%" height="100%">
              <PieChart>
                <Pie
                  data={(data?.risk_distribution || []).filter((r: any) => r.count > 0)}
                  dataKey="count"
                  nameKey="category"
                  cx="50%"
                  cy="50%"
                  innerRadius={45}
                  outerRadius={75}
                >
                  {(data?.risk_distribution || [])
                    .filter((r: any) => r.count > 0)
                    .map((r: any) => (
                      <Cell key={r.category} fill={riskColors[r.category] || '#94a3b8'} />
                    ))}
                </Pie>
                <Tooltip />
              </PieChart>
            </ResponsiveContainer>
          </div>
          <div className="mt-2 flex justify-center gap-4 text-xs">
            {(data?.risk_distribution || []).map((r: any) => (
              <span key={r.category} className="flex items-center gap-1.5">
                <span className="h-2.5 w-2.5 rounded-full" style={{ backgroundColor: riskColors[r.category] }} />
                {r.category}: <strong>{r.count}</strong>
              </span>
            ))}
          </div>
        </ChartCard>

        <ChartCard
          title="Feature Importance"
          subtitle={
            data?.active_model
              ? `Active: ${data.active_model.version_tag} (${data.active_model.validation_strategy})`
              : 'Train baseline model to view importance'
          }
          className="lg:col-span-2"
        >
          <div className="h-64">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={importanceData} layout="vertical">
                <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                <XAxis type="number" tick={{ fontSize: 11 }} />
                <YAxis type="category" dataKey="feature" width={150} tick={{ fontSize: 10 }} />
                <Tooltip />
                <Bar dataKey="weight" fill="#4f46e5" radius={[0, 4, 4, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </ChartCard>
      </div>

      {/* Model Evaluations */}
      <ChartCard
        title="Model Evaluation Benchmarks (Time-Aware Chronological Holdout)"
        subtitle="Precision, Recall, F1, ROC-AUC, PR-AUC, and Confusion Matrix on held-out historical cohort"
        className="mt-6"
      >
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="border-b border-slate-200 text-slate-500">
              <tr>
                <th className="py-2 pr-3 font-medium">Model Version</th>
                <th className="py-2 pr-3 font-medium">Algorithm</th>
                <th className="py-2 pr-3 font-medium">Dataset</th>
                <th className="py-2 pr-3 font-medium">Precision</th>
                <th className="py-2 pr-3 font-medium">Recall</th>
                <th className="py-2 pr-3 font-medium">F1</th>
                <th className="py-2 pr-3 font-medium">ROC-AUC</th>
                <th className="py-2 pr-3 font-medium">PR-AUC</th>
                <th className="py-2 font-medium">Confusion Matrix</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {(data?.models || []).map((m: any) => (
                <tr key={m.id}>
                  <td className="py-2.5 pr-3 font-mono text-[11px]">
                    {m.version_tag}{' '}
                    {m.is_active && (
                      <Badge variant="success" className="ml-1">
                        Active
                      </Badge>
                    )}
                  </td>
                  <td className="py-2.5 pr-3 capitalize">{m.algorithm.replace('_', ' ')}</td>
                  <td className="py-2.5 pr-3 text-slate-500">{m.dataset_source}</td>
                  <td className="py-2.5 pr-3 tabular-nums">{m.evaluation?.precision ?? '—'}</td>
                  <td className="py-2.5 pr-3 tabular-nums">{m.evaluation?.recall ?? '—'}</td>
                  <td className="py-2.5 pr-3 tabular-nums">{m.evaluation?.f1_score ?? '—'}</td>
                  <td className="py-2.5 pr-3 font-semibold text-indigo-700 tabular-nums">
                    {m.evaluation?.roc_auc ?? '—'}
                  </td>
                  <td className="py-2.5 pr-3 tabular-nums">{m.evaluation?.pr_auc ?? '—'}</td>
                  <td className="py-2.5 font-mono text-[11px] text-slate-600">
                    {m.evaluation?.confusion_matrix
                      ? JSON.stringify(m.evaluation.confusion_matrix)
                      : '—'}
                  </td>
                </tr>
              ))}
              {(!data?.models || data.models.length === 0) && (
                <tr>
                  <td colSpan={9} className="py-8 text-center text-slate-400">
                    No models trained yet. Click &ldquo;Train Historical Baseline&rdquo; above.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </ChartCard>

      {/* Customer Risk Table */}
      <ChartCard
        title="At-Risk Customer Estimates"
        subtitle="Model-estimated probabilities with top contributing features and data completeness"
        className="mt-6"
      >
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="border-b border-slate-200 text-slate-500">
              <tr>
                <th className="py-2 pr-3 font-medium">Customer</th>
                <th className="py-2 pr-3 font-medium">Plan / MRR</th>
                <th className="py-2 pr-3 font-medium">Probability</th>
                <th className="py-2 pr-3 font-medium">Category</th>
                <th className="py-2 pr-3 font-medium">Top Contributing Factors</th>
                <th className="py-2 pr-3 font-medium">Completeness</th>
                <th className="py-2 font-medium">Model / Time</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {(data?.predictions || []).slice(0, 40).map((p: any) => (
                <tr key={p.customer_id} className="hover:bg-slate-50">
                  <td className="py-2.5 pr-3 font-medium text-slate-900">{p.display_name}</td>
                  <td className="py-2.5 pr-3 capitalize">
                    {p.plan} · {formatMoney(p.mrr_amount)}
                  </td>
                  <td className="py-2.5 pr-3 font-semibold tabular-nums">
                    {Math.round(p.churn_probability * 100)}%
                  </td>
                  <td className="py-2.5 pr-3">
                    <Badge
                      variant={
                        p.risk_category === 'High'
                          ? 'danger'
                          : p.risk_category === 'Medium'
                          ? 'warning'
                          : 'success'
                      }
                    >
                      {p.risk_category}
                    </Badge>
                  </td>
                  <td className="py-2.5 pr-3 text-[11px] text-slate-600 max-w-xs">
                    {(p.contributing_features || [])
                      .slice(0, 2)
                      .map((f: any) => `${f.label}: ${f.value}`)
                      .join(' · ')}
                  </td>
                  <td className="py-2.5 pr-3 tabular-nums">
                    {Math.round((p.data_completeness || 0) * 100)}%
                  </td>
                  <td className="py-2.5 text-[10px] text-slate-400">
                    <div className="font-mono">{p.model_version_tag}</div>
                    <div>{formatDateTime(p.predicted_at)}</div>
                  </td>
                </tr>
              ))}
              {(!data?.predictions || data.predictions.length === 0) && (
                <tr>
                  <td colSpan={7} className="py-8 text-center text-slate-400">
                    No customer predictions yet. Click &ldquo;Score Eligible Customers&rdquo;.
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
