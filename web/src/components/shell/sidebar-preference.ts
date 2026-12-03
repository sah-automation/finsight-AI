'use client';

import { useCallback, useSyncExternalStore } from 'react';

const STORAGE_KEY = 'fs_side';
const listeners = new Set<() => void>();

function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  window.addEventListener('storage', listener);
  return () => {
    listeners.delete(listener);
    window.removeEventListener('storage', listener);
  };
}

function getSnapshot(): boolean {
  return window.localStorage.getItem(STORAGE_KEY) === '1';
}

function getServerSnapshot(): boolean {
  return false;
}

export function useSidebarPreference(): readonly [boolean, () => void, () => void] {
  const collapsed = useSyncExternalStore(subscribe, getSnapshot, getServerSnapshot);
  const toggle = useCallback(() => {
    const next = !getSnapshot();
    window.localStorage.setItem(STORAGE_KEY, next ? '1' : '0');
    listeners.forEach((listener) => listener());
  }, []);
  const expand = useCallback(() => {
    if (!getSnapshot()) return;
    window.localStorage.setItem(STORAGE_KEY, '0');
    listeners.forEach((listener) => listener());
  }, []);
  return [collapsed, toggle, expand] as const;
}
