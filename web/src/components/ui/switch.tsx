'use client';

import * as React from 'react';

import { cn } from '@/lib/cn';

export interface SwitchProps {
  checked?: boolean;
  defaultChecked?: boolean;
  onCheckedChange?: (checked: boolean) => void;
  disabled?: boolean;
  id?: string;
  className?: string;
  'aria-label'?: string;
  'aria-labelledby'?: string;
}

/**
 * The prototype's `.sw` control (`prototype/settings.html`): a 36×20 button
 * with `role="switch"`. The button *is* the visible pill, so every pixel a
 * user can see toggles it. An sr-only checkbox with a decorative span left
 * the pill dead: `elementFromPoint` on the pill hit the span, never the
 * 1×1 input, so clicks did nothing.
 *
 * The track, knob and on/off colours come from the shared `.sw` rules in
 * globals.css, which mirror the prototype's own styles.
 */
export function Switch({
  checked,
  defaultChecked,
  onCheckedChange,
  disabled,
  id,
  className,
  'aria-label': ariaLabel,
  'aria-labelledby': ariaLabelledBy,
}: SwitchProps) {
  const [internal, setInternal] = React.useState(defaultChecked ?? false);
  const isOn = checked ?? internal;

  const handleClick = () => {
    if (disabled) return;
    const next = !isOn;
    setInternal(next);
    onCheckedChange?.(next);
  };

  return (
    <button
      type="button"
      role="switch"
      id={id}
      aria-checked={isOn}
      aria-label={ariaLabel}
      aria-labelledby={ariaLabelledBy}
      disabled={disabled}
      onClick={handleClick}
      className={cn('sw', className)}
    />
  );
}
