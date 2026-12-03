/**
 * Demo chart data for `/charts` (`prototype/charts.html` → the `M`, `B` and
 * `SHARE` constants).
 *
 * TODO(remove): the `/charts` builder draws from this seeded dataset so the
 * screen is functional without a backend catalogue. A live backend always wins
 * — this module is only consulted when `GET /charts` is not yet available —
 * and every figure here is demo copy that must be deleted once the API serves
 * real chart specs and series (see issue #408, GET /charts catalogue).
 */

export type SampleMetricType = 'usdk' | 'pct' | 'days' | 'months';

export interface SampleSource {
  document: string;
  detail: string;
}

/** Config bounds for one demo chart (mirrors `config.charts.specs[chart_id]`). */
export interface SampleChartSpec {
  chart_id: string;
  chart_type: 'trend_line' | 'comparison_bar' | 'breakdown_bar';
  kpi_codes: string[];
  supported_periods: number[];
  periods_selectable: number[];
  breakdown_keys: string[];
}

/** One metric series: short key (option value) → label, unit, values. */
export interface SampleMetric {
  id: string;
  label: string;
  type: SampleMetricType;
  /** One value per quarter, oldest first, aligned to SAMPLE_QUARTERS. */
  values: number[];
  /** Human unit label shown as the figure sub (`prototype M[k][1]`). */
  unit: string;
  source: SampleSource;
  currency: string;
}

/** One breakdown item: label, value, and printed `value (share%)` text. */
export interface SampleBreakdownItem {
  label: string;
  value: number;
  text: string;
}

export interface SampleBreakdown {
  name: string;
  source: SampleSource;
  /** Per period: items + share of total. Index 0 = Q2 2026, 1 = Q3 2026. */
  periods: { items: SampleBreakdownItem[]; shares: number[] }[];
}

/** The prototype's quarter range, oldest first. */
export const SAMPLE_QUARTERS = [
  'Q4 2024',
  'Q1 2025',
  'Q2 2025',
  'Q3 2025',
  'Q4 2025',
  'Q1 2026',
  'Q2 2026',
  'Q3 2026',
] as const;

/** The four comparison periods the prototype offers, newest first. */
export const SAMPLE_PERIODS = ['Q3 2026', 'Q2 2026', 'Q1 2026', 'Q3 2025'] as const;

const CENTS = { document: 'Q3 Management Report', detail: 'page 12, table 4' };
const COSTS = { document: 'Q3 Cost Breakdown', detail: 'page 3, table 1' };
const BANK = { document: 'Bank statement, September', detail: 'page 2, table 1' };

/** Default chart opened when no `chart_id` is in the URL. */
export const SAMPLE_DEFAULT_CHART_ID = 'revenue_trend';
export const SAMPLE_DEFAULT_METRIC = 'rev';
export const SAMPLE_DEFAULT_PERIOD_COUNT = 4;
export const SAMPLE_DEFAULT_PERIOD_CHECKED = [0, 1]; // Q3 2026, Q2 2026
export const SAMPLE_DEFAULT_BREAKDOWN = 'cogs';
export const SAMPLE_DEFAULT_BREAKDOWN_PERIOD_INDEX = 1; // Q3 2026

/** The demo chart catalogue, bounded by `config.charts.specs` shape. */
export const SAMPLE_SPECS: readonly SampleChartSpec[] = [
  {
    chart_id: 'revenue_trend',
    chart_type: 'trend_line',
    kpi_codes: ['revenue'],
    supported_periods: [4, 6, 8],
    periods_selectable: [2, 3, 4],
    breakdown_keys: [],
  },
  {
    chart_id: 'margin_trend',
    chart_type: 'trend_line',
    kpi_codes: ['gross_margin', 'net_margin'],
    supported_periods: [4, 6, 8],
    periods_selectable: [2, 3, 4],
    breakdown_keys: [],
  },
  {
    chart_id: 'cash_flow_comparison',
    chart_type: 'comparison_bar',
    kpi_codes: ['cash_flow'],
    supported_periods: [4, 6, 8],
    periods_selectable: [2, 3, 4],
    breakdown_keys: [],
  },
  {
    chart_id: 'burn_comparison',
    chart_type: 'comparison_bar',
    kpi_codes: ['burn_rate'],
    supported_periods: [4, 6, 8],
    periods_selectable: [2, 3, 4],
    breakdown_keys: [],
  },
  {
    chart_id: 'expense_comparison',
    chart_type: 'comparison_bar',
    kpi_codes: ['operating_expenses'],
    supported_periods: [4, 6, 8],
    periods_selectable: [2, 3, 4],
    breakdown_keys: [],
  },
  {
    chart_id: 'budget_variance',
    chart_type: 'comparison_bar',
    kpi_codes: ['budget_vs_actual'],
    supported_periods: [4, 6, 8],
    periods_selectable: [2, 3, 4],
    breakdown_keys: [],
  },
  {
    chart_id: 'revenue_breakdown',
    chart_type: 'breakdown_bar',
    kpi_codes: ['revenue'],
    supported_periods: [4, 6, 8],
    periods_selectable: [2, 3, 4],
    breakdown_keys: ['document_category'],
  },
];

/** Metric options for the builder's Metric select (prototype `M`). */
export const SAMPLE_METRICS: Record<string, SampleMetric> = {
  rev: {
    id: 'rev',
    label: 'Revenue',
    type: 'usdk',
    unit: 'USD thousands',
    values: [3980.2, 4025.6, 4120.9, 4215.4, 4310.7, 4402.3, 4608.0, 4820.5],
    source: CENTS,
    currency: 'USD',
  },
  gm: {
    id: 'gm',
    label: 'Gross margin',
    type: 'pct',
    unit: 'Percent of revenue',
    values: [38.9, 39.4, 39.1, 39.6, 39.8, 40.6, 41.2, 37.8],
    source: CENTS,
    currency: 'USD',
  },
  nm: {
    id: 'nm',
    label: 'Net margin',
    type: 'pct',
    unit: 'Percent of revenue',
    values: [8.1, 8.6, 8.4, 9.0, 9.2, 9.8, 10.1, 7.3],
    source: CENTS,
    currency: 'USD',
  },
  opex: {
    id: 'opex',
    label: 'Operating expenses',
    type: 'usdk',
    unit: 'USD thousands',
    values: [820.4, 835.0, 842.7, 850.3, 861.9, 870.2, 884.6, 912.8],
    source: CENTS,
    currency: 'USD',
  },
  cf: {
    id: 'cf',
    label: 'Cash flow',
    type: 'usdk',
    unit: 'USD thousands, operating',
    values: [310.5, 298.2, 325.9, 340.1, 352.7, 361.4, 388.0, 244.6],
    source: BANK,
    currency: 'USD',
  },
  dso: {
    id: 'dso',
    label: 'DSO',
    type: 'days',
    unit: 'Days sales outstanding',
    values: [41, 40, 42, 41, 40, 39, 38, 44],
    source: CENTS,
    currency: 'USD',
  },
};

/** Breakdown items by category and period (prototype `B` + `SHARE`). */
export const SAMPLE_BREAKDOWNS: Record<string, SampleBreakdown> = {
  cogs: {
    name: 'Cost of goods sold',
    source: COSTS,
    periods: [
      {
        // Q2 2026 (index 0), sorted descending by value
        items: [
          { label: 'Raw materials', value: 1402.6, text: '1,402.6  (51.8%)' },
          { label: 'Direct labour', value: 695.5, text: '695.5  (25.7%)' },
          { label: 'Freight and logistics', value: 612.0, text: '612.0  (22.6%)' },
        ],
        shares: [51.8, 25.7, 22.6],
      },
      {
        // Q3 2026 (index 1), sorted descending by value
        items: [
          { label: 'Raw materials', value: 1511.9, text: '1,511.9  (50.4%)' },
          { label: 'Freight and logistics', value: 806.0, text: '806.0  (26.9%)' },
          { label: 'Direct labour', value: 680.3, text: '680.3  (22.7%)' },
        ],
        shares: [50.4, 26.9, 22.7],
      },
    ],
  },
  opex: {
    name: 'Operating expenses',
    source: CENTS,
    periods: [
      {
        // Q2 2026 (index 0), sorted descending by value
        items: [
          { label: 'Salaries', value: 512.4, text: '512.4  (56.1%)' },
          { label: 'Marketing', value: 148.6, text: '148.6  (16.3%)' },
          { label: 'Rent and utilities', value: 96.3, text: '96.3  (10.5%)' },
          { label: 'Other', value: 94.3, text: '94.3  (10.3%)' },
          { label: 'Software', value: 61.2, text: '61.2  (6.6%)' },
        ],
        shares: [56.1, 16.3, 10.5, 10.3, 6.6],
      },
      {
        // Q3 2026 (index 1), sorted descending by value
        items: [
          { label: 'Salaries', value: 505.1, text: '505.1  (57.1%)' },
          { label: 'Marketing', value: 139.0, text: '139.0  (15.7%)' },
          { label: 'Rent and utilities', value: 96.3, text: '96.3  (10.9%)' },
          { label: 'Software', value: 58.4, text: '58.4  (6.6%)' },
          { label: 'Other', value: 85.8, text: '85.8  (9.7%)' },
        ],
        shares: [57.1, 15.7, 10.9, 6.6, 9.7],
      },
    ],
  },
};
