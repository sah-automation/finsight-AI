'use client';

import { useState, useSyncExternalStore } from 'react';
import Link from 'next/link';
import { usePathname } from 'next/navigation';

import { ChevronIcon, GearIcon } from '@/components/shell/icons';
import { settingsSectionsFor } from '@/lib/auth/permissions';
import { cn } from '@/lib/cn';
import { messages } from '@/lib/messages';

/** `usePathname()` never carries the hash, and a hash change never changes the
    path, so the selected sub-page needs its own store. Prototype `route()` in
    settings.html reads `location.hash` the same way and re-marks both lists on
    every `hashchange`. */
function subscribe(onStoreChange: () => void): () => void {
  window.addEventListener('hashchange', onStoreChange);
  return () => window.removeEventListener('hashchange', onStoreChange);
}

function getSnapshot(): string {
  return window.location.hash;
}

function getServerSnapshot(): string {
  return '';
}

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
  const hash = useSyncExternalStore(subscribe, getSnapshot, getServerSnapshot);
  const currentRouteIsSettings = pathname.startsWith('/settings');
  const [manuallyExpanded, setManuallyExpanded] = useState<boolean | null>(null);
  const expanded = manuallyExpanded ?? currentRouteIsSettings;
  const sections = settingsSectionsFor(permissions);
  // Prototype `route()`: an unknown or empty hash falls back to Profile.
  const requested = hash.slice(1);
  const selectedId = sections.some((section) => section.id === requested)
    ? requested
    : 'profile';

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
          'flex h-11 w-full items-center gap-2 rounded-md px-3 text-sm hover:bg-subtle sm:h-9',
          collapsed && 'justify-center px-0',
          // Mutually exclusive text colours: `cn` joins rather than merges, so
          // leaving `text-secondary` in place would leave the winner to
          // stylesheet order (see Button's size class sets).
          currentRouteIsSettings ? 'font-medium text-primary' : 'text-secondary',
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
            const active = currentRouteIsSettings && selectedId === section.id;
            return (
              <li key={section.id}>
                <Link
                  href={section.href}
                  aria-current={active ? 'page' : undefined}
                  onClick={(e) => {
                    const sectionHash = section.href.split('#').pop();
                    // When already on /settings, Next.js Link would call
                    // pushState(/settings#hash) which does NOT fire hashchange,
                    // so SettingsScreen never switches panes. Prevent that and
                    // set location.hash directly so the hashchange listener in
                    // SettingsScreen picks it up (same approach as the mobile
                    // tab bar in settings-client.tsx). From other pages, let
                    // Link navigate normally; SettingsScreen resolves the hash
                    // on mount.
                    if (sectionHash && pathname === '/settings') {
                      e.preventDefault();
                      location.hash = `#${sectionHash}`;
                    }
                    onNavigate?.();
                  }}
                  className={cn(
                    'flex h-8 items-center rounded-md px-3 text-[13px] hover:bg-subtle',
                    // Mutually exclusive text colours: `cn` joins rather than
                    // merges, so `text-secondary` beside `text-primary` would
                    // leave the winner to stylesheet order and the selected
                    // link would keep painting grey (prototype `.subs
                    // a[aria-current]` outranks `.subs a` by specificity).
                    active
                      ? 'bg-subtle font-medium text-primary'
                      : 'text-secondary',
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
