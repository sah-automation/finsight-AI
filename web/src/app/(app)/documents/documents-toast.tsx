'use client';

import { useEffect, useState } from 'react';

import { CheckIcon } from '@/components/shell/icons';
import { cn } from '@/lib/cn';

export interface ToastState {
  id: number;
  message: string;
}

/**
 * Success toast matching the prototype's `.toast`: fixed bottom right (full
 * width between 12px margins on phones), token card with `--shadow-pop`, green
 * check and one line of copy. Auto-dismisses after about 3 seconds.
 */
export function DocumentsToast({ toast }: { toast: ToastState | null }) {
  const [expiredId, setExpiredId] = useState<number | null>(null);

  useEffect(() => {
    if (!toast) return;
    const timer = setTimeout(() => setExpiredId(toast.id), 3200);
    return () => clearTimeout(timer);
  }, [toast]);

  if (!toast || expiredId === toast.id) return null;

  return (
    <div
      role="status"
      aria-live="polite"
      className={cn(
        'fixed bottom-5 right-5 z-30 flex items-center gap-2',
        'max-w-[calc(100%-32px)] rounded-lg border border-line bg-surface px-4 py-[10px] text-[13px] text-primary shadow-[var(--shadow-pop)]',
        'max-sm:left-3 max-sm:right-3 max-sm:bottom-3 max-sm:max-w-none',
      )}
    >
      <CheckIcon className="size-4 shrink-0 text-positive" />
      <span>{toast.message}</span>
    </div>
  );
}
