'use client';

import { useEffect, useRef } from 'react';

import { CloseIcon, SearchIcon } from '@/components/shell/icons';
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
        className="fixed inset-0 z-40 bg-inverse/35 shell:hidden"
      />
      <aside
        id="shell-mobile-drawer"
        role="dialog"
        aria-modal="true"
        aria-label={messages.shell.navigationMenu}
        onKeyDown={(event) => {
          // UI_STANDARDS §14: the nav drawer closes on Esc; the Shell's
          // onClose returns focus to the menu button that opened it.
          if (event.key === 'Escape') {
            event.preventDefault();
            event.stopPropagation();
            onClose();
            return;
          }
          trapFocus(event);
        }}
        className="fixed inset-y-0 left-0 z-50 flex w-[280px] max-w-[86vw] flex-col gap-5 overflow-y-auto border-r border-line bg-surface px-4 py-4 shadow-popover shell:hidden"
      >
        <button
          ref={closeButtonRef}
          type="button"
          aria-label={messages.shell.closeMenu}
          onClick={onClose}
          className="absolute top-2 right-2 flex min-h-11 min-w-11 items-center justify-center rounded-md text-secondary hover:bg-subtle hover:text-primary"
        >
          <CloseIcon className="size-4" />
        </button>
        <div className="flex flex-col pr-11">
          <div className="flex items-center gap-2">
            <span
              aria-hidden="true"
              className="flex size-6 shrink-0 items-center justify-center rounded-md bg-inverse text-xs font-semibold text-inverse-text"
            >
              F
            </span>
            <p className="text-base font-semibold text-primary">{messages.productName}</p>
          </div>
          <p className="mt-0.5 truncate text-xs leading-4 text-muted">{user.company_name}</p>
        </div>
        <button
          type="button"
          // The visible text ("Search" + command key) must be part of the
          // accessible name (axe label-content-name-mismatch, UI_STANDARDS §14).
          // On mobile, the command key is hidden, so we add a visually hidden
          // span with the full label to provide the accessible name.
          onClick={() => {
            onClose();
            onOpenCommand();
          }}
          className="flex h-11 w-full items-center gap-2 rounded-md border border-line bg-surface px-3 text-sm text-muted hover:bg-subtle hover:text-primary sm:h-9"
        >
          <SearchIcon className="size-4 shrink-0" />
          <>
            <span className="flex-1 text-left">{messages.shell.search}</span>
            {' '}
            <kbd className="rounded border border-b-2 border-line-strong bg-subtle px-[5px] font-mono text-[11px] leading-4 font-medium text-secondary max-sm:hidden">
              {commandKey}
            </kbd>
          </>
          {/* Visually hidden label for mobile (command key hidden) and screen readers */}
          <span className="sr-only">{messages.shell.search} {commandKey}</span>
        </button>
        <div className="flex-none">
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
          className="flex w-full items-center justify-between rounded-md px-3 py-1.5 text-xs leading-4 text-muted hover:bg-subtle hover:text-primary max-sm:hidden"
        >
          <span>{messages.shell.keyboardShortcuts}</span>
          <kbd className="rounded border border-b-2 border-line-strong bg-subtle px-[5px] font-mono text-[11px] leading-4 font-medium text-secondary">
            ?
          </kbd>
        </button>
        <div className="mt-auto border-t border-line pt-4">
          <UserMenu user={user} />
        </div>
      </aside>
    </>
  );
}
