'use client';

import { useEffect, useState } from 'react';

import { CommandMenu } from '@/components/shell/command-menu';
import { MobileHeader, Sidebar } from '@/components/shell/sidebar';
import type { CurrentUser } from '@/lib/auth/current-user';
import { capabilitiesFor } from '@/lib/auth/permissions';
import { messages } from '@/lib/messages';

export interface ShellProps {
  user: CurrentUser;
  children: React.ReactNode;
}

export function Shell({ user, children }: ShellProps) {
  const [commandOpen, setCommandOpen] = useState(false);
  const permissions = capabilitiesFor(user);

  useEffect(() => {
    const handleKeyDown = (event: KeyboardEvent) => {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 'k') {
        event.preventDefault();
        setCommandOpen((open) => !open);
      }
    };
    document.addEventListener('keydown', handleKeyDown);
    return () => document.removeEventListener('keydown', handleKeyDown);
  }, []);

  return (
    <>
      <a
        href="#main-content"
        className="sr-only rounded-md bg-inverse px-4 py-2 text-sm text-inverse-text focus:not-sr-only focus:absolute focus:left-4 focus:top-4 focus:z-50"
      >
        {messages.navigation.skipToContent}
      </a>
      <div className="mx-auto flex min-h-screen w-full max-w-app">
        <Sidebar user={user} />
        <div className="flex min-w-0 flex-1 flex-col">
          <MobileHeader user={user} />
          <main
            id="main-content"
            className="flex-1 px-4 py-6 sm:px-6 shell:px-8 shell:py-8"
          >
            {children}
          </main>
        </div>
      </div>
      {commandOpen ? (
        <CommandMenu
          open
          permissions={permissions}
          onClose={() => setCommandOpen(false)}
          onOpenShortcuts={() => undefined}
        />
      ) : null}
    </>
  );
}
