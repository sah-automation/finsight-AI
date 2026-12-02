import type { RefObject } from 'react';
import Link from 'next/link';
import { usePathname } from 'next/navigation';

import { ChevronIcon, MenuIcon, SearchIcon } from '@/components/shell/icons';
import { devMockRecentQuestions } from '@/lib/dev-mock-questions';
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

const KEY_CHIP_CLASS =
  'rounded border border-b-2 border-line-strong bg-subtle px-[5px] font-mono text-[11px] leading-4 font-medium text-secondary';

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
  const pathname = usePathname();
  // The prototype fills the sidebar slot with recent questions only from
  // ask.html; every other screen leaves it empty.
  const onAskRoute = pathname === '/' || pathname === '/ask' || pathname.startsWith('/ask/');

  return (
    <aside
      id="shell-sidebar"
      className={cn(
        'relative hidden shrink-0 flex-col gap-5 border-r border-line bg-surface py-4 shell:flex',
        collapsed ? 'w-16 px-2.5' : 'w-60 px-4',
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
        className="absolute -right-3 top-5 z-10 flex size-6 items-center justify-center rounded-full border border-line-strong bg-surface text-secondary shadow-popover hover:bg-subtle hover:text-primary"
      >
        <ChevronIcon className={cn('size-3.5', !collapsed && 'rotate-180')} />
      </button>
      <div className={cn('flex flex-col', collapsed && 'items-center')}>
        <div className="flex items-center gap-2">
          <span
            aria-hidden="true"
            className="flex size-6 shrink-0 items-center justify-center rounded-md bg-inverse text-xs font-semibold text-inverse-text"
          >
            F
          </span>
          {!collapsed ? (
            <p className="text-base font-semibold text-primary">{messages.productName}</p>
          ) : null}
        </div>
        {!collapsed ? (
          <p className="mt-0.5 truncate text-xs leading-4 text-muted">{user.company_name}</p>
        ) : null}
      </div>
      <button
        type="button"
        // The visible text ("Search" + command key) must be part of the
        // accessible name (axe label-content-name-mismatch, UI_STANDARDS §14).
        // When collapsed, only the icon is visible, so aria-label provides the
        // accessible name. When expanded, the visible text provides it but we
        // also include aria-label for consistency across test environments.
        aria-label={`${messages.shell.search} ${commandKey}`}
        onClick={onOpenCommand}
        className={cn(
          'flex h-9 w-full items-center gap-2 rounded-md border border-line bg-surface px-3 text-sm text-muted hover:bg-subtle hover:text-primary',
          collapsed && 'justify-center px-0',
        )}
      >
        <SearchIcon className="size-4 shrink-0" />
        {!collapsed ? (
          <>
            <span className="flex-1 text-left">{messages.shell.search}</span>
            {' '}
            <span className={KEY_CHIP_CLASS} aria-hidden="false">
              {commandKey}
            </span>
          </>
        ) : null}
        {/* Visually hidden label for when collapsed (icon only) */}
        {collapsed && <span className="sr-only">{messages.shell.search} {commandKey}</span>}
      </button>
      <div className="flex min-h-0 flex-1 flex-col gap-0.5">
        <NavLinks permissions={permissions} collapsed={collapsed} />
        <SettingsNavigation
          permissions={permissions}
          collapsed={collapsed}
          onExpandSidebar={onExpandSidebar}
        />
        {collapsed || !onAskRoute ? null : (
          <RecentQuestions />
        )}
      </div>
      {collapsed ? null : (
        <button
          type="button"
          aria-label={messages.shell.keyboardShortcuts}
          onClick={onOpenShortcuts}
          className="flex w-full items-center justify-between rounded-md px-3 py-1.5 text-xs leading-4 text-muted hover:bg-subtle hover:text-primary"
        >
          <span>{messages.shell.keyboardShortcuts}</span>
          <kbd className={KEY_CHIP_CLASS}>?</kbd>
        </button>
      )}
      <div className="border-t border-line pt-4">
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
    <header className="fixed inset-x-0 top-0 z-30 flex h-12 items-center gap-2 border-b border-line bg-surface px-3 shell:hidden">
      <button
        ref={menuButtonRef}
        type="button"
        aria-label={messages.shell.openMenu}
        aria-expanded={drawerOpen}
        aria-controls="shell-mobile-drawer"
        onClick={onOpenDrawer}
        className="flex min-h-11 min-w-11 items-center justify-center rounded-md text-secondary hover:bg-subtle hover:text-primary"
      >
        <MenuIcon className="size-4" />
      </button>
      <Link
        href="/"
        className="flex items-center gap-2 text-base font-semibold text-primary"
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
        className="ml-auto flex min-h-11 min-w-11 items-center justify-center rounded-md text-secondary hover:bg-subtle hover:text-primary"
      >
        <SearchIcon className="size-4" />
      </button>
    </header>
  );
}

function RecentQuestions() {
  const questions = devMockRecentQuestions();
  if (!questions || questions.length === 0) return null;

  return (
    <section aria-label={messages.shell.recentQuestionsLabel} className="mt-3 flex flex-col gap-0.5">
      <h2 className="text-[12px] leading-[16px] font-medium text-muted">
        {messages.shell.recentQuestions}
      </h2>
      <div className="flex flex-col gap-0.5">
        {questions.map((question) => (
          <a
            key={question.id}
            href="#"
            aria-label={question.question}
            className="flex w-full items-start gap-1 rounded-md border border-transparent bg-transparent px-3 py-2 text-[13px] text-secondary whitespace-nowrap overflow-hidden text-overflow-ellipsis hover:bg-subtle hover:text-primary focus-visible:ring-2 focus-visible:ring-accent focus-visible:outline-none"
          >
            {question.question}
          </a>
        ))}
      </div>
    </section>
  );
}
