import type { RefObject } from 'react';
import { ChevronLeft, ChevronRight, Menu, Search } from 'lucide-react';
import Link from 'next/link';

import type { CurrentUser } from '@/lib/auth/current-user';
import { cn } from '@/lib/cn';
import { messages } from '@/lib/messages';

import { useCommandKey } from './command-key';
import { NavLinks } from './nav-links';
import { SettingsNavigation } from './settings-navigation';
import { UserMenu } from './user-menu';

export interface SidebarProps {
  user: CurrentUser;
  permissions: readonly string[];
  collapsed: boolean;
  onOpenCommand?: () => void;
  onOpenShortcuts: () => void;
  onExpandSidebar: () => void;
  onToggleCollapsed: () => void;
}

export function Sidebar({
  user,
  permissions,
  collapsed,
  onOpenCommand,
  onOpenShortcuts,
  onExpandSidebar,
  onToggleCollapsed,
}: SidebarProps) {
  const commandKey = useCommandKey();

  return (
    <aside
      className={cn(
        'relative hidden shrink-0 flex-col border-r border-line bg-surface shell:flex',
        collapsed ? 'w-16' : 'w-60',
      )}
    >
      <button
        type="button"
        aria-label={
          collapsed ? messages.shell.expandSidebar : messages.shell.collapseSidebar
        }
        aria-expanded={!collapsed}
        aria-controls="shell-sidebar"
        onClick={onToggleCollapsed}
        className="absolute -right-3 top-3 z-10 flex size-6 items-center justify-center rounded-full border border-line bg-surface text-secondary shadow-popover hover:text-primary"
      >
        {collapsed ? (
          <ChevronRight aria-hidden="true" className="size-3" strokeWidth={1.5} />
        ) : (
          <ChevronLeft aria-hidden="true" className="size-3" strokeWidth={1.5} />
        )}
      </button>
      <div id="shell-sidebar" className={cn('px-4 py-5', collapsed && 'px-2')}>
        <div className="flex items-center gap-2">
          <span
            aria-hidden="true"
            className="flex size-8 shrink-0 items-center justify-center rounded-md bg-inverse text-sm font-semibold text-inverse-text"
          >
            F
          </span>
          {!collapsed ? (
            <p className="text-sm font-semibold tracking-tight text-primary">
              {messages.productName}
            </p>
          ) : null}
        </div>
        {!collapsed ? (
          <p className="mt-1 truncate text-xs text-muted">{user.company_name}</p>
        ) : null}
      </div>
      <button
        type="button"
        aria-label={messages.shell.searchPagesAndActions}
        onClick={onOpenCommand}
        className={cn(
          'mx-2 mb-2 flex min-h-11 items-center gap-3 rounded-md px-3 text-sm text-secondary hover:bg-subtle hover:text-primary',
          collapsed && 'justify-center px-0',
        )}
      >
        <Search aria-hidden="true" className="size-4 shrink-0" strokeWidth={1.5} />
        {!collapsed ? <span>{messages.shell.search}</span> : null}
        {!collapsed ? (
          <kbd className="ml-auto rounded border border-line bg-subtle px-1.5 py-0.5 font-mono text-xs text-muted">
            {commandKey}
          </kbd>
        ) : null}
      </button>
      <div className="flex-1 px-2 py-2">
        <NavLinks permissions={permissions} collapsed={collapsed} />
        <SettingsNavigation
          permissions={permissions}
          collapsed={collapsed}
          onExpandSidebar={onExpandSidebar}
        />
      </div>
      <button
        type="button"
        aria-label={messages.shell.keyboardShortcuts}
        onClick={onOpenShortcuts}
        className={cn(
          'mx-2 mb-2 flex min-h-11 items-center gap-3 rounded-md px-3 text-sm text-secondary hover:bg-subtle hover:text-primary',
          collapsed && 'justify-center px-0',
        )}
      >
        {!collapsed ? <span>{messages.shell.keyboardShortcuts}</span> : null}
        <kbd
          className={cn(
            'ml-auto rounded border border-line bg-subtle px-1.5 py-0.5 font-mono text-xs text-muted',
            collapsed && 'ml-0',
          )}
        >
          ?
        </kbd>
      </button>
      <div className="border-t border-line p-2">
        <UserMenu user={user} collapsed={collapsed} />
      </div>
    </aside>
  );
}

export interface MobileHeaderProps {
  drawerOpen: boolean;
  menuButtonRef: RefObject<HTMLButtonElement | null>;
  onOpenDrawer: () => void;
  onOpenCommand: () => void;
}

export function MobileHeader({
  drawerOpen,
  menuButtonRef,
  onOpenDrawer,
  onOpenCommand,
}: MobileHeaderProps) {
  return (
    <header className="fixed inset-x-0 top-0 z-30 flex h-12 items-center justify-between border-b border-line bg-surface px-2 shell:hidden">
      <button
        ref={menuButtonRef}
        type="button"
        aria-label={messages.shell.openMenu}
        aria-expanded={drawerOpen}
        aria-controls="shell-mobile-drawer"
        onClick={onOpenDrawer}
        className="flex min-h-11 min-w-11 items-center justify-center rounded-md text-secondary hover:bg-subtle hover:text-primary"
      >
        <Menu aria-hidden="true" className="size-5" strokeWidth={1.5} />
      </button>
      <Link
        href="/"
        className="flex items-center gap-2 text-sm font-semibold tracking-tight text-primary"
      >
        <span
          aria-hidden="true"
          className="flex size-6 shrink-0 items-center justify-center rounded-md bg-inverse text-xs font-semibold text-inverse-text"
        >
          F
        </span>
        {messages.productName}
      </Link>
      <button
        type="button"
        aria-label={messages.shell.searchPagesAndActions}
        onClick={onOpenCommand}
        className="flex min-h-11 min-w-11 items-center justify-center rounded-md text-secondary hover:bg-subtle hover:text-primary"
      >
        <Search aria-hidden="true" className="size-5" strokeWidth={1.5} />
      </button>
    </header>
  );
}
