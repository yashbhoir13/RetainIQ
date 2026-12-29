export interface User {
  id: string;
  org_id: string;
  email: string;
  full_name: string;
  role: 'admin' | 'analyst' | 'viewer' | string;
  is_active: boolean;
  last_login_at?: string | null;
}

export interface OrganizationInfo {
  id: string;
  name: string;
  slug: string;
  data_retention_days: number;
}

export interface FilterState {
  data_env: string;
  plan: string;
  segment: string;
  source: string;
  country: string;
  status: string;
  date_from: string;
  date_to: string;
}

export interface LiveEventItem {
  id?: string;
  event_id: string;
  customer_id?: string | null;
  distinct_id: string;
  pseudonymous_id?: string;
  event_name: string;
  page_or_feature?: string | null;
  source: string;
  event_timestamp: string;
  received_timestamp?: string;
  processing_status: string;
  data_environment?: string;
  is_test_data?: boolean;
  properties?: Record<string, unknown>;
}
