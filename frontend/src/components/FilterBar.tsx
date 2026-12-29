import React from 'react';
import { Filter, RotateCcw } from 'lucide-react';
import { useFilters } from '../hooks/useFilters';

export const FilterBar: React.FC<{ compact?: boolean }> = ({ compact = false }) => {
  const { filters, setFilter, resetFilters, availableOptions } = useFilters();
  const selectCls =
    'rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs text-slate-700 shadow-sm focus:border-indigo-500 focus:outline-none focus:ring-1 focus:ring-indigo-500';

  const hasActive =
    filters.data_env !== 'all' ||
    filters.plan !== 'all' ||
    filters.segment !== 'all' ||
    filters.source !== 'all' ||
    filters.country !== 'all' ||
    filters.status !== 'all' ||
    filters.date_from !== '' ||
    filters.date_to !== '';

  return (
    <div className="mb-5 flex flex-wrap items-center gap-2 rounded-xl border border-slate-200/80 bg-white px-3.5 py-2.5 shadow-sm">
      <div className="mr-1 flex items-center gap-1.5 text-xs font-medium text-slate-500">
        <Filter className="h-3.5 w-3.5" />
        Filters
      </div>

      <select
        className={selectCls}
        value={filters.data_env}
        onChange={(e) => setFilter('data_env', e.target.value)}
        aria-label="Data Environment"
      >
        <option value="all">All environments</option>
        <option value="production">Live (Production)</option>
        <option value="test">Test mode</option>
        <option value="demo">Demo dataset</option>
      </select>

      <select
        className={selectCls}
        value={filters.plan}
        onChange={(e) => setFilter('plan', e.target.value)}
        aria-label="Subscription Plan"
      >
        <option value="all">All plans</option>
        {availableOptions.plans.map((p) => (
          <option key={p} value={p}>
            {p}
          </option>
        ))}
      </select>

      <select
        className={selectCls}
        value={filters.segment}
        onChange={(e) => setFilter('segment', e.target.value)}
        aria-label="Customer Segment"
      >
        <option value="all">All segments</option>
        {availableOptions.segments.map((s) => (
          <option key={s} value={s}>
            {s}
          </option>
        ))}
      </select>

      {!compact && (
        <>
          <select
            className={selectCls}
            value={filters.source}
            onChange={(e) => setFilter('source', e.target.value)}
            aria-label="Acquisition Source"
          >
            <option value="all">All sources</option>
            {availableOptions.sources.map((s) => (
              <option key={s} value={s}>
                {s}
              </option>
            ))}
          </select>

          <select
            className={selectCls}
            value={filters.country}
            onChange={(e) => setFilter('country', e.target.value)}
            aria-label="Country"
          >
            <option value="all">All countries</option>
            {availableOptions.countries.map((c) => (
              <option key={c} value={c}>
                {c}
              </option>
            ))}
          </select>

          <select
            className={selectCls}
            value={filters.status}
            onChange={(e) => setFilter('status', e.target.value)}
            aria-label="Customer Status"
          >
            <option value="all">All statuses</option>
            {availableOptions.statuses.map((st) => (
              <option key={st} value={st}>
                {st}
              </option>
            ))}
          </select>

          <input
            type="date"
            className={selectCls}
            value={filters.date_from}
            onChange={(e) => setFilter('date_from', e.target.value)}
            aria-label="From date"
          />
          <input
            type="date"
            className={selectCls}
            value={filters.date_to}
            onChange={(e) => setFilter('date_to', e.target.value)}
            aria-label="To date"
          />
        </>
      )}

      {hasActive && (
        <button
          onClick={resetFilters}
          className="ml-auto inline-flex items-center gap-1 rounded-lg px-2.5 py-1.5 text-xs font-medium text-slate-600 hover:bg-slate-100"
        >
          <RotateCcw className="h-3 w-3" />
          Reset
        </button>
      )}
    </div>
  );
};
