'use client';

import { useEffect, useRef } from 'react';
import { Search, X } from 'lucide-react';

import { useCommandKey } from '@/components/shell/command-key';
import { NavLinks } from '@/components/shell/nav-links';
import { SettingsNavigation } from '@/components/shell/settings-navigation';
import { UserMenu } from '@/components/shell/user-menu';
import type { CurrentUser } from '@/lib/auth/current-user';
import { messages } from '@/lib/messages';

export interface MobileDrawerProps {
  user: CurrentUser;
  permissions: readonly string[];
  onClose: () => void;
  onOpenCommand: () => void;
  onOpenShortcuts: () => void;
}

function trapFocus(event: React.KeyboardEvent<HTMLElement>): void {
  if (event.key !== 'Tab') return;
  const focusable = Array.from(
    event.currentTarget.querySelectorAll<HTMLElement>(
      'a[href], button:not([disabled]), input:not([disabled]), [tabindex]:not([tabindex="-1"])',
    ),
  );
  if (focusable.length === 0) return;
  const first = focusable[0];
  const last = focusable[focusable.length - 1];
  if (!first || !last) return;
  if (event.shiftKey && document.activeElement === first) {
    event.preventDefault();
    last.focus();
  } else if (!event.shiftKey && document.activeElement === last) {
    event.preventDefault();
    first.focus();
  }
}

export function MobileDrawer({
  user,
  permissions,
  onClose,
  onOpenCommand,
  onOpenShortcuts,
}: MobileDrawerProps) {
  const closeButtonRef = useRef<HTMLButtonElement>(null);
  const commandKey = useCommandKey();

  useEffect(() => {
    closeButtonRef.current?.focus();
  }, []);

  return (
    <>
      <div
        aria-hidden="true"
        onMouseDown={onClose}
        className="fixed inset-0 z-40 bg-inverse/30 shell:hidden"
      />
      <aside
        id="shell-mobile-drawer"
        role="dialog"
        aria-modal="true"
        aria-label={messages.shell.navigationMenu}
        onKeyDown={trapFocus}
        className="fixed inset-y-0 left-0 z-50 flex w-[280px] max-w-[86vw] flex-col border-r border-line bg-surface shadow-popover shell:hidden"
      >
        <div className="flex items-center justify-between border-b border-line px-4 py-3">
          <p className="text-sm font-semibold tracking-tight text-primary">
            {messages.productName}
          </p>
          <button
            ref={closeButtonRef}
            type="button"
            aria-label={messages.shell.closeMenu}
            onClick={onClose}
            className="flex size-8 items-center justify-center rounded-md text-secondary hover:bg-subtle hover:text-primary"
          >
            <X aria-hidden="true" className="size-4" strokeWidth={1.5} />
          </button>
        </div>
        <div className="px-4 py-3">
          <p className="truncate text-xs text-muted">{user.company_name}</p>
        </div>
        <button
          type="button"
          aria-label={messages.shell.searchPagesAndActions}
          onClick={() => {
            onClose();
            onOpenCommand();
          }}
          className="mx-2 mb-2 flex min-h-11 items-center gap-3 rounded-md px-3 text-sm text-secondary hover:bg-subtle hover:text-primary"
        >
          <Search aria-hidden="true" className="size-4 shrink-0" strokeWidth={1.5} />
          <span className="flex-1 text-left">{messages.shell.search}</span>
          <kbd className="rounded border border-line bg-subtle px-1.5 py-0.5 font-mono text-xs text-muted">
            {commandKey}
          </kbd>
        </button>
        <div className="flex-1 overflow-y-auto px-2 py-2">
          <NavLinks permissions={permissions} onNavigate={onClose} />
          <SettingsNavigation
            permissions={permissions}
            onNavigate={onClose}
          />
        </div>
        <button
          type="button"
          aria-label={messages.shell.keyboardShortcuts}
          onClick={() => {
            onClose();
            onOpenShortcuts();
          }}
          className="mx-2 mb-2 flex min-h-11 items-center gap-3 rounded-md px-3 text-sm text-secondary hover:bg-subtle hover:text-primary"
        >
          <span>{messages.shell.keyboardShortcuts}</span>
          <kbd className="ml-auto rounded border border-line bg-subtle px-1.5 py-0.5 font-mono text-xs text-muted">
            ?
          </kbd>
        </button>
        <div className="border-t border-line p-2">
          <UserMenu user={user} />
        </div>
      </aside>
    </>
  );
}
