import React from 'react';
import { Info } from 'lucide-react';

export const Badge: React.FC<{
  children: React.ReactNode;
  variant?: 'default' | 'success' | 'warning' | 'danger' | 'info' | 'purple' | 'outline';
  className?: string;
}> = ({ children, variant = 'default', className = '' }) => {
  const styles: Record<string, string> = {
    default: 'bg-slate-100 text-slate-700',
    success: 'bg-emerald-50 text-emerald-700 ring-1 ring-inset ring-emerald-600/20',
    warning: 'bg-amber-50 text-amber-700 ring-1 ring-inset ring-amber-600/20',
    danger: 'bg-rose-50 text-rose-700 ring-1 ring-inset ring-rose-600/20',
    info: 'bg-sky-50 text-sky-700 ring-1 ring-inset ring-sky-600/20',
    purple: 'bg-indigo-50 text-indigo-700 ring-1 ring-inset ring-indigo-600/20',
    outline: 'bg-white text-slate-600 ring-1 ring-inset ring-slate-200',
  };
  return (
    <span
      className={`inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-xs font-medium whitespace-nowrap ${styles[variant]} ${className}`}
    >
      {children}
    </span>
  );
};

export const KpiCard: React.FC<{
  label: string;
  value: string | number;
  sublabel?: string;
  formula?: string;
  accent?: 'default' | 'emerald' | 'rose' | 'indigo' | 'amber';
  icon?: React.ReactNode;
}> = ({ label, value, sublabel, formula, accent = 'default', icon }) => {
  const accentMap: Record<string, string> = {
    default: 'text-slate-900',
    emerald: 'text-emerald-700',
    rose: 'text-rose-700',
    indigo: 'text-indigo-700',
    amber: 'text-amber-700',
  };
  return (
    <div className="group relative rounded-xl border border-slate-200/80 bg-white p-4 shadow-sm transition hover:border-slate-300">
      <div className="flex items-start justify-between gap-2">
        <span className="text-xs font-medium text-slate-500">{label}</span>
        <div className="flex items-center gap-1.5">
          {formula && (
            <span title={`Formula: ${formula}`} className="cursor-help text-slate-400 hover:text-indigo-600">
              <Info className="h-3.5 w-3.5" />
            </span>
          )}
          {icon && <div className="text-slate-400">{icon}</div>}
        </div>
      </div>
      <div className={`mt-2 text-2xl font-semibold tracking-tight tabular-nums ${accentMap[accent]}`}>
        {value}
      </div>
      {sublabel && <div className="mt-1 text-xs text-slate-500">{sublabel}</div>}
      {formula && (
        <div className="mt-2 truncate border-t border-slate-100 pt-1.5 text-[10px] text-slate-400" title={formula}>
          {formula}
        </div>
      )}
    </div>
  );
};

export const ChartCard: React.FC<{
  title: string;
  subtitle?: string;
  action?: React.ReactNode;
  children: React.ReactNode;
  className?: string;
}> = ({ title, subtitle, action, children, className = '' }) => (
  <div className={`rounded-xl border border-slate-200/80 bg-white p-5 shadow-sm ${className}`}>
    <div className="mb-4 flex flex-wrap items-start justify-between gap-2">
      <div>
        <h3 className="text-sm font-semibold text-slate-900">{title}</h3>
        {subtitle && <p className="mt-0.5 text-xs text-slate-500">{subtitle}</p>}
      </div>
      {action}
    </div>
    {children}
  </div>
);

export const EmptyState: React.FC<{
  title: string;
  description: string;
  action?: React.ReactNode;
  icon?: React.ReactNode;
}> = ({ title, description, action, icon }) => (
  <div className="flex flex-col items-center justify-center rounded-xl border border-dashed border-slate-300 bg-white/70 px-6 py-12 text-center">
    {icon && <div className="mb-3 rounded-full bg-indigo-50 p-3 text-indigo-600">{icon}</div>}
    <h3 className="text-sm font-semibold text-slate-900">{title}</h3>
    <p className="mt-1 max-w-md text-xs text-slate-500">{description}</p>
    {action && <div className="mt-4">{action}</div>}
  </div>
);

export const EnvBadge: React.FC<{ env?: string; isTest?: boolean }> = ({ env, isTest }) => {
  if (env === 'demo') return <Badge variant="warning">DEMO</Badge>;
  if (env === 'test' || isTest) return <Badge variant="info">TEST</Badge>;
  if (env === 'historical') return <Badge variant="purple">HISTORICAL</Badge>;
  return <Badge variant="success">LIVE</Badge>;
};

export const PageHeader: React.FC<{
  title: string;
  description: string;
  actions?: React.ReactNode;
}> = ({ title, description, actions }) => (
  <div className="mb-6 flex flex-wrap items-end justify-between gap-4">
    <div>
      <h1 className="text-xl font-semibold tracking-tight text-slate-900">{title}</h1>
      <p className="mt-1 text-sm text-slate-500">{description}</p>
    </div>
    {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
  </div>
);

export function formatMoney(val: number): string {
  return new Intl.NumberFormat('en-US', {
    style: 'currency',
    currency: 'USD',
    maximumFractionDigits: val >= 1000 ? 0 : 2,
  }).format(val || 0);
}

export function formatDateTime(iso?: string | null): string {
  if (!iso) return '—';
  try {
    return new Date(iso).toLocaleString(undefined, {
      month: 'short',
      day: 'numeric',
      hour: '2-digit',
      minute: '2-digit',
    });
  } catch {
    return iso;
  }
}
