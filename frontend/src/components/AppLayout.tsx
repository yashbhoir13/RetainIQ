import React, { useState } from 'react';
import {
  Activity,
  BarChart3,
  BrainCircuit,
  CreditCard,
  Database,
  LayoutDashboard,
  Layers,
  Lightbulb,
  LogOut,
  Menu,
  MousePointerClick,
  Plug,
  Radio,
  ShieldCheck,
  Sparkles,
  Users,
  X,
} from 'lucide-react';
import { useAuth } from '../hooks/useAuth';

export type PageKey =
  | 'overview'
  | 'customers'
  | 'retention'
  | 'churn'
  | 'segmentation'
  | 'usage'
  | 'subscriptions'
  | 'recommendations'
  | 'live'
  | 'sources'
  | 'sql'
  | 'demo'
  | 'privacy';

const NAV_GROUPS: { label: string; items: { key: PageKey; title: string; icon: React.ReactNode; badge?: string }[] }[] = [
  {
    label: 'Intelligence',
    items: [
      { key: 'overview', title: 'Executive Overview', icon: <LayoutDashboard className="h-4 w-4" /> },
      { key: 'customers', title: 'Customer Intelligence', icon: <Users className="h-4 w-4" /> },
      { key: 'retention', title: 'Retention Analytics', icon: <BarChart3 className="h-4 w-4" /> },
      { key: 'churn', title: 'Churn Intelligence', icon: <BrainCircuit className="h-4 w-4" /> },
      { key: 'segmentation', title: 'Segmentation (RFM)', icon: <Layers className="h-4 w-4" /> },
    ],
  },
  {
    label: 'Product & Revenue',
    items: [
      { key: 'usage', title: 'Product Usage', icon: <MousePointerClick className="h-4 w-4" /> },
      { key: 'subscriptions', title: 'Subscriptions & MRR', icon: <CreditCard className="h-4 w-4" /> },
      { key: 'recommendations', title: 'Recommendations', icon: <Lightbulb className="h-4 w-4" /> },
    ],
  },
  {
    label: 'Data Platform',
    items: [
      { key: 'live', title: 'Live Activity', icon: <Radio className="h-4 w-4" />, badge: 'SSE' },
      { key: 'sources', title: 'Data Sources', icon: <Plug className="h-4 w-4" /> },
      { key: 'sql', title: 'SQL Analytics Lab', icon: <Database className="h-4 w-4" /> },
      { key: 'demo', title: 'PulseFlow Demo App', icon: <Sparkles className="h-4 w-4" />, badge: 'SDK' },
      { key: 'privacy', title: 'Privacy & API Keys', icon: <ShieldCheck className="h-4 w-4" /> },
    ],
  },
];

export const AppLayout: React.FC<{
  activePage: PageKey;
  onNavigate: (page: PageKey) => void;
  liveConnected: boolean;
  children: React.ReactNode;
}> = ({ activePage, onNavigate, liveConnected, children }) => {
  const { user, org, logout } = useAuth();
  const [mobileOpen, setMobileOpen] = useState(false);

  const sidebarContent = (
    <div className="flex h-full flex-col bg-slate-950 text-slate-300">
      <div className="flex items-center justify-between border-b border-slate-800/80 px-4 py-4">
        <div className="flex items-center gap-2.5">
          <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-indigo-600 text-white shadow-sm">
            <Activity className="h-4 w-4" />
          </div>
          <div>
            <div className="text-sm font-semibold text-white tracking-tight">RetainIQ</div>
            <div className="text-[10px] text-slate-400 truncate max-w-[140px]">
              {org?.name || 'Retention Platform'}
            </div>
          </div>
        </div>
        <button className="lg:hidden text-slate-400 hover:text-white" onClick={() => setMobileOpen(false)}>
          <X className="h-5 w-5" />
        </button>
      </div>

      <nav className="flex-1 overflow-y-auto px-3 py-4 space-y-5">
        {NAV_GROUPS.map((group) => (
          <div key={group.label}>
            <div className="mb-1.5 px-2.5 text-[10px] font-semibold uppercase tracking-wider text-slate-500">
              {group.label}
            </div>
            <div className="space-y-0.5">
              {group.items.map((item) => {
                const active = activePage === item.key;
                return (
                  <button
                    key={item.key}
                    onClick={() => {
                      onNavigate(item.key);
                      setMobileOpen(false);
                    }}
                    className={`flex w-full items-center justify-between rounded-lg px-2.5 py-2 text-left text-xs font-medium transition ${
                      active
                        ? 'bg-indigo-600 text-white shadow-sm'
                        : 'text-slate-300 hover:bg-slate-800/80 hover:text-white'
                    }`}
                  >
                    <span className="flex items-center gap-2.5 truncate">
                      {item.icon}
                      <span className="truncate">{item.title}</span>
                    </span>
                    {item.badge && (
                      <span
                        className={`rounded px-1.5 py-0.5 text-[9px] font-semibold ${
                          active ? 'bg-indigo-500 text-white' : 'bg-slate-800 text-indigo-300'
                        }`}
                      >
                        {item.badge}
                      </span>
                    )}
                  </button>
                );
              })}
            </div>
          </div>
        ))}
      </nav>

      <div className="border-t border-slate-800/80 p-3 space-y-2.5">
        <div className="flex items-center gap-2 rounded-lg bg-slate-900 px-2.5 py-2 text-[11px]">
          <span
            className={`h-2 w-2 rounded-full ${
              liveConnected ? 'bg-emerald-400 animate-pulse' : 'bg-slate-500'
            }`}
          />
          <span className="text-slate-300">
            {liveConnected ? 'Live stream active' : 'Stream reconnecting'}
          </span>
        </div>

        <div className="flex items-center justify-between px-1">
          <div className="min-w-0">
            <div className="truncate text-xs font-medium text-white">{user?.full_name}</div>
            <div className="truncate text-[10px] text-slate-400">
              {user?.role.toUpperCase()} · {user?.email}
            </div>
          </div>
          <button
            onClick={logout}
            title="Sign out"
            className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-800 hover:text-white"
          >
            <LogOut className="h-4 w-4" />
          </button>
        </div>
      </div>
    </div>
  );

  return (
    <div className="flex min-h-screen bg-slate-50">
      {/* Desktop Sidebar */}
      <aside className="hidden lg:fixed lg:inset-y-0 lg:flex lg:w-60 lg:flex-col">
        {sidebarContent}
      </aside>

      {/* Mobile Drawer */}
      {mobileOpen && (
        <div className="fixed inset-0 z-50 flex lg:hidden">
          <div className="fixed inset-0 bg-slate-900/60" onClick={() => setMobileOpen(false)} />
          <div className="relative z-10 w-64 max-w-[85vw]">{sidebarContent}</div>
        </div>
      )}

      {/* Main Content */}
      <div className="flex flex-1 flex-col lg:pl-60 min-w-0">
        <header className="sticky top-0 z-30 flex items-center justify-between border-b border-slate-200 bg-white/90 px-4 py-3 backdrop-blur lg:hidden">
          <button
            onClick={() => setMobileOpen(true)}
            className="rounded-lg p-1.5 text-slate-600 hover:bg-slate-100"
          >
            <Menu className="h-5 w-5" />
          </button>
          <span className="text-sm font-semibold text-slate-900">RetainIQ</span>
          <span
            className={`h-2.5 w-2.5 rounded-full ${liveConnected ? 'bg-emerald-500' : 'bg-slate-300'}`}
          />
        </header>

        <main className="flex-1 p-4 sm:p-6 lg:p-8 max-w-[1440px] w-full mx-auto">
          {children}
        </main>
      </div>
    </div>
  );
};
