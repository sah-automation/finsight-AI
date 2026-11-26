'use client';

import { cn } from '@/lib/cn';

/**
 * Dashboard status badge.
 *
 * Colours come from CSS tokens only (no raw hex). Tone derived from
 * computation_status: Draft (computed, good), Estimated (warning),
 * Updating (needs review, may change).
 */
interface BadgeProps {
  status: 'computed' | 'estimated' | 'needs_review';
}

const BADGE_LABEL: Record<string, string> = {
  computed: 'Draft',
  estimated: 'Estimated',
  needs_review: 'Updating',
};

export function Badge({ status }: BadgeProps) {
  return (
    <span
      className={cn(
        'inline-flex items-center gap-1.5 rounded-full border px-2 py-0.5 text-xs font-medium leading-4',
        status === 'computed'
          ? 'border-accent bg-accent-subtle text-accent'
          : status === 'estimated'
            ? 'border-info bg-info-subtle text-info'
            : 'border-negative bg-negative-subtle text-negative',
      )}
    >
      {BADGE_LABEL[status]}
    </span>
  );
}
