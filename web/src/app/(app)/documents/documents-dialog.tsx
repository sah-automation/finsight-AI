'use client';

import { useCallback, useEffect, useId, useRef } from 'react';

import { Button } from '@/components/ui/button';
import { messages } from '@/lib/messages';

/**
 * Drawn confirmation dialog matching the prototype's `<dialog id="dlg">`:
 * centred card (max 420px), dimmed backdrop, Cancel / destructive confirm and
 * `Esc` to dismiss. The element is opened as a modal imperatively so React
 * never fights the native `open` attribute.
 */
export interface DocumentsDialogProps {
  open: boolean;
  title: string;
  body: string;
  confirmLabel: string;
  onConfirm: () => void;
  onCancel: () => void;
}

export function DocumentsDialog({
  open,
  title,
  body,
  confirmLabel,
  onConfirm,
  onCancel,
}: DocumentsDialogProps) {
  const dialogRef = useRef<HTMLDialogElement>(null);
  const titleId = useId();

  useEffect(() => {
    const node = dialogRef.current;
    if (!node) return;
    if (open && !node.open) {
      try {
        node.showModal();
      } catch {
        node.setAttribute('open', '');
      }
      return;
    }
    if (!open && node.open) {
      try {
        node.close();
      } catch {
        node.removeAttribute('open');
      }
    }
  }, [open]);

  const handleCancel = useCallback(
    (event: React.FormEvent<HTMLDialogElement>) => {
      event.preventDefault();
      onCancel();
    },
    [onCancel],
  );

  return (
    <dialog
      ref={dialogRef}
      aria-labelledby={titleId}
      onCancel={handleCancel}
      className="m-auto w-[calc(100%-32px)] max-w-[420px] rounded-lg border border-line bg-surface p-6 shadow-[var(--shadow-pop)] [&::backdrop]:bg-inverse [&::backdrop]:opacity-35"
    >
      <h2 id={titleId} className="text-lg font-semibold text-primary">
        {title}
      </h2>
      <p className="mt-2 mb-5 text-sm text-secondary">{body}</p>
      <div className="flex justify-end gap-2">
        <Button type="button" variant="secondary" onClick={onCancel}>
          {messages.documents.cancel}
        </Button>
        <Button type="button" variant="destructive" onClick={onConfirm}>
          {confirmLabel}
        </Button>
      </div>
    </dialog>
  );
}

export interface DocumentConfirmProps {
  open: boolean;
  onConfirm: () => void;
  onCancel: () => void;
}

export function DeleteDocumentDialog({ open, onConfirm, onCancel }: DocumentConfirmProps) {
  return (
    <DocumentsDialog
      open={open}
      title={messages.documents.deleteConfirm}
      body={messages.documents.deleteConfirmBody}
      confirmLabel={messages.documents.deleteConfirmButton}
      onConfirm={onConfirm}
      onCancel={onCancel}
    />
  );
}

export function PurgeDocumentDialog({ open, onConfirm, onCancel }: DocumentConfirmProps) {
  return (
    <DocumentsDialog
      open={open}
      title={messages.documents.purgeConfirm}
      body={messages.documents.purgeConfirmBody}
      confirmLabel={messages.documents.purge}
      onConfirm={onConfirm}
      onCancel={onCancel}
    />
  );
}
