'use client';

import { useCallback, useEffect, useRef } from 'react';

import { CloseIcon } from '@/components/shell/icons';
import { Button } from '@/components/ui/button';
import { InlineNotice } from '@/components/ui/inline-notice';
import { cn } from '@/lib/cn';
import { messages } from '@/lib/messages';

import type { DocumentRecord, DocumentVersionRecord } from './documents-library';
import {
  date,
  docName,
  ingestionLabel,
  ingestionState,
  isStaleContent,
  num,
  parseVersions,
  text,
} from './documents-library';

/**
 * Detail drawer matching the prototype's `.drawer`: a 440px right-hand panel
 * (full width on phones) over a dim scrim, closed with `Esc`, the scrim or the
 * close button.
 */
export interface DocumentsDrawerProps {
  open: boolean;
  document: DocumentRecord | null;
  loading: boolean;
  canUpdate: boolean;
  canDelete: boolean;
  onClose: () => void;
  onUpdate: () => void;
  onDelete: () => void;
}

function noteReason(document: DocumentRecord): string | undefined {
  return text(
    document.note ??
      document.reason ??
      document.status_reason ??
      document.ingestion_reason ??
      document.processing_note,
  );
}

function affectedReason(document: DocumentRecord): string | undefined {
  const explicit = text(
    document.aff ?? document.affected_reason ?? document.may_be_affected_reason,
  );
  if (explicit) return explicit;
  return isStaleContent(document) ? messages.documents.staleReason : undefined;
}

function VersionRow({ version, index }: { version: DocumentVersionRecord; index: number }) {
  const label =
    text(version.label ?? version.name) ??
    `${messages.documents.version} ${text(version.version ?? version.version_number) ?? index + 1}`;
  const status = text(version.status ?? version.state);
  const stamp = date(version.created_at ?? version.updated_at ?? version.date);
  return (
    <li className="flex items-center gap-3 border-b border-line p-3 last:border-b-0">
      <span className="font-medium">{label}</span>
      {status ? (
        <span
          className={cn(
            'inline-flex h-[22px] items-center whitespace-nowrap rounded-sm px-2 text-xs font-medium',
            status === 'Final' ? 'bg-positive-subtle text-positive' : 'bg-subtle text-secondary',
          )}
        >
          {status}
        </span>
      ) : null}
      {index === 0 ? (
        <span className="inline-flex h-[22px] items-center whitespace-nowrap rounded-sm bg-info-subtle px-2 text-xs font-medium text-info">
          {messages.documents.latest}
        </span>
      ) : null}
      {stamp ? <span className="ml-auto text-xs text-muted">{stamp}</span> : null}
    </li>
  );
}

export function DocumentsDrawer({
  open,
  document,
  loading,
  canUpdate,
  canDelete,
  onClose,
  onUpdate,
  onDelete,
}: DocumentsDrawerProps) {
  const closeButtonRef = useRef<HTMLButtonElement>(null);

  const handleKeyDown = useCallback(
    (event: KeyboardEvent) => {
      if (event.key === 'Escape') onClose();
    },
    [onClose],
  );

  useEffect(() => {
    if (!open) return;
    closeButtonRef.current?.focus();
    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [open, handleKeyDown]);

  if (!open || !document) return null;

  const name = docName(document);
  const state = ingestionState(document);
  const versions = parseVersions(document);
  const reason = noteReason(document);
  const affected = affectedReason(document);
  const showReason = reason && (state === 'needs_review' || state === 'failed');

  return (
    <>
      <div
        className="fixed inset-0 z-40 bg-inverse opacity-25"
        aria-hidden="true"
        onClick={onClose}
      />
      <aside
        aria-label={messages.documents.drawerLabel}
        className="fixed bottom-0 right-0 top-0 z-50 flex w-[440px] max-w-full flex-col border-l border-line bg-surface shadow-[var(--shadow-pop)]"
      >
        <div className="flex gap-3 border-b border-line p-5">
          <div className="min-w-0 flex-1">
            <h2 className="text-lg font-semibold text-primary">{name}</h2>
            <div className="mt-1.5 flex flex-wrap items-center gap-2 text-xs text-muted">
              <span>{text(document.category ?? document.document_category) ?? messages.documents.notAvailable}</span>
              <span>{text(document.period ?? document.reporting_period) ?? messages.documents.notAvailable}</span>
              <span
                className={cn(
                  'inline-flex h-[22px] items-center whitespace-nowrap rounded-sm px-2 text-xs font-medium',
                  text(document.status)?.toLowerCase() === 'final'
                    ? 'bg-positive-subtle text-positive'
                    : 'bg-subtle text-secondary',
                )}
              >
                {text(document.status) ?? messages.documents.notAvailable}
              </span>
              <span
                className={cn(
                  'inline-flex h-[22px] items-center whitespace-nowrap rounded-sm px-2 text-xs font-medium',
                  state === 'ready'
                    ? 'bg-positive-subtle text-positive'
                    : state === 'processing'
                      ? 'bg-info-subtle text-info'
                      : state === 'needs_review'
                        ? 'bg-warning-subtle text-warning'
                        : state === 'failed'
                          ? 'bg-negative-subtle text-negative'
                          : 'bg-subtle text-secondary',
                )}
              >
                {ingestionLabel(state)}
              </span>
            </div>
          </div>
          <button
            ref={closeButtonRef}
            type="button"
            aria-label={messages.documents.closeDetail}
            className="size-8 shrink-0 rounded-md text-secondary hover:bg-subtle"
            onClick={onClose}
          >
            <CloseIcon className="mx-auto size-4" />
          </button>
        </div>

        <div className="flex flex-1 flex-col gap-5 overflow-auto p-5">
          {loading ? <p className="text-sm text-secondary">{messages.documents.loading}</p> : null}

          {!loading && showReason ? (
            <InlineNotice tone="warning">
              <span>{reason}</span>
            </InlineNotice>
          ) : null}

          {!loading && affected ? (
            <InlineNotice tone="warning">
              <span>
                <strong className="font-semibold">{messages.documents.staleContent}</strong>{' '}
                {affected}
              </span>
            </InlineNotice>
          ) : null}

          {!loading ? (
            <>
              <section>
                <h3 className="mb-2 text-sm font-semibold">{messages.documents.detailTitle}</h3>
                <dl className="grid grid-cols-[120px_1fr] gap-x-3 gap-y-2 text-sm">
                  <dt className="text-muted">{messages.documents.pageCount}</dt>
                  <dd className="tabular-nums">
                    {num(document.page_count ?? document.pageCount ?? document.pages) ??
                      messages.documents.notAvailable}
                  </dd>
                  <dt className="text-muted">{messages.documents.uploadedBy}</dt>
                  <dd>{text(document.uploaded_by ?? document.uploadedBy) ?? messages.documents.notAvailable}</dd>
                  <dt className="text-muted">{messages.documents.updated}</dt>
                  <dd className="tabular-nums">
                    {date(
                      document.updated_at ??
                        document.updatedAt ??
                        document.created_at ??
                        document.createdAt,
                    )}
                  </dd>
                </dl>
              </section>

              <section>
                <h3 className="mb-2 text-sm font-semibold">{messages.documents.versions}</h3>
                {versions.length > 0 ? (
                  <>
                    <ul className="rounded-md border border-line">
                      {versions.map((version, index) => (
                        <VersionRow key={String(version.id ?? index)} version={version} index={index} />
                      ))}
                    </ul>
                    <p className="mt-2 text-xs text-muted">{messages.documents.olderVersions}</p>
                  </>
                ) : (
                  <p className="text-xs text-muted">{messages.documents.versionsPending}</p>
                )}
              </section>
            </>
          ) : null}
        </div>

        {canUpdate || canDelete ? (
          <div className="flex gap-2 border-t border-line px-5 py-4">
            {canUpdate ? (
              <Button type="button" variant="secondary" onClick={onUpdate}>
                {messages.documents.updateDocument}
              </Button>
            ) : null}
            {canDelete ? (
              <Button
                type="button"
                variant="secondary"
                className="border-negative text-negative hover:bg-negative-subtle"
                onClick={onDelete}
              >
                {messages.documents.delete}
              </Button>
            ) : null}
          </div>
        ) : null}
      </aside>
    </>
  );
}
