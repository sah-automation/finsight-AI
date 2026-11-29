/** Approved copy for the three provider-bill reconciliation states. */

import type { components } from '@/generated/api';
import { messages } from '@/lib/messages';

export type Reconciliation = components['schemas']['ReconciliationStatusResponse'];

/**
 * Build the reconciliation note from the API's measured gap. A missing bill
 * (or a missing status) is reported as "no bill", never as a zero gap and never
 * with a fourth, unapproved message.
 */
export function reconciliationCopy(
  status: Reconciliation | null | undefined,
  fallbackTolerancePercent: number | null | undefined,
): string {
  const tolerancePercent = status?.tolerance_percent ?? fallbackTolerancePercent ?? null;

  if (!status || status.provider_billed_usd === null || status.gap_percent === null) {
    return messages.settings.cost.reconcileNoBill(tolerancePercent);
  }

  return status.within_tolerance
    ? messages.settings.cost.reconcileWithinTolerance(status.gap_percent, tolerancePercent)
    : messages.settings.cost.reconcileOutsideTolerance(status.gap_percent, tolerancePercent);
}
