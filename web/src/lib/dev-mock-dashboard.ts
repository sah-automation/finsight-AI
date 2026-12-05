/**
 * Dev-only seeded data for Dashboard and Settings screens.
 *
 * The snapshot environment has no backend API, so these rows replay the
 * prototype's own data. A live backend always wins: the seed is only
 * consulted when the request fails, and it is never shipped to production.
 */

import type { DashboardLayout } from '@/app/(app)/dashboard/dashboard-client';
import type { components } from '@/generated/api';

interface KpiRow {
  kpi_code: string;
  period: string;
  value: string | null;
  units: string;
  currency: string;
  computation_status: 'computed' | 'estimated' | 'needs_review';
  source_citations: string[];
}

interface NotificationPref {
  event_type: string;
  email_enabled: boolean;
  push_enabled: boolean;
}

type UserRow = components['schemas']['UserListItem'];

interface SeededUsers {
  users: UserRow[];
  seat_limit: number;
  role_limits: Record<string, number>;
  role_change_propagation_seconds: number;
}

type AuditEntry = components['schemas']['AuditLogEntryResponse'];

const SEEDED_KPIS: KpiRow[] = [
  {
    kpi_code: 'revenue',
    period: 'Q3 2026',
    value: '4,200,000',
    units: 'USD thousands',
    currency: 'USD',
    computation_status: 'computed',
    source_citations: ['Q3 Management Report', 'Q3 Cost Breakdown'],
  },
  {
    kpi_code: 'expenses',
    period: 'Q3 2026',
    value: '3,100,000',
    units: 'USD thousands',
    currency: 'USD',
    computation_status: 'estimated',
    source_citations: ['Q3 Management Report'],
  },
  {
    kpi_code: 'profit',
    period: 'Q3 2026',
    value: '1,100,000',
    units: 'USD thousands',
    currency: 'USD',
    computation_status: 'computed',
    source_citations: ['Q3 Management Report', 'Bank statement, September'],
  },
  {
    kpi_code: 'operating_cash_flow',
    period: 'Q3 2026',
    value: '950,000',
    units: 'USD thousands',
    currency: 'USD',
    computation_status: 'needs_review',
    source_citations: ['Bank statement, September'],
  },
  {
    kpi_code: 'burn_rate',
    period: 'Q3 2026',
    value: '266,667',
    units: 'USD thousands',
    currency: 'USD',
    computation_status: 'computed',
    source_citations: ['Budget Q4 2026'],
  },
  {
    kpi_code: 'runway_months',
    period: 'Q3 2026',
    value: '18',
    units: 'months',
    currency: 'USD',
    computation_status: 'computed',
    source_citations: ['Budget Q4 2026', 'Q3 Management Report'],
  },
];

const SEEDED_LAYOUT: DashboardLayout = {
  contract_version: 1,
  kpi_codes: [
    'revenue',
    'expenses',
    'profit',
    'operating_cash_flow',
    'burn_rate',
    'runway_months',
  ],
  charts: [
    { chart_id: 'chart-revenue', span: 'full' },
    { chart_id: 'chart-expenses', span: 'half' },
    { chart_id: 'chart-profit', span: 'half' },
  ],
  updated_at: '2026-11-26T09:00:00Z',
  version: 1,
};

const SEEDED_FINGERPRINTS: Record<string, string> = {
  'chart-revenue': 'computed',
  'chart-expenses': 'estimated',
  'chart-profit': 'computed',
};

const SEEDED_NOTIFICATIONS: NotificationPref[] = [
  { event_type: 'ingestion_complete', email_enabled: true, push_enabled: false },
  { event_type: 'job_failed', email_enabled: true, push_enabled: false },
  { event_type: 'dashboard_stale', email_enabled: true, push_enabled: false },
  { event_type: 'weekly_digest', email_enabled: false, push_enabled: false },
];

const SEEDED_USERS: UserRow[] = [
  {
    user_id: 'user-1',
    email: 'admin@testcompany.com',
    role: 'company_admin',
    role_name: 'Company Admin',
    mfa_status: 'enabled',
    status: 'active',
    last_active: '2026-11-25T09:00:00Z',
    is_current_user: true,
  },
  {
    user_id: 'user-2',
    email: 'ravi.menon@testcompany.com',
    role: 'executive_leadership',
    role_name: 'Executive Leadership',
    mfa_status: 'enabled',
    status: 'active',
    last_active: '2026-11-24T17:30:00Z',
    is_current_user: false,
  },
  {
    user_id: 'user-3',
    email: 'asha.kapoor@testcompany.com',
    role: 'corporate_finance_planners',
    role_name: 'Corporate Finance & Planners',
    mfa_status: 'required_not_setup',
    status: 'active',
    last_active: '2026-11-23T14:15:00Z',
    is_current_user: false,
  },
  {
    user_id: 'user-4',
    email: 'meera.shah@testcompany.com',
    role: 'audit_compliance',
    role_name: 'Audit & Compliance',
    mfa_status: 'not_set_up',
    status: 'invited',
    last_active: null,
    is_current_user: false,
  },
];

const SEEDED_AUDIT: AuditEntry[] = [
  {
    id: 'audit-1',
    actor_id: null,
    action: 'document.uploaded',
    resource_type: 'document',
    resource_id: 'doc-1',
    detail: {},
    actor_display_name: 'Ravi Menon',
    resource_display_text: 'Q3 Management Report',
    detail_display_text: 'Uploaded version 2 (48 pages)',
    created_at: '2026-10-12T09:00:00Z',
  },
  {
    id: 'audit-2',
    actor_id: null,
    action: 'document.uploaded',
    resource_type: 'document',
    resource_id: 'doc-2',
    detail: {},
    actor_display_name: 'Asha Kapoor',
    resource_display_text: 'Q3 Cost Breakdown',
    detail_display_text: 'Uploaded version 1 (21 pages)',
    created_at: '2026-10-10T09:00:00Z',
  },
  {
    id: 'audit-3',
    actor_id: null,
    action: 'user.invited',
    resource_type: 'user',
    resource_id: 'user-4',
    detail: {},
    actor_display_name: 'Meera Shah',
    resource_display_text: 'meera.shah@testcompany.com',
    detail_display_text: 'Invited as Audit & Compliance',
    created_at: '2026-10-08T09:00:00Z',
  },
  {
    id: 'audit-4',
    actor_id: null,
    action: 'dashboard.stale',
    resource_type: 'kpi',
    resource_id: 'revenue',
    detail: {},
    actor_display_name: 'System',
    resource_display_text: 'Revenue KPI',
    detail_display_text: 'Figure may change after document update',
    created_at: '2026-11-25T08:00:00Z',
  },
];

/** Seeded KPI rows in development, `null` everywhere else. */
export function devMockKpis(): KpiRow[] | null {
  if (typeof process === 'undefined' || process.env.NODE_ENV !== 'development') {
    return null;
  }
  return SEEDED_KPIS;
}

/** Seeded dashboard layout in development, `null` everywhere else. */
export function devMockDashboardLayout() {
  if (typeof process === 'undefined' || process.env.NODE_ENV !== 'development') {
    return null;
  }
  return SEEDED_LAYOUT;
}

/** Seeded fingerprints in development, `null` everywhere else. */
export function devMockFingerprints(): Record<string, string> | null {
  if (typeof process === 'undefined' || process.env.NODE_ENV !== 'development') {
    return null;
  }
  return SEEDED_FINGERPRINTS;
}

/** Seeded notification preferences in development, `null` everywhere else. */
export function devMockNotifications(): NotificationPref[] | null {
  if (typeof process === 'undefined' || process.env.NODE_ENV !== 'development') {
    return null;
  }
  return SEEDED_NOTIFICATIONS;
}

/** Seeded users in development, `null` everywhere else. */
export function devMockUsers(): SeededUsers | null {
  if (typeof process === 'undefined' || process.env.NODE_ENV !== 'development') {
    return null;
  }
  return {
    users: SEEDED_USERS,
    seat_limit: 10,
    role_limits: {
      executive_leadership: 3,
      corporate_finance_planners: 4,
      audit_compliance: 2,
      company_admin: 1,
    },
    role_change_propagation_seconds: 60,
  };
}

/** Seeded audit entries in development, `null` everywhere else. */
export function devMockAudit(): AuditEntry[] | null {
  if (typeof process === 'undefined' || process.env.NODE_ENV !== 'development') {
    return null;
  }
  return SEEDED_AUDIT;
}

export interface ChartOutputSeed {
  chart_id: string;
  labels: string[];
  datasets: Array<{
    label: string;
    units: string;
    currency: string;
    series_type: 'kpi' | 'forecast' | 'anomaly';
    data: (string | null)[];
  }>;
  variance_rows: Array<{
    name: string;
    actual: string | null;
    budget: string | null;
    variance: string | null;
    favourable: boolean;
  }>;
  export: {
    company_name: string;
    company_slug: string;
    currency: string;
    generated_at: string;
    period_range: string;
    source_document_list: string[];
    units: string;
  };
  reason: string | null;
}

const SEEDED_CHART: ChartOutputSeed = {
  chart_id: 'chart-revenue',
  labels: ['Q4 2025', 'Q1 2026', 'Q2 2026', 'Q3 2026'],
  datasets: [
    {
      label: 'Revenue',
      units: 'USD thousands',
      currency: 'USD',
      series_type: 'kpi',
      data: ['3,600,000', '3,820,000', '4,010,000', '4,200,000'],
    },
  ],
  variance_rows: [
    {
      name: 'Q3 2026',
      actual: '4,200,000',
      budget: '4,000,000',
      variance: '200,000',
      favourable: true,
    },
  ],
  export: {
    company_name: 'Test Company',
    company_slug: 'test-company',
    currency: 'USD',
    generated_at: '2026-11-26T09:00:00Z',
    period_range: 'Q4 2025 – Q3 2026',
    source_document_list: ['Q3 Management Report', 'Q3 Cost Breakdown'],
    units: 'USD thousands',
  },
  reason: null,
};

/** Seeded chart output in development, `null` everywhere else. */
export function devMockChart(): ChartOutputSeed | null {
  if (typeof process === 'undefined' || process.env.NODE_ENV !== 'development') {
    return null;
  }
  return SEEDED_CHART;
}
