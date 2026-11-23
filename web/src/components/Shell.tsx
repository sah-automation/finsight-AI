'use client';

import { useEffect, useRef, useState } from 'react';

import { CommandMenu } from '@/components/shell/command-menu';
import { MobileDrawer } from '@/components/shell/mobile-drawer';
import { ShortcutDialog } from '@/components/shell/shortcut-dialog';
import { useSidebarPreference } from '@/components/shell/sidebar-preference';
import { MobileHeader, Sidebar } from '@/components/shell/sidebar';
import type { CurrentUser } from '@/lib/auth/current-user';
import { capabilitiesFor } from '@/lib/auth/permissions';
import { messages } from '@/lib/messages';

export interface ShellProps {
  user: CurrentUser;
  children: React.ReactNode;
}

function isTypingTarget(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) return false;
  return (
    target.tagName === 'INPUT' ||
    target.tagName === 'TEXTAREA' ||
    target.tagName === 'SELECT' ||
    target.isContentEditable
  );
}

export function Shell({ user, children }: ShellProps) {
  const [commandOpen, setCommandOpen] = useState(false);
  const [shortcutsOpen, setShortcutsOpen] = useState(false);
  const [drawerOpen, setDrawerOpen] = useState(false);
  const menuButtonRef = useRef<HTMLButtonElement>(null);
  const [sidebarCollapsed, toggleSidebar, expandSidebar] = useSidebarPreference();
  const permissions = capabilitiesFor(user);

  useEffect(() => {
    const handleKeyDown = (event: KeyboardEvent) => {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 'k') {
        event.preventDefault();
        setShortcutsOpen(false);
        setCommandOpen((open) => !open);
        return;
      }
      if (event.key === 'Escape' && drawerOpen) {
        event.preventDefault();
        setDrawerOpen(false);
        menuButtonRef.current?.focus();
        return;
      }
      if (
        event.key === '/' &&
        !event.metaKey &&
        !event.ctrlKey &&
        !event.altKey &&
        !isTypingTarget(event.target)
      ) {
        const question = document.querySelector<HTMLTextAreaElement>(
          '[data-shell-question]',
        );
        if (question) {
          event.preventDefault();
          question.focus();
        }
        return;
      }
      if (
        event.key === '?' &&
        !event.metaKey &&
        !event.ctrlKey &&
        !event.altKey &&
        !isTypingTarget(event.target)
      ) {
        event.preventDefault();
        setCommandOpen(false);
        setShortcutsOpen(true);
      }
    };
    document.addEventListener('keydown', handleKeyDown);
    return () => document.removeEventListener('keydown', handleKeyDown);
  }, [drawerOpen]);

  return (
    <>
      <a
        href="#main-content"
        className="sr-only rounded-md bg-inverse px-4 py-2 text-sm text-inverse-text focus:not-sr-only focus:absolute focus:left-4 focus:top-4 focus:z-50"
      >
        {messages.navigation.skipToContent}
      </a>
      <div className="mx-auto flex min-h-screen w-full max-w-app">
        <Sidebar
          user={user}
          permissions={permissions}
          collapsed={sidebarCollapsed}
          onOpenCommand={() => setCommandOpen(true)}
          onOpenShortcuts={() => setShortcutsOpen(true)}
          onExpandSidebar={expandSidebar}
          onToggleCollapsed={toggleSidebar}
        />
        <div className="flex min-w-0 flex-1 flex-col">
          <MobileHeader
            drawerOpen={drawerOpen}
            menuButtonRef={menuButtonRef}
            onOpenDrawer={() => setDrawerOpen(true)}
            onOpenCommand={() => setCommandOpen(true)}
          />
          <main
            id="main-content"
            className="flex-1 px-4 pb-6 pt-12 sm:px-6 shell:px-8 shell:py-8"
          >
            {children}
          </main>
        </div>
      </div>
      {drawerOpen ? (
        <MobileDrawer
          user={user}
          permissions={permissions}
          onClose={() => {
            setDrawerOpen(false);
            menuButtonRef.current?.focus();
          }}
          onOpenCommand={() => setCommandOpen(true)}
          onOpenShortcuts={() => setShortcutsOpen(true)}
        />
      ) : null}
      {commandOpen ? (
        <CommandMenu
          open
          permissions={permissions}
          onClose={() => setCommandOpen(false)}
          onOpenShortcuts={() => {
            setCommandOpen(false);
            setShortcutsOpen(true);
          }}
        />
      ) : null}
      {shortcutsOpen ? (
        <ShortcutDialog open onClose={() => setShortcutsOpen(false)} />
      ) : null}
    </>
  );
}
