/**
 * The prototype's own dashboard sample figures (`prototype/dashboard.html`).
 *
 * TODO(remove): the snapshot environment has no backend, so the dashboard
 * seeds itself from this dataset to keep pixel parity with the approved
 * prototype. A live backend always wins — this module is only consulted when
 * the `/kpis` request fails — and every figure here is demo copy that must be
 * deleted once the API serves real series.
 */

export type SampleMetricType = 'usdk' | 'pct' | 'days' | 'months';

/** One citation: the document it came from and where inside it. */
export interface SampleSource {
  document: string;
  detail: string;
}

export interface SampleMetric {
  id: string;
  label: string;
  units: string;
  type: SampleMetricType;
  /** Whether a higher value counts as good (prototype `up`). */
  up: boolean;
  /** The figure was recomputed and may still move (prototype `stale`). */
  stale?: boolean;
  how?: string;
  sources: SampleSource[];
  /** One value per quarter, oldest first. */
  values: number[];
}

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

/** The three periods the prototype's Period selector offers, newest first. */
export const SAMPLE_PERIOD_OPTIONS = [7, 6, 5] as const;

/** The period the prototype opens on (`idx`). */
export const SAMPLE_DEFAULT_PERIOD = 7;

const S1: SampleSource = { document: 'Q3 Management Report', detail: 'page 12, table 4' };
const S2: SampleSource = { document: 'Q3 Cost Breakdown', detail: 'page 3, table 1' };
const S3: SampleSource = { document: 'Bank statement, September', detail: 'page 2, table 1' };

/** The source behind the Budget vs actual figures. */
export const SAMPLE_BUDGET_SOURCE: SampleSource = {
  document: 'Q3 Management Report',
  detail: 'page 14, table 6',
};

/** `As of` line the prototype paints above the KPI grid. */
export const SAMPLE_AS_OF = 'As of Q3 2026. Sample data, last updated 12 Oct 2026.';

export const SAMPLE_KPIS: SampleMetric[] = [
  {
    id: 'rev',
    label: 'Revenue',
    units: 'USD thousands',
    type: 'usdk',
    up: true,
    stale: true,
    sources: [S1],
    values: [3980.2, 4025.6, 4120.9, 4215.4, 4310.7, 4402.3, 4608.0, 4820.5],
  },
  {
    id: 'gm',
    label: 'Gross margin',
    units: '% of revenue',
    type: 'pct',
    up: true,
    stale: true,
    sources: [S1, S2],
    values: [38.9, 39.4, 39.1, 39.6, 39.8, 40.6, 41.2, 37.8],
    how: 'Calculated from revenue and cost of goods sold.',
  },
  {
    id: 'nm',
    label: 'Net margin',
    units: '% of revenue',
    type: 'pct',
    up: true,
    sources: [S1],
    values: [8.1, 8.6, 8.4, 9.0, 9.2, 9.8, 10.1, 7.3],
    how: 'Calculated from net income and revenue.',
  },
  {
    id: 'opex',
    label: 'Operating expenses',
    units: 'USD thousands',
    type: 'usdk',
    up: false,
    sources: [S1],
    values: [820.4, 835.0, 842.7, 850.3, 861.9, 870.2, 884.6, 912.8],
  },
  {
    id: 'cf',
    label: 'Cash flow',
    units: 'USD thousands, operating',
    type: 'usdk',
    up: true,
    sources: [S3],
    values: [310.5, 298.2, 325.9, 340.1, 352.7, 361.4, 388.0, 244.6],
  },
  {
    id: 'burn',
    label: 'Burn rate',
    units: 'USD thousands per month',
    type: 'usdk',
    up: false,
    sources: [S3],
    values: [118.2, 121.5, 119.8, 117.4, 115.9, 112.3, 108.7, 126.4],
    how: 'Calculated from monthly net cash outflow.',
  },
  {
    id: 'run',
    label: 'Runway',
    units: 'months',
    type: 'months',
    up: true,
    sources: [S3],
    values: [27.5, 27.1, 27.8, 28.8, 29.5, 30.9, 32.8, 25.2],
    how: 'Calculated from cash balance and burn rate.',
  },
  {
    id: 'dso',
    label: 'DSO',
    units: 'days sales outstanding',
    type: 'days',
    up: false,
    sources: [S1],
    values: [41, 40, 42, 41, 40, 39, 38, 44],
    how: 'Calculated from receivables and revenue.',
  },
  {
    id: 'dpo',
    label: 'DPO',
    units: 'days payables outstanding',
    type: 'days',
    up: true,
    sources: [S1],
    values: [36, 37, 36, 38, 38, 39, 40, 37],
    how: 'Calculated from payables and cost of goods sold.',
  },
  {
    id: 'bva',
    label: 'Budget vs actual',
    units: '% of budget, revenue',
    type: 'pct',
    up: true,
    sources: [S1],
    values: [98.2, 99.1, 100.4, 99.8, 101.2, 100.6, 102.1, 96.9],
  },
];

/** Budget line: signed percent variance and the figures behind it. */
export interface SampleBudgetItem {
  label: string;
  variance: number;
  unfavourable: boolean;
  actual: string;
  budget: string;
}

/** Prototype `it` — rendered largest-absolute-variance first. */
export const SAMPLE_BUDGET_ITEMS: SampleBudgetItem[] = [
  { label: 'Freight and logistics', variance: 25.9, unfavourable: true, actual: '806.0', budget: '640.0' },
  { label: 'Net income', variance: -14.2, unfavourable: true, actual: '351.9', budget: '410.0' },
  { label: 'Raw materials', variance: 6.5, unfavourable: true, actual: '1,511.9', budget: '1,420.0' },
  { label: 'Revenue', variance: -3.1, unfavourable: true, actual: '4,820.5', budget: '4,975.0' },
  { label: 'Direct labour', variance: -2.8, unfavourable: false, actual: '680.3', budget: '700.0' },
  { label: 'Operating expenses', variance: 2.1, unfavourable: true, actual: '912.8', budget: '894.0' },
];

/** The widest bar in the variance chart, in percent (prototype `mx`). */
export const SAMPLE_VARIANCE_SCALE = 25.9;

export interface SampleBudgetTile {
  label: string;
  value: string;
  note: string;
}

export const SAMPLE_BUDGET_TILES: SampleBudgetTile[] = [
  { label: 'Revenue vs budget', value: '−3.1%', note: '4,820.5 vs 4,975.0' },
  { label: 'Net income vs budget', value: '−14.2%', note: '351.9 vs 410.0' },
  { label: 'Largest overrun', value: '+25.9%', note: 'Freight and logistics' },
];

export interface SampleDetailRow {
  label: string;
  actual: string;
  budget: string;
  variance: string;
  variancePct: string;
  unfavourable: boolean;
}

/** Prototype `dr` — actual vs budget, Q3 2026, USD thousands. */
export const SAMPLE_DETAIL_ROWS: SampleDetailRow[] = [
  { label: 'Revenue', actual: '4,820.5', budget: '4,975.0', variance: '−154.5', variancePct: '−3.1%', unfavourable: true },
  { label: 'Cost of goods sold', actual: '2,998.2', budget: '2,845.0', variance: '+153.2', variancePct: '+5.4%', unfavourable: true },
  { label: 'Gross profit', actual: '1,822.3', budget: '2,130.0', variance: '−307.7', variancePct: '−14.4%', unfavourable: true },
  { label: 'Operating expenses', actual: '912.8', budget: '894.0', variance: '+18.8', variancePct: '+2.1%', unfavourable: true },
  { label: 'Operating income', actual: '909.5', budget: '1,236.0', variance: '−326.5', variancePct: '−26.4%', unfavourable: true },
  { label: 'Net income', actual: '351.9', budget: '410.0', variance: '−58.1', variancePct: '−14.2%', unfavourable: true },
];

/** `Source: <document>, <detail>.` — the prototype's figure caption. */
export function sampleCaption(source: SampleSource): string {
  return `Source: ${source.document}, ${source.detail}.`;
}
