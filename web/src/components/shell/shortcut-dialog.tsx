'use client';

import { useEffect, useRef } from 'react';
import { X } from 'lucide-react';

import { useCommandKey } from '@/components/shell/command-key';
import { messages } from '@/lib/messages';

export interface ShortcutDialogProps {
  open: boolean;
  onClose: () => void;
}

function shortcutRows(commandKey: string) {
  return [
    ['/', messages.shell.shortcutHelp.focusQuestion],
    ['Esc', messages.shell.shortcutHelp.closePanels],
    ['J', messages.shell.shortcutHelp.nextCitation],
    ['K', messages.shell.shortcutHelp.previousCitation],
    [commandKey, messages.shell.shortcutHelp.openCommandMenu],
    ['?', messages.shell.shortcutHelp.showHelp],
  ] as const;
}

export function ShortcutDialog({ open, onClose }: ShortcutDialogProps) {
  const closeButtonRef = useRef<HTMLButtonElement>(null);
  const previousFocusRef = useRef<HTMLElement | null>(null);
  const commandKey = useCommandKey();

  useEffect(() => {
    if (!open) return;
    previousFocusRef.current =
      document.activeElement instanceof HTMLElement ? document.activeElement : null;
    closeButtonRef.current?.focus();
    return () => {
      previousFocusRef.current?.focus();
    };
  }, [open]);

  if (!open) return null;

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
        aria-labelledby="shell-shortcuts-title"
        className="w-full max-w-[560px] rounded-lg border border-line bg-surface shadow-popover"
      >
        <div className="flex items-center justify-between border-b border-line px-4 py-3">
          <h2 id="shell-shortcuts-title" className="text-base font-semibold text-primary">
            {messages.shell.keyboardShortcuts}
          </h2>
          <button
            ref={closeButtonRef}
            type="button"
            aria-label={messages.shell.shortcutHelp.close}
            onClick={onClose}
            onKeyDown={(event) => {
              if (event.key === 'Escape') {
                event.preventDefault();
                event.stopPropagation();
                onClose();
              } else if (event.key === 'Tab') {
                event.preventDefault();
              }
            }}
            className="flex size-8 items-center justify-center rounded-md text-secondary hover:bg-subtle hover:text-primary"
          >
            <X aria-hidden="true" className="size-4" strokeWidth={1.5} />
          </button>
        </div>
        <table className="w-full text-left text-sm">
          <tbody>
            {shortcutRows(commandKey).map(([key, description]) => (
              <tr key={key} className="border-b border-line last:border-b-0">
                <td className="w-32 px-4 py-3 font-mono text-xs text-primary">
                  {key}
                </td>
                <td className="px-4 py-3 text-secondary">{description}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
