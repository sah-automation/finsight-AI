'use client';

import { cn } from '@/lib/cn';
import { useId } from 'react';
import type { ComponentPropsWithoutRef } from 'react';

export interface SegmentedControlOption {
  value: string;
  label: string;
}

export interface SegmentedControlProps
  extends Omit<ComponentPropsWithoutRef<'div'>, 'onChange'> {
  /** Visible label text, also used to build the default aria-labelledby id. */
  label: string;
  /** Explicit id for the label (defaults to a generated id). */
  labelId?: string;
  /** name shared by the radio inputs. */
  name: string;
  options: readonly SegmentedControlOption[];
  value: string;
  onChange: (value: string) => void;
  /** Validation error rendered below the options. */
  error?: string;
  /** Tailwind max-width for the option grid, e.g. `max-w-[280px]`. */
  maxW?: string;
}

export function SegmentedControl({
  label,
  labelId: labelIdProp,
  name,
  options,
  value,
  onChange,
  error,
  maxW,
  className,
  ...props
}: SegmentedControlProps) {
  const generatedId = useId();
  const labelId = labelIdProp ?? generatedId;
  const selected = value.toLowerCase();

  return (
    <div className={cn('flex flex-col gap-1.5', className)} {...props}>
      <span id={labelId} className="text-sm font-medium text-primary">
        {label}
      </span>
      <div
        role="radiogroup"
        className={cn(
          'grid grid-cols-2 rounded-md bg-subtle p-[3px] gap-[3px]',
          maxW,
        )}
        aria-labelledby={labelId}
      >
        {options.map((option) => {
          const active = option.value.toLowerCase() === selected;
          return (
            <label
              key={option.value}
              className={cn(
                'flex items-center justify-center rounded-[6px] py-[7px] cursor-pointer transition-colors duration-150 text-sm font-medium',
                active
                  ? 'bg-surface text-primary shadow-[0_0_0_1px_var(--border-subtle)]'
                  : 'text-secondary',
              )}
            >
              <input
                type="radio"
                name={name}
                value={option.value}
                checked={active}
                onChange={() => onChange(option.value)}
                className="sr-only"
              />
              {option.label}
            </label>
          );
        })}
      </div>
      {error ? (
        <p className="text-xs text-negative">{error}</p>
      ) : null}
    </div>
  );
}
