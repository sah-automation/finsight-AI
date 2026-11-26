'use client';

import * as React from 'react';

import { cn } from '@/lib/cn';

export interface SwitchProps
  extends React.InputHTMLAttributes<HTMLInputElement> {
  checked?: boolean;
  defaultChecked?: boolean;
  onCheckedChange?: (checked: boolean) => void;
  disabled?: boolean;
  name?: string;
  id?: string;
  required?: boolean;
  'aria-label'?: string;
  'aria-labelledby'?: string;
}

export function Switch({
  checked,
  defaultChecked,
  onCheckedChange,
  disabled,
  name,
  id,
  required,
  className,
  'aria-label': ariaLabel,
  'aria-labelledby': ariaLabelledBy,
  ...props
}: SwitchProps) {
  const [isChecked, setIsChecked] = React.useState(defaultChecked ?? false);

  const handleChange = (event: React.ChangeEvent<HTMLInputElement>) => {
    const next = event.target.checked;
    setIsChecked(next);
    onCheckedChange?.(next);
  };

  return (
    <span
      className={cn(
        'relative inline-flex shrink-0 cursor-pointer items-center rounded-full border border-transparent bg-subtle transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 disabled:cursor-not-allowed disabled:opacity-50',
        className,
      )}
    >
      <input
        type="checkbox"
        role="switch"
        checked={checked ?? isChecked}
        onChange={handleChange}
        disabled={disabled}
        name={name}
        id={id}
        required={required}
        aria-label={ariaLabel}
        aria-labelledby={ariaLabelledBy}
        aria-checked={checked ?? isChecked}
        className={cn(
          'sr-only peer',
          'focus-visible:outline-none',
          disabled && 'aria-disabled:true',
        )}
        {...props}
      />
      <span
        className={cn(
          'relative inline-block w-9 h-5 mr-2 rounded-full bg-bg-subtle peer-focus:outline-none',
          'after:absolute after:left-[2px] after:top-[2px] after:inline-block after:w-3 after:h-3 after:rounded-full after:bg-white after:transition-all after:content-[""]',
          (checked ?? isChecked) &&
            'after:translate-x-full after:bg-accent bg-inverse',
        )}
      />
    </span>
  );
}
