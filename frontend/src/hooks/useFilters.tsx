import React, { createContext, useContext, useState } from 'react';
import { FilterState } from '../types';

const DEFAULT_FILTERS: FilterState = {
  data_env: 'all',
  plan: 'all',
  segment: 'all',
  source: 'all',
  country: 'all',
  status: 'all',
  date_from: '',
  date_to: '',
};

interface FiltersContextValue {
  filters: FilterState;
  setFilter: <K extends keyof FilterState>(key: K, value: FilterState[K]) => void;
  resetFilters: () => void;
  availableOptions: {
    plans: string[];
    segments: string[];
    sources: string[];
    countries: string[];
    statuses: string[];
    environments: string[];
  };
  setAvailableOptions: React.Dispatch<
    React.SetStateAction<{
      plans: string[];
      segments: string[];
      sources: string[];
      countries: string[];
      statuses: string[];
      environments: string[];
    }>
  >;
}

const FiltersContext = createContext<FiltersContextValue | null>(null);

export const FiltersProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [filters, setFilters] = useState<FilterState>(DEFAULT_FILTERS);
  const [availableOptions, setAvailableOptions] = useState({
    plans: [] as string[],
    segments: [] as string[],
    sources: [] as string[],
    countries: [] as string[],
    statuses: [] as string[],
    environments: [] as string[],
  });

  const setFilter = <K extends keyof FilterState>(key: K, value: FilterState[K]) => {
    setFilters((prev) => ({ ...prev, [key]: value }));
  };

  const resetFilters = () => setFilters(DEFAULT_FILTERS);

  return (
    <FiltersContext.Provider
      value={{ filters, setFilter, resetFilters, availableOptions, setAvailableOptions }}
    >
      {children}
    </FiltersContext.Provider>
  );
};

export function useFilters() {
  const ctx = useContext(FiltersContext);
  if (!ctx) throw new Error('useFilters must be used inside FiltersProvider');
  return ctx;
}
