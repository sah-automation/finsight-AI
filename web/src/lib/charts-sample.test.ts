/**
 * Unit tests for `charts-sample.ts` — the seeded demo data for `/charts`.
 *
 * Locks the demo figures to `prototype/charts.html` so the builder's demo
 * output matches the prototype exactly (and so a future migration to the API
 * can diff against these values).
 */

import { describe, expect, it } from 'vitest';

import {
  SAMPLE_BREAKDOWNS,
  SAMPLE_DEFAULT_BREAKDOWN_PERIOD_INDEX,
  SAMPLE_DEFAULT_METRIC,
  SAMPLE_DEFAULT_PERIOD_CHECKED,
  SAMPLE_DEFAULT_PERIOD_COUNT,
  SAMPLE_METRICS,
  SAMPLE_PERIODS,
  SAMPLE_QUARTERS,
  SAMPLE_SPECS,
} from './charts-sample';

describe('SAMPLE_QUARTERS / SAMPLE_PERIODS', () => {
  it('mirrors the prototype quarter range (oldest first)', () => {
    expect(SAMPLE_QUARTERS).toEqual([
      'Q4 2024',
      'Q1 2025',
      'Q2 2025',
      'Q3 2025',
      'Q4 2025',
      'Q1 2026',
      'Q2 2026',
      'Q3 2026',
    ]);
  });

  it('offers the four comparison periods newest first', () => {
    expect(SAMPLE_PERIODS).toEqual(['Q3 2026', 'Q2 2026', 'Q1 2026', 'Q3 2025']);
  });

  it('defaults: trend, 4 quarters, first two periods checked', () => {
    expect(SAMPLE_DEFAULT_METRIC).toBe('rev');
    expect(SAMPLE_DEFAULT_PERIOD_COUNT).toBe(4);
    expect(SAMPLE_DEFAULT_PERIOD_CHECKED).toEqual([0, 1]);
    expect(SAMPLE_DEFAULT_BREAKDOWN_PERIOD_INDEX).toBe(1); // Q3 2026
  });
});

describe('SAMPLE_SPECS', () => {
  it('bounds match config.charts.specs shape', () => {
    const byId = Object.fromEntries(SAMPLE_SPECS.map((s) => [s.chart_id, s]));
    expect(byId['revenue_trend']!.chart_type).toBe('trend_line');
    expect(byId['revenue_trend']!.kpi_codes).toEqual(['revenue']);
    expect(byId['revenue_trend']!.periods_selectable).toEqual([2, 3, 4]);
    expect(byId['revenue_trend']!.breakdown_keys).toEqual([]);
    expect(byId['revenue_breakdown']!.breakdown_keys).toEqual(['document_category']);
  });
});

describe('SAMPLE_METRICS (prototype M)', () => {
  it('default metric Revenue over last 4 quarters matches prototype', () => {
    const m = SAMPLE_METRICS[SAMPLE_DEFAULT_METRIC]!;
    expect(m.label).toBe('Revenue');
    expect(m.unit).toBe('USD thousands');
    expect(m.values.slice(8 - SAMPLE_DEFAULT_PERIOD_COUNT)).toEqual([
      4310.7, 4402.3, 4608.0, 4820.5,
    ]);
  });

  it('all six prototype metrics are present', () => {
    expect(Object.keys(SAMPLE_METRICS)).toEqual([
      'rev', 'gm', 'nm', 'opex', 'cf', 'dso',
    ]);
  });
});

describe('SAMPLE_BREAKDOWNS (prototype B + SHARE)', () => {
  it('cogs Q3 2026: items desc by value with share text', () => {
    const cogs = SAMPLE_BREAKDOWNS['cogs']!;
    const period = cogs.periods[SAMPLE_DEFAULT_BREAKDOWN_PERIOD_INDEX]!; // Q3 2026
    expect(period.items.map((i) => i.label)).toEqual([
      'Raw materials',
      'Freight and logistics',
      'Direct labour',
    ]);
    expect(period.items.map((i) => i.value)).toEqual([1511.9, 806.0, 680.3]);
    expect(period.items.map((i) => i.text)).toEqual([
      '1,511.9  (50.4%)',
      '806.0  (26.9%)',
      '680.3  (22.7%)',
    ]);
    expect(period.shares).toEqual([50.4, 26.9, 22.7]);
  });

  it('share values sum to ~100 per period', () => {
    for (const breakdown of Object.values(SAMPLE_BREAKDOWNS)) {
      for (const period of breakdown.periods) {
        const sum = period.shares.reduce((a, b) => a + b, 0);
        expect(sum).toBeGreaterThan(99);
        expect(sum).toBeLessThanOrEqual(100.1);
      }
    }
  });
});
