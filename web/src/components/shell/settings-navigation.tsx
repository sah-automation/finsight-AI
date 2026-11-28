'use client';

import { useState } from 'react';
import Link from 'next/link';
import { usePathname } from 'next/navigation';

import { ChevronIcon, GearIcon } from '@/components/shell/icons';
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
    <nav aria-label={messages.shell.settingsNavigationLabel}>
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
          'flex h-11 w-full items-center gap-2 rounded-md px-3 text-sm text-secondary hover:bg-subtle hover:text-primary sm:h-9',
          collapsed && 'justify-center px-0',
          currentRouteIsSettings && 'font-medium text-primary',
        )}
      >
        <GearIcon className="size-4 shrink-0" />
        {!collapsed ? <span className="flex-1 text-left">{messages.navigation.settings}</span> : null}
        {!collapsed ? (
          <ChevronIcon
            className={cn(
              'size-3.5 shrink-0 transition-transform duration-150',
              expanded && 'rotate-90',
            )}
          />
        ) : null}
      </button>
      {expanded ? (
        <ul className="mt-0.5 ml-5 flex flex-col gap-0.5 border-l border-line pl-2">
          {sections.map((section) => {
            const active = pathname === section.href;
            return (
              <li key={section.id}>
                <Link
                  href={section.href}
                  aria-current={active ? 'page' : undefined}
                  onClick={(e) => {
                    const hash = section.href.split('#').pop();
                    // When already on /settings, Next.js Link would call
                    // pushState(/settings#hash) which does NOT fire hashchange,
                    // so SettingsScreen never switches panes. Prevent that and
                    // set location.hash directly so the hashchange listener in
                    // SettingsScreen picks it up (same approach as the mobile
                    // tab bar in settings-client.tsx). From other pages, let
                    // Link navigate normally; SettingsScreen resolves the hash
                    // on mount.
                    if (hash && pathname === '/settings') {
                      e.preventDefault();
                      location.hash = `#${hash}`;
                    }
                    onNavigate?.();
                  }}
                  className={cn(
                    'flex h-8 items-center rounded-md px-3 text-[13px] text-secondary hover:bg-subtle hover:text-primary',
                    active && 'bg-subtle font-medium text-primary',
                  )}
                >
                  {messages.shell.settingsSections[section.id]}
                </Link>
              </li>
            );
          })}
        </ul>
      ) : null}
    </nav>
  );
}
