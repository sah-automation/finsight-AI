'use client';

import * as React from 'react';

import { cn } from '@/lib/cn';

export interface SelectProps
  extends React.SelectHTMLAttributes<HTMLSelectElement> {
  value?: string;
  onValueChange?: (value: string) => void;
}

export function Select({
  value,
  onValueChange,
  className,
  ...props
}: SelectProps) {
  return (
    <select
      className={cn(
        'min-h-11 w-full rounded-md border border-line-strong bg-surface px-3 text-sm text-primary',
        'focus-visible:border-focus focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus',
        'disabled:cursor-not-allowed disabled:bg-subtle disabled:text-muted',
        className,
      )}
      value={value}
      onChange={(e) => onValueChange?.(e.target.value)}
      {...props}
    />
  );
}
