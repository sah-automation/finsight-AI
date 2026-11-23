'use client';

import { useEffect, useMemo, useRef, useState } from 'react';
import { useRouter } from 'next/navigation';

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
      router.push(command.action.href);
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
        filtered.length === 0 ? 0 : (current + 1) % filtered.length,
      );
    } else if (event.key === 'ArrowUp') {
      event.preventDefault();
      setActiveIndex((current) =>
        filtered.length === 0 ? 0 : (current - 1 + filtered.length) % filtered.length,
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
      className="fixed inset-0 z-50 flex items-start justify-center bg-inverse/30 px-4 pt-[12vh]"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) onClose();
      }}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-label={messages.shell.commandMenu}
        className="w-full max-w-[560px] overflow-hidden rounded-lg border border-line bg-surface shadow-popover"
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
          className="h-12 w-full border-b border-line px-4 text-base text-primary outline-none placeholder:text-muted"
        />
        <ul
          id="shell-command-list"
          role="listbox"
          aria-label={messages.shell.commandMenu}
          className="max-h-80 overflow-y-auto p-2"
        >
          {filtered.map((command, index) => (
            <li
              key={command.id}
              id={`shell-command-${index}`}
              role="option"
              aria-selected={index === activeIndexSafe}
              onMouseDown={(event) => event.preventDefault()}
              onClick={() => run(command)}
              className={`flex min-h-11 cursor-pointer items-center justify-between rounded-md px-3 text-sm ${
                index === activeIndexSafe
                  ? 'bg-accent-subtle text-primary'
                  : 'text-secondary hover:bg-subtle'
              }`}
            >
              <span>{command.label}</span>
              <small className="text-xs text-muted">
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
        <p className="border-t border-line px-4 py-2 text-xs text-muted">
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
