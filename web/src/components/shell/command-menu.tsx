'use client';

import { useEffect, useMemo, useRef, useState } from 'react';
import { usePathname, useRouter } from 'next/navigation';

import {
  commandGroupLabel,
  commandsFor,
  type ShellCommand,
} from '@/components/shell/command-model';
import { messages } from '@/lib/messages';

export interface CommandMenuProps {
  open: boolean;
  permissions: readonly string[];
  onClose: () => void;
  onOpenShortcuts: () => void;
}

function matches(command: ShellCommand, query: string): boolean {
  if (!query) return true;
  return `${command.label} ${commandGroupLabel(command.group)}`
    .toLowerCase()
    .includes(query.toLowerCase());
}

export function CommandMenu({
  open,
  permissions,
  onClose,
  onOpenShortcuts,
}: CommandMenuProps) {
  const router = useRouter();
  const pathname = usePathname();
  const inputRef = useRef<HTMLInputElement>(null);
  const previousFocusRef = useRef<HTMLElement | null>(null);
  const [query, setQuery] = useState('');
  const [activeIndex, setActiveIndex] = useState(0);
  const commands = useMemo(() => commandsFor(permissions), [permissions]);
  const filtered = useMemo(
    () => commands.filter((command) => matches(command, query.trim())),
    [commands, query],
  );
  const activeIndexSafe = Math.min(activeIndex, Math.max(filtered.length - 1, 0));

  useEffect(() => {
    if (!open) return;
    previousFocusRef.current =
      document.activeElement instanceof HTMLElement ? document.activeElement : null;
    inputRef.current?.focus();
    return () => {
      previousFocusRef.current?.focus();
    };
  }, [open]);

  if (!open) return null;

  const run = (command: ShellCommand | undefined) => {
    if (!command) return;
    onClose();
    if (command.action.kind === 'route') {
      const { href } = command.action;
      const hashAt = href.indexOf('#');
      const targetPath = hashAt >= 0 ? href.slice(0, hashAt) : href;
      const targetHash = hashAt >= 0 ? href.slice(hashAt) : '';
      // On the settings page, router.push('/settings#audit') is a pushState:
      // it changes the URL but never fires hashchange, so the pane stayed put
      // until the next click. Set the hash directly so the same hashchange
      // listener that the sidebar uses switches the pane immediately.
      if (targetHash && targetPath === pathname) {
        window.location.hash = targetHash;
        return;
      }
      router.push(href);
      return;
    }
    if (command.action.kind === 'shortcuts') {
      onOpenShortcuts();
      return;
    }
    const signOutForm = document.getElementById('shell-sign-out-form');
    if (signOutForm instanceof HTMLFormElement) {
      signOutForm.requestSubmit();
    }
  };

  const handleKeyDown = (event: React.KeyboardEvent<HTMLInputElement>) => {
    if (event.key === 'ArrowDown') {
      event.preventDefault();
      setActiveIndex((current) =>
        filtered.length === 0 ? 0 : Math.min(current + 1, filtered.length - 1),
      );
    } else if (event.key === 'ArrowUp') {
      event.preventDefault();
      setActiveIndex((current) =>
        filtered.length === 0 ? 0 : Math.max(current - 1, 0),
      );
    } else if (event.key === 'Enter') {
      event.preventDefault();
      run(filtered[activeIndexSafe]);
    } else if (event.key === 'Escape') {
      event.preventDefault();
      event.stopPropagation();
      onClose();
    } else if (event.key === 'Tab') {
      event.preventDefault();
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-start justify-center bg-inverse/35 px-4 pt-[12vh]"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) onClose();
      }}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-label={messages.shell.commandMenu}
        className="w-full max-w-[560px] overflow-hidden rounded-xl border border-line bg-surface shadow-popover"
      >
        <input
          ref={inputRef}
          role="combobox"
          aria-expanded="true"
          aria-controls="shell-command-list"
          aria-activedescendant={
            filtered.length > 0 ? `shell-command-${activeIndexSafe}` : undefined
          }
          aria-autocomplete="list"
          placeholder={messages.shell.searchPagesAndActions}
          autoComplete="off"
          value={query}
          onChange={(event) => {
            setQuery(event.target.value);
            setActiveIndex(0);
          }}
          onKeyDown={handleKeyDown}
          className="h-[52px] w-full border-b border-line bg-transparent px-4 text-base text-primary placeholder:text-muted focus-visible:outline-2 focus-visible:outline-offset-[-2px] focus-visible:outline-focus"
        />
        <ul
          id="shell-command-list"
          role="listbox"
          aria-label={messages.shell.commandMenu}
          className="max-h-[340px] overflow-y-auto p-1"
        >
          {filtered.map((command, index) => (
            <li
              key={command.id}
              id={`shell-command-${index}`}
              role="option"
              aria-selected={index === activeIndexSafe}
              onMouseDown={(event) => event.preventDefault()}
              onClick={() => run(command)}
              className={`flex min-h-11 cursor-pointer items-center justify-between gap-2 rounded-md px-3 py-2.5 text-sm ${
                index === activeIndexSafe
                  ? 'bg-subtle text-primary'
                  : 'text-secondary hover:bg-subtle'
              }`}
            >
              <span>{command.label}</span>
              <small className="ml-auto text-xs text-muted">
                {commandGroupLabel(command.group)}
              </small>
            </li>
          ))}
          {filtered.length === 0 ? (
            <li role="presentation" className="px-3 py-4 text-sm text-secondary">
              {messages.shell.noMatchingCommands}
            </li>
          ) : null}
        </ul>
        <p className="border-t border-line px-4 py-2 text-xs leading-4 text-muted">
          {messages.shell.commandHint}
        </p>
        <form
          id="shell-sign-out-form"
          action="/api/auth/sign-out"
          method="post"
          className="hidden"
        />
      </div>
    </div>
  );
}
