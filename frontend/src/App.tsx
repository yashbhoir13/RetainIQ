import React, { useState } from 'react';
import { AppLayout, PageKey } from './components/AppLayout';
import { AuthProvider, useAuth } from './hooks/useAuth';
import { FiltersProvider } from './hooks/useFilters';
import { useLiveEvents } from './hooks/useLiveEvents';
import { ChurnIntelligencePage } from './pages/ChurnIntelligencePage';
import { CustomerIntelligencePage } from './pages/CustomerIntelligencePage';
import { DataSourcesPage } from './pages/DataSourcesPage';
import { DemoSaasPage } from './pages/DemoSaasPage';
import { ExecutiveOverviewPage } from './pages/ExecutiveOverviewPage';
import { LiveActivityPage } from './pages/LiveActivityPage';
import { LoginPage } from './pages/LoginPage';
import { PrivacySettingsPage } from './pages/PrivacySettingsPage';
import { ProductUsagePage } from './pages/ProductUsagePage';
import { RecommendationsPage } from './pages/RecommendationsPage';
import { RetentionAnalyticsPage } from './pages/RetentionAnalyticsPage';
import { SegmentationPage } from './pages/SegmentationPage';
import { SqlAnalyticsLabPage } from './pages/SqlAnalyticsLabPage';
import { SubscriptionAnalyticsPage } from './pages/SubscriptionAnalyticsPage';

const Shell: React.FC = () => {
  const { user, loading } = useAuth();
  const [activePage, setActivePage] = useState<PageKey>('overview');
  const { events, connected, setEvents } = useLiveEvents(Boolean(user));

  if (loading) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-slate-50 text-sm text-slate-500">
        Loading RetainIQ...
      </div>
    );
  }

  if (!user) {
    return <LoginPage />;
  }

  const renderPage = () => {
    switch (activePage) {
      case 'overview':
        return <ExecutiveOverviewPage onNavigate={setActivePage} />;
      case 'customers':
        return <CustomerIntelligencePage />;
      case 'retention':
        return <RetentionAnalyticsPage />;
      case 'churn':
        return <ChurnIntelligencePage />;
      case 'segmentation':
        return <SegmentationPage />;
      case 'usage':
        return <ProductUsagePage />;
      case 'subscriptions':
        return <SubscriptionAnalyticsPage />;
      case 'recommendations':
        return <RecommendationsPage />;
      case 'live':
        return (
          <LiveActivityPage
            events={events}
            connected={connected}
            onRefresh={setEvents}
            onNavigate={setActivePage}
          />
        );
      case 'sources':
        return <DataSourcesPage />;
      case 'sql':
        return <SqlAnalyticsLabPage />;
      case 'demo':
        return <DemoSaasPage />;
      case 'privacy':
        return <PrivacySettingsPage />;
      default:
        return <ExecutiveOverviewPage onNavigate={setActivePage} />;
    }
  };

  return (
    <AppLayout activePage={activePage} onNavigate={setActivePage} liveConnected={connected}>
      {renderPage()}
    </AppLayout>
  );
};

export default function App() {
  return (
    <AuthProvider>
      <FiltersProvider>
        <Shell />
      </FiltersProvider>
    </AuthProvider>
  );
}
