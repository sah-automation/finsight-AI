/**
 * Deterministic canned fixtures for the preview BFF mock adapter.
 *
 * Every value is synthetic and inventable on sight: the company is "Preview
 * Company", documents are named after the mock endpoint, and numbers are
 * round. No production company data, document content or personal identifier
 * is present, so a preview can never display real tenant data.
 */

export const MOCK_COMPANY_ID = 'preview-company-0001';
export const MOCK_USER_ID = 'preview-user-0001';
export const MOCK_GENERATED_AT = '2026-01-01T00:00:00Z';

const PERMISSIONS = [
  'chart_export',
  'dashboard_edit_layout',
  'dashboard_view',
  'delete',
  'document_purge',
  'kpi_export',
  'kpi_view',
  'read',
  'update',
  'upload',
  'view_original',
] as const;

export function mockHealth(): Record<string, unknown> {
  return {
    status: 'ok',
    service: 'finsight-web-mock',
    contract_version: 1,
    mode: 'mock',
  };
}

export function mockCurrentUser(): Record<string, unknown> {
  return {
    company_id: MOCK_COMPANY_ID,
    company_name: 'Preview Company',
    company_display_name: 'Preview Company',
    role: 'corporate_finance_planners',
    role_id: 'corporate_finance_planners',
    role_name: 'Corporate Finance & Planners',
    name: 'Preview User',
    email: 'preview.user@example.test',
    photo: null,
    permissions: [...PERMISSIONS],
    actions: [...PERMISSIONS],
    permission_actions: [...PERMISSIONS],
    role_actions: [...PERMISSIONS],
    category_permissions: {
      invoice: ['read', 'upload'],
      bank_statement: ['read', 'upload'],
      financial_statement: ['read'],
      budget: ['read'],
      contract: ['read'],
      board_report: ['read'],
    },
  };
}

function documentRow(
  id: string,
  filename: string,
  category: string,
  period: string,
  options: { deleted?: boolean; state?: string } = {},
): Record<string, unknown> {
  return {
    id,
    filename,
    category,
    period,
    status: 'Final',
    state: options.state ?? 'Ready',
    version: 1,
    uploaded_by: 'Preview User',
    updated_at: MOCK_GENERATED_AT,
    page_count: 3,
    ...(options.deleted
      ? { deleted_at: MOCK_GENERATED_AT, deleted_by: 'Preview User', since: 1 }
      : {}),
  };
}

const MOCK_DOCUMENTS = [
  documentRow('mock-doc-1', 'Preview management report', 'Board report', 'Q3 2026'),
  documentRow('mock-doc-2', 'Preview financial statement', 'Financial statement', 'Q3 2026'),
  documentRow('mock-doc-3', 'Preview budget', 'Budget', 'Q3 2026'),
  documentRow('mock-doc-4', 'Preview contract', 'Contract', 'Jul 2026'),
  documentRow('mock-doc-5', 'Preview invoice', 'Invoice', 'Aug 2026'),
];

const MOCK_RECYCLE_BIN = [
  documentRow('mock-doc-6', 'Preview deleted invoice', 'Invoice', 'Jul 2026', {
    deleted: true,
  }),
];

/** POST /documents with `action: list|recycle`. */
export function mockDocuments(action: string): Record<string, unknown> {
  return {
    contract_version: 1,
    documents: action === 'recycle' ? MOCK_RECYCLE_BIN : MOCK_DOCUMENTS,
    total: action === 'recycle' ? MOCK_RECYCLE_BIN.length : MOCK_DOCUMENTS.length,
  };
}

const MOCK_KPIS = [
  ['revenue', '4,200,000'],
  ['gross_margin', '38.5'],
  ['net_margin', '14.2'],
  ['operating_expenses', '3,100,000'],
  ['cash_flow', '950,000'],
  ['burn_rate', '266,667'],
].map(([kpi_code, value]) => ({
  kpi_code,
  period: 'Q3 2026',
  value,
  units: kpi_code === 'gross_margin' || kpi_code === 'net_margin' ? 'percent' : 'USD thousands',
  currency: 'USD',
  computation_status: 'computed' as const,
  source_citations: ['Preview management report'],
}));

export function mockKpis(): Record<string, unknown> {
  return {
    contract_version: 1,
    documents_processing: false,
    items: MOCK_KPIS,
    actions: { upload: true },
    next_cursor: null,
  };
}

const MOCK_CHART_BODY = {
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
  export: {
    company_name: 'Preview Company',
    company_slug: 'preview-company',
    generated_at: MOCK_GENERATED_AT,
    period_range: 'Q4 2025 – Q3 2026',
    currency: 'USD',
    units: 'USD thousands',
    source_document_list: ['Preview management report'],
  },
  reason: null,
};

/** GET /charts/{chart_id}. */
export function mockChart(chartId: string): Record<string, unknown> {
  return { chart_id: chartId, ...MOCK_CHART_BODY };
}

export function mockFingerprints(): Record<string, unknown> {
  return {
    contract_version: 1,
    charts: {
      'chart-revenue': 'preview-revenue-0001',
      'chart-expenses': 'preview-expenses-0001',
      'chart-margin': 'preview-margin-0001',
    },
  };
}

export function mockDashboardLayout(): Record<string, unknown> {
  return {
    contract_version: 1,
    kpi_codes: ['revenue', 'gross_margin', 'net_margin', 'cash_flow'],
    charts: [
      { chart_id: 'chart-revenue', span: 'full' },
      { chart_id: 'chart-expenses', span: 'half' },
    ],
    updated_at: MOCK_GENERATED_AT,
    version: 1,
  };
}
