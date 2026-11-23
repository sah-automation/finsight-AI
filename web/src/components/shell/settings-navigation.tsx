'use client';

import { useState } from 'react';
import { ChevronDown, Settings } from 'lucide-react';
import Link from 'next/link';
import { usePathname } from 'next/navigation';

import { settingsSectionsFor } from '@/lib/auth/permissions';
import { cn } from '@/lib/cn';
import { messages } from '@/lib/messages';

export interface SettingsNavigationProps {
  permissions: readonly string[];
  collapsed?: boolean;
  onExpandSidebar?: () => void;
  onNavigate?: () => void;
}

export function SettingsNavigation({
  permissions,
  collapsed = false,
  onExpandSidebar,
  onNavigate,
}: SettingsNavigationProps) {
  const pathname = usePathname();
  const currentRouteIsSettings = pathname.startsWith('/settings');
  const [manuallyExpanded, setManuallyExpanded] = useState<boolean | null>(null);
  const expanded = manuallyExpanded ?? currentRouteIsSettings;
  const sections = settingsSectionsFor(permissions);

  return (
    <nav aria-label={messages.shell.settingsNavigationLabel} className="mt-1">
      <button
        type="button"
        aria-label={messages.navigation.settings}
        aria-expanded={expanded}
        aria-current={currentRouteIsSettings ? 'page' : undefined}
        title={collapsed ? messages.navigation.settings : undefined}
        onClick={() => {
          if (collapsed) onExpandSidebar?.();
          setManuallyExpanded(!expanded);
        }}
        className={cn(
          'flex min-h-11 w-full items-center gap-3 rounded-md px-3 text-sm text-secondary hover:bg-subtle hover:text-primary',
          collapsed && 'justify-center px-0',
          currentRouteIsSettings && 'bg-accent-subtle font-medium text-accent',
        )}
      >
        <Settings aria-hidden="true" className="size-4 shrink-0" strokeWidth={1.5} />
        {!collapsed ? <span>{messages.navigation.settings}</span> : null}
        {!collapsed ? (
          <ChevronDown
            aria-hidden="true"
            className={cn(
              'ml-auto size-4 shrink-0 transition-transform',
              expanded && 'rotate-180',
            )}
            strokeWidth={1.5}
          />
        ) : null}
      </button>
      {expanded ? (
        <ul className="ml-5 border-l border-line pl-2">
          {sections.map((section) => (
            <li key={section.id}>
              <Link
                href={section.href}
                onClick={onNavigate}
                className="flex min-h-11 items-center rounded-md px-3 text-sm text-secondary hover:bg-subtle hover:text-primary"
              >
                {messages.shell.settingsSections[section.id]}
              </Link>
            </li>
          ))}
        </ul>
      ) : null}
    </nav>
  );
}
