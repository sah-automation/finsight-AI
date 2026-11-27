'use client';

import type { ReactNode } from 'react';

import { cn } from '@/lib/cn';

/**
 * The prototype's `.badge` (`prototype/styles.css`): tone comes from the
 * caller, colours from the `.badge.ok/.info/.warn/.bad` tokens only.
 */
export type BadgeTone = 'ok' | 'info' | 'warn' | 'bad';

export interface BadgeProps {
  tone: BadgeTone;
  /** Direction arrow for a change badge (prototype `#up` / `#dn`). */
  direction?: 'up' | 'down';
  className?: string;
  children: ReactNode;
}

export function Badge({ tone, direction, className, children }: BadgeProps) {
  return (
    <span className={cn('badge', tone, className)}>
      {direction ? <DeltaIcon down={direction === 'down'} /> : null}
      {children}
    </span>
  );
}

/** The prototype's `#up` / `#dn` symbols at the size `.badge svg` paints. */
export function DeltaIcon({ down }: { down: boolean }) {
  return (
    <svg
      viewBox="0 0 24 24"
      width="12"
      height="12"
      fill="none"
      stroke="currentColor"
      strokeWidth={1.5}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <path d={down ? 'M12 5v14M5 12l7 7 7-7' : 'M12 19V5M5 12l7-7 7 7'} />
    </svg>
  );
}
