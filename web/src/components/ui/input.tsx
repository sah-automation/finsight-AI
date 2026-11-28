import type { ComponentProps } from 'react';

import { cn } from '@/lib/cn';

export type InputProps = ComponentProps<'input'>;

/**
 * UI_STANDARDS §11 sizes (desktop / 900px and down): Input 40px with 14px
 * text, 44px with 16px text on phones (16px stops iPhone zoom) — the
 * prototype's `.input` (`height:40px`, `height:44px!important` at 900 and
 * down). Read-only fields take the prototype's `.input[readonly]` colours
 * as a mutually exclusive class set because `cn` joins rather than merges.
 */
export function Input({ className, readOnly, ...props }: InputProps) {
  return (
    <input
      readOnly={readOnly}
      className={cn(
        'h-11 w-full rounded-md border border-line-strong px-3 text-base shell:h-10 shell:text-sm',
        readOnly
          ? 'bg-subtle text-secondary cursor-default'
          : 'bg-surface text-primary',
        'placeholder:text-muted',
        'focus-visible:border-focus focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus',
        'disabled:cursor-not-allowed disabled:bg-subtle disabled:text-muted',
        'aria-invalid:border-negative',
        className,
      )}
      {...props}
    />
  );
}
