'use client';

import { useSyncExternalStore } from 'react';

import { messages } from '@/lib/messages';

const MAC_PATTERN = /Mac|iPhone|iPad/;

function subscribe(): () => void {
  return () => {};
}

function getSnapshot(): string {
  const platform =
    typeof navigator === 'undefined'
      ? ''
      : navigator.platform || navigator.userAgent || '';
  return MAC_PATTERN.test(platform)
    ? messages.shell.commandKeyMac
    : messages.shell.commandKeyOther;
}

function getServerSnapshot(): string {
  return messages.shell.commandKeyOther;
}

/**
 * The command-menu key hint for the current platform: "⌘ K" on Apple
 * devices, "Ctrl K" everywhere else (the same rule as `prototype/shell.js`).
 */
export function useCommandKey(): string {
  return useSyncExternalStore(subscribe, getSnapshot, getServerSnapshot);
}
