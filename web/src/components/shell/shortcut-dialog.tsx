'use client';

import { useEffect, useRef } from 'react';

import { useCommandKey } from '@/components/shell/command-key';
import { CloseIcon } from '@/components/shell/icons';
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
      className="fixed inset-0 z-50 flex items-start justify-center bg-inverse/35 px-4 pt-[12vh]"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) onClose();
      }}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="shell-shortcuts-title"
        className="w-full max-w-[560px] rounded-xl border border-line bg-surface p-5 shadow-popover"
      >
        <div className="mb-3 flex items-center justify-between gap-2">
          <h2
            id="shell-shortcuts-title"
            className="text-[18px] leading-[26px] font-semibold text-primary"
          >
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
            <CloseIcon className="size-4" />
          </button>
        </div>
        <table className="w-full text-left">
          <tbody>
            {shortcutRows(commandKey).map(([key, description]) => (
              <tr key={key} className="border-b border-line last:border-b-0">
                <td className="w-[130px] py-2.5 whitespace-nowrap">
                  {key.split(' ').map((part) => (
                    <kbd
                      key={part}
                      className="mr-1 rounded border border-b-2 border-line-strong bg-subtle px-[5px] font-mono text-[11px] leading-4 font-medium text-secondary"
                    >
                      {part}
                    </kbd>
                  ))}
                </td>
                <td className="py-2.5 text-sm text-secondary">{description}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
