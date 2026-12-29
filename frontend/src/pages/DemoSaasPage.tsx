import React, { useEffect, useState } from 'react';
import { CheckCircle2, CreditCard, HelpCircle, LogIn, LogOut, Search, Sparkles, UserPlus, Workflow } from 'lucide-react';
import { Badge, PageHeader } from '../components/ui';
import { getToken } from '../services/api';

declare global {
  interface Window {
    RetainIQ: any;
  }
}

export const DemoSaasPage: React.FC = () => {
  const [actorId, setActorId] = useState('pulseflow_user_101');
  const [plan, setPlan] = useState('starter');
  const [consent, setConsent] = useState(true);
  const [searchText, setSearchText] = useState('');
  const [log, setLog] = useState<{ event: string; status: string; id: string; time: string }[]>([]);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (window.RetainIQ) {
      window.RetainIQ.init({
        endpoint: '/api/v1/events',
        authToken: getToken(),
        distinctId: actorId,
        source: 'pulseflow_demo_saas',
        dataEnvironment: 'production',
        consentGranted: consent,
      });
    }
  }, [actorId, consent]);

  const send = async (eventName: string, properties: Record<string, any> = {}, pageOrFeature?: string) => {
    setError(null);
    try {
      const res = await window.RetainIQ.track(eventName, { ...properties, plan, country: 'India' }, {
        page_or_feature: pageOrFeature,
        distinct_id: actorId,
      });
      setLog((prev) => [
        {
          event: eventName,
          status: res.status || 'sent',
          id: res.event_id || '—',
          time: new Date().toLocaleTimeString(),
        },
        ...prev,
      ].slice(0, 18));
    } catch (e: any) {
      setError(e.message || 'Failed to capture event');
    }
  };

  return (
    <div>
      <PageHeader
        title="PulseFlow — Instrumented Demo SaaS Website"
        description="First milestone live testbed! Every button below uses window.RetainIQ.track() to send real browser events to POST /api/v1/events, persists them in SQLAlchemy/PostgreSQL, and broadcasts them live over SSE."
        actions={<Badge variant="success"><Sparkles className="h-3 w-3" />SDK Instrumented</Badge>}
      />

      <div className="mb-5 flex flex-wrap items-center gap-4 rounded-xl border border-indigo-200 bg-indigo-50/60 p-4 text-xs">
        <div>
          <label className="block font-medium text-indigo-900 mb-1">Active Distinct / Customer ID</label>
          <input
            value={actorId}
            onChange={(e) => setActorId(e.target.value)}
            className="rounded-lg border border-indigo-200 bg-white px-3 py-1.5 font-mono text-xs text-slate-900"
          />
        </div>
        <div>
          <label className="block font-medium text-indigo-900 mb-1">Current Plan</label>
          <select
            value={plan}
            onChange={(e) => setPlan(e.target.value)}
            className="rounded-lg border border-indigo-200 bg-white px-3 py-1.5 text-xs text-slate-900"
          >
            <option value="free">free</option>
            <option value="starter">starter</option>
            <option value="pro">pro</option>
            <option value="enterprise">enterprise</option>
          </select>
        </div>
        <label className="mt-4 flex items-center gap-2 font-medium text-indigo-900 cursor-pointer">
          <input
            type="checkbox"
            checked={consent}
            onChange={(e) => {
              setConsent(e.target.checked);
              window.RetainIQ?.setConsent(e.target.checked);
            }}
          />
          DPDP Analytics Consent Granted
        </label>
      </div>

      {error && (
        <div className="mb-4 rounded-lg border border-rose-200 bg-rose-50 px-4 py-2 text-xs text-rose-700">
          {error}
        </div>
      )}

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
        <div className="lg:col-span-2 grid grid-cols-1 gap-3 sm:grid-cols-2">
          <button
            onClick={() => send('user_signed_up', { acquisition_source: 'organic_search' }, '/signup')}
            className="flex items-center gap-3 rounded-xl border border-slate-200 bg-white p-4 text-left hover:border-indigo-400 hover:bg-indigo-50/30 transition shadow-sm"
          >
            <UserPlus className="h-5 w-5 text-indigo-600" />
            <div>
              <div className="text-sm font-semibold text-slate-900">Sign Up</div>
              <div className="text-xs text-slate-500">Emits <code className="font-mono">user_signed_up</code></div>
            </div>
          </button>

          <button
            onClick={() => send('user_logged_in', {}, '/login')}
            className="flex items-center gap-3 rounded-xl border border-slate-200 bg-white p-4 text-left hover:border-indigo-400 hover:bg-indigo-50/30 transition shadow-sm"
          >
            <LogIn className="h-5 w-5 text-emerald-600" />
            <div>
              <div className="text-sm font-semibold text-slate-900">Log In</div>
              <div className="text-xs text-slate-500">Emits <code className="font-mono">user_logged_in</code></div>
            </div>
          </button>

          <button
            onClick={() => send('feature_used', { feature: 'workflow_builder' }, 'workflow_builder')}
            className="flex items-center gap-3 rounded-xl border border-slate-200 bg-white p-4 text-left hover:border-indigo-400 hover:bg-indigo-50/30 transition shadow-sm"
          >
            <Workflow className="h-5 w-5 text-violet-600" />
            <div>
              <div className="text-sm font-semibold text-slate-900">Use Workflow Builder</div>
              <div className="text-xs text-slate-500">Emits <code className="font-mono">feature_used</code></div>
            </div>
          </button>

          <button
            onClick={() => send('feature_used', { feature: 'api_keys' }, 'api_keys')}
            className="flex items-center gap-3 rounded-xl border border-slate-200 bg-white p-4 text-left hover:border-indigo-400 hover:bg-indigo-50/30 transition shadow-sm"
          >
            <CheckCircle2 className="h-5 w-5 text-sky-600" />
            <div>
              <div className="text-sm font-semibold text-slate-900">Manage API Keys</div>
              <div className="text-xs text-slate-500">Emits <code className="font-mono">feature_used (api_keys)</code></div>
            </div>
          </button>

          <div className="sm:col-span-2 flex items-center gap-2 rounded-xl border border-slate-200 bg-white p-3 shadow-sm">
            <Search className="h-4 w-4 text-slate-400" />
            <input
              value={searchText}
              onChange={(e) => setSearchText(e.target.value)}
              placeholder="Search PulseFlow products..."
              className="flex-1 text-xs focus:outline-none"
            />
            <button
              onClick={() => send('product_searched', { query: searchText || 'retention playbook' }, 'global_search')}
              className="rounded-lg bg-slate-900 px-3 py-1.5 text-xs font-medium text-white hover:bg-slate-800"
            >
              Search
            </button>
          </div>

          <button
            onClick={() => send('subscription_viewed', {}, '/billing')}
            className="flex items-center gap-3 rounded-xl border border-slate-200 bg-white p-4 text-left hover:border-indigo-400 shadow-sm"
          >
            <CreditCard className="h-5 w-5 text-amber-600" />
            <div>
              <div className="text-sm font-semibold text-slate-900">View Billing Plans</div>
              <div className="text-xs text-slate-500">Emits <code className="font-mono">subscription_viewed</code></div>
            </div>
          </button>

          <button
            onClick={() => {
              setPlan('pro');
              send('subscription_upgraded', { from_plan: plan, to_plan: 'pro' }, '/billing');
            }}
            className="flex items-center gap-3 rounded-xl border border-emerald-200 bg-emerald-50/60 p-4 text-left hover:border-emerald-400 shadow-sm"
          >
            <Sparkles className="h-5 w-5 text-emerald-600" />
            <div>
              <div className="text-sm font-semibold text-emerald-900">Upgrade to Pro</div>
              <div className="text-xs text-emerald-700">Emits <code className="font-mono">subscription_upgraded</code></div>
            </div>
          </button>

          <button
            onClick={() => send('support_page_opened', { title: 'Billing Troubleshooting' }, 'help_center')}
            className="flex items-center gap-3 rounded-xl border border-slate-200 bg-white p-4 text-left hover:border-amber-400 shadow-sm"
          >
            <HelpCircle className="h-5 w-5 text-amber-600" />
            <div>
              <div className="text-sm font-semibold text-slate-900">Open Support Page</div>
              <div className="text-xs text-slate-500">Emits <code className="font-mono">support_page_opened</code></div>
            </div>
          </button>

          <button
            onClick={() => send('user_logged_out', {}, '/logout')}
            className="flex items-center gap-3 rounded-xl border border-slate-200 bg-white p-4 text-left hover:border-slate-400 shadow-sm"
          >
            <LogOut className="h-5 w-5 text-slate-600" />
            <div>
              <div className="text-sm font-semibold text-slate-900">Log Out</div>
              <div className="text-xs text-slate-500">Emits <code className="font-mono">user_logged_out</code></div>
            </div>
          </button>
        </div>

        <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
          <h3 className="text-sm font-semibold text-slate-900 mb-3">SDK Dispatch Log</h3>
          <div className="space-y-2 max-h-96 overflow-y-auto text-xs">
            {log.map((item, idx) => (
              <div key={idx} className="rounded-lg bg-slate-50 p-2.5">
                <div className="flex items-center justify-between">
                  <span className="font-mono font-medium text-indigo-700">{item.event}</span>
                  <Badge variant={item.status === 'accepted' ? 'success' : 'warning'}>{item.status}</Badge>
                </div>
                <div className="mt-1 flex items-center justify-between text-[10px] text-slate-400 font-mono">
                  <span className="truncate max-w-[160px]">{item.id}</span>
                  <span>{item.time}</span>
                </div>
              </div>
            ))}
            {log.length === 0 && (
              <p className="py-8 text-center text-slate-400">
                Click any interaction button to send real events through RetainIQ&apos;s ingestion API.
              </p>
            )}
          </div>
        </div>
      </div>
    </div>
  );
};
