/** Approved Cost view copy: exactly three reconciliation states and an empty tile marker. */

import { describe, expect, it } from 'vitest';

import { reconciliationCopy, type Reconciliation } from '@/lib/cost/reconciliation-copy';
import { messages } from '@/lib/messages';

function status(overrides: Partial<Reconciliation> = {}): Reconciliation {
  return {
    estimated_total_usd: '38.42',
    provider_billed_usd: '40.00',
    gap_percent: 3.5,
    tolerance_percent: 7,
    within_tolerance: true,
    ...overrides,
  };
}

describe('reconciliation copy', () => {
  it('reports a gap inside the configured tolerance', () => {
    expect(reconciliationCopy(status(), 7)).toBe(
      messages.settings.cost.reconcileWithinTolerance(3.5, 7),
    );
  });

  it('reports a gap above the configured tolerance', () => {
    expect(reconciliationCopy(status({ within_tolerance: false, gap_percent: 12.4 }), 7)).toBe(
      messages.settings.cost.reconcileOutsideTolerance(12.4, 7),
    );
  });

  it('reports an absent bill using the budget tolerance', () => {
    expect(
      reconciliationCopy(status({ provider_billed_usd: null, gap_percent: null, tolerance_percent: null }), 7),
    ).toBe(messages.settings.cost.reconcileNoBill(7));
  });

  it('uses only the three approved states when the API omits reconciliation', () => {
    expect(reconciliationCopy(null, 7)).toBe(messages.settings.cost.reconcileNoBill(7));
  });

  it('does not invent a zero tolerance when no tolerance is known', () => {
    const copy = reconciliationCopy(
      status({ provider_billed_usd: null, gap_percent: null, tolerance_percent: null }),
      undefined,
    );
    expect(copy).not.toContain('0% limit');
    expect(copy).toBe(messages.settings.cost.reconcileNoBill(null));
  });
});

describe('empty tile marker', () => {
  it('comes from the approved message set', () => {
    expect(messages.settings.cost.emptyValue).toBe('—');
  });
});

describe('month option labels', () => {
  it('comes from the approved message set', () => {
    expect(messages.settings.cost.monthOption('2026-11', true)).toBe('Nov 2026 (so far)');
    expect(messages.settings.cost.monthOption('2026-10', false)).toBe('Oct 2026');
  });
});
