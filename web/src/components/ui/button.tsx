import type { ComponentProps } from 'react';

import { cn } from '@/lib/cn';

type ButtonVariant = 'primary' | 'secondary' | 'ghost' | 'destructive';
type ButtonSize = 'default' | 'sm' | 'icon';

export interface ButtonProps extends ComponentProps<'button'> {
  variant?: ButtonVariant;
  size?: ButtonSize;
}

const variantClasses: Record<ButtonVariant, string> = {
  primary: 'bg-inverse text-inverse-text hover:opacity-90',
  secondary: 'border border-line-strong bg-surface text-primary hover:bg-subtle',
  ghost: 'text-secondary hover:bg-subtle hover:text-primary',
  destructive: 'bg-negative text-inverse-text hover:opacity-90',
};

/**
 * UI_STANDARDS §11 sizes (desktop / 900px and down): Button 36 / 44,
 * Small button 32 / 40 (13px text, 12px side padding), matching the
 * prototype's `.btn` and `.btn.sm`. Icon-only buttons use a square hit area
 * with no text padding so the icon is not collapsed by default button sizing.
 * The sizes are mutually exclusive class sets because `cn` joins rather than
 * merges: appending both heights would leave the winner to stylesheet order.
 */
const sizeClasses: Record<ButtonSize, string> = {
  default: 'min-h-11 px-4 text-sm shell:min-h-9',
  sm: 'min-h-10 px-3 text-[13px] shell:min-h-8',
  icon: 'min-h-11 min-w-11 shrink-0 p-0 shell:min-h-9 shell:min-w-9',
};

export function Button({
  type = 'button',
  variant = 'primary',
  size = 'default',
  className,
  ...props
}: ButtonProps) {
  return (
    <button
      type={type}
      className={cn(
        'inline-flex items-center justify-center gap-2 rounded-md font-medium transition-colors duration-150',
        'focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus',
        'disabled:cursor-not-allowed disabled:opacity-60',
        variantClasses[variant],
        sizeClasses[size],
        className,
      )}
      {...props}
    />
  );
}
