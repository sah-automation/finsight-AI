'use client';

import { useCallback } from 'react';
import type { ReactNode } from 'react';

import {
  AlertIcon,
  CheckIcon,
  ClockIcon,
  DocIcon,
  ErrorIcon,
  SortIcon,
  SpinnerIcon,
} from '@/components/shell/icons';
import type { ShellIcon } from '@/components/shell/icons';
import { Button } from '@/components/ui/button';
import { cn } from '@/lib/cn';
import { messages } from '@/lib/messages';

import type { DocumentRecord, DocumentsSortKey, DocumentsView } from './documents-library';
import {
  date,
  daysAgo,
  docName,
  ingestionLabel,
  ingestionState,
  isStaleContent,
  num,
  purgesInDays,
  text,
} from './documents-library';

/** `.badge` tones straight from `prototype/styles.css`. */
const TONE = {
  ok: 'bg-positive-subtle text-positive',
  info: 'bg-info-subtle text-info',
  warn: 'bg-warning-subtle text-warning',
  bad: 'bg-negative-subtle text-negative',
  plain: 'bg-subtle text-secondary',
} as const;

type Tone = keyof typeof TONE;

/** `ST` from `prototype/documents.html`: state → tone + stroke icon. */
const INGESTION: Record<string, { tone: Tone; Icon: ShellIcon }> = {
  ready: { tone: 'ok', Icon: CheckIcon },
  processing: { tone: 'info', Icon: SpinnerIcon },
  committed: { tone: 'info', Icon: SpinnerIcon },
  received: { tone: 'plain', Icon: ClockIcon },
  stored: { tone: 'plain', Icon: ClockIcon },
  needs_review: { tone: 'warn', Icon: AlertIcon },
  failed: { tone: 'bad', Icon: ErrorIcon },
  rejected: { tone: 'bad', Icon: ErrorIcon },
  superseded: { tone: 'plain', Icon: ClockIcon },
  deleted: { tone: 'plain', Icon: ClockIcon },
};

function Badge({
  tone,
  icon,
  children,
}: {
  tone: Tone;
  icon?: ShellIcon;
  children: ReactNode;
}) {
  const Icon = icon;
  return (
    <span
      className={cn(
        'inline-flex h-[22px] items-center gap-1 whitespace-nowrap rounded-sm px-2 text-xs font-medium',
        TONE[tone],
      )}
    >
      {Icon ? <Icon className="size-3" /> : null}
      {children}
    </span>
  );
}

function StatusBadge({ status }: { status: string | null | undefined }) {
  const value = text(status) ?? '';
  if (!value) return <span className="text-secondary">{messages.documents.notAvailable}</span>;
  return (
    <Badge tone={value.toLowerCase() === 'final' ? 'ok' : 'plain'}>
      {value === 'Final' ? messages.documents.final : value === 'Draft' ? messages.documents.draft : value}
    </Badge>
  );
}

function IngestionBadge({ state }: { state: string }) {
  const entry = INGESTION[state] ?? { tone: 'plain' as Tone, Icon: ClockIcon };
  return (
    <Badge tone={entry.tone} icon={entry.Icon}>
      {ingestionLabel(state)}
    </Badge>
  );
}

interface DocumentsTableProps {
  view: DocumentsView;
  documents: DocumentRecord[];
  sortBy: DocumentsSortKey;
  sortDirection: 'asc' | 'desc';
  onToggleSort: (key: DocumentsSortKey) => void;
  canRestore: boolean;
  canPurge: boolean;
  retentionDays: number;
  onOpen: (document: DocumentRecord) => void;
  onRestore: (document: DocumentRecord) => void;
  onPurge: (document: DocumentRecord) => void;
}

interface HeaderCell {
  key: string;
  label: string;
  sortable?: boolean;
  srOnly?: boolean;
}

const LIBRARY_HEADERS: HeaderCell[] = [
  { key: 'name', label: messages.documents.name, sortable: true },
  { key: 'category', label: messages.documents.category },
  { key: 'period', label: messages.documents.period },
  { key: 'status', label: messages.documents.status },
  { key: 'version', label: messages.documents.version },
  { key: 'ingestion', label: messages.documents.ingestionState },
  { key: 'uploadedBy', label: messages.documents.uploadedBy },
  { key: 'updated', label: messages.documents.updated, sortable: true },
];

const BIN_HEADERS: HeaderCell[] = [
  { key: 'name', label: messages.documents.name },
  { key: 'category', label: messages.documents.category },
  { key: 'period', label: messages.documents.period },
  { key: 'version', label: messages.documents.version },
  { key: 'deletedBy', label: messages.documents.deletedBy },
  { key: 'deleted', label: messages.documents.deleted },
  { key: 'purgesIn', label: messages.documents.purgesIn },
  { key: 'actions', label: messages.documents.actions, srOnly: true },
];

/** Desktop cell, then the phone card overrides (`shell.js` `cardify()`). */
const CELL =
  'h-10 px-3 text-left align-middle whitespace-nowrap max-sm:h-auto max-sm:min-h-6 max-sm:px-0 max-sm:py-px max-sm:whitespace-normal max-sm:text-[13px]';
const LABELLED_CELL = cn(
  CELL,
  'max-sm:flex max-sm:items-center max-sm:justify-between max-sm:gap-3 max-sm:text-right',
  'max-sm:before:content-[attr(data-l)] max-sm:before:mr-3 max-sm:before:flex-none max-sm:before:text-left max-sm:before:text-xs max-sm:before:text-muted',
);
const TITLE_CELL = cn(
  CELL,
  'max-sm:block max-sm:border-b max-sm:border-line max-sm:pb-1.5 max-sm:mb-1 max-sm:text-left max-sm:text-sm',
);
const ACTIONS_CELL = cn(
  CELL,
  'max-sm:flex max-sm:flex-wrap max-sm:justify-end max-sm:gap-2 max-sm:pt-1.5',
);

/** Small destructive outline: `.btn.sm.btn-danger` from the prototype. */
const DANGER_SM =
  'min-h-11 px-3 text-[13px] sm:h-8 sm:min-h-8 border-negative text-negative hover:bg-negative-subtle';

export function DocumentsTable({
  view,
  documents,
  sortBy,
  sortDirection,
  onToggleSort,
  canRestore,
  canPurge,
  retentionDays,
  onOpen,
  onRestore,
  onPurge,
}: DocumentsTableProps) {
  const isBin = view === 'recycle';
  const headers = isBin ? BIN_HEADERS : LIBRARY_HEADERS;

  const handleRowKeyDown = useCallback(
    (event: React.KeyboardEvent<HTMLTableRowElement>, document: DocumentRecord) => {
      if (isBin || event.key !== 'Enter') return;
      event.preventDefault();
      onOpen(document);
    },
    [isBin, onOpen],
  );

  return (
    <div className="overflow-auto rounded-md border border-line bg-surface max-sm:overflow-visible max-sm:border-0 max-sm:bg-transparent">
      <table className="w-full border-collapse text-sm max-sm:block">
        <thead className="bg-subtle text-left text-xs font-medium text-secondary max-sm:hidden">
          <tr>
            {headers.map((header) => {
              const active = header.sortable && sortBy === header.key;
              const ariaSort = header.sortable
                ? active
                  ? sortDirection === 'asc'
                    ? 'ascending'
                    : 'descending'
                  : 'none'
                : undefined;
              return (
                <th
                  key={header.key}
                  scope="col"
                  aria-sort={ariaSort}
                  className="sticky top-0 z-1 h-10 whitespace-nowrap bg-subtle px-3 font-medium"
                >
                  {header.sortable ? (
                    <button
                      type="button"
                      className="inline-flex items-center gap-1 font-medium text-inherit"
                      onClick={() => onToggleSort(header.key as DocumentsSortKey)}
                    >
                      {header.srOnly ? (
                        <span className="sr-only">{header.label}</span>
                      ) : (
                        header.label
                      )}
                      <SortIcon className="size-3.5" />
                    </button>
                  ) : header.srOnly ? (
                    <span className="sr-only">{header.label}</span>
                  ) : (
                    header.label
                  )}
                </th>
              );
            })}
          </tr>
        </thead>
        <tbody className="max-sm:block max-sm:w-full">
          {documents.map((document, index) => {
            const isLast = index === documents.length - 1;
            const name = docName(document);
            const state = ingestionState(document);
            const since = num(document.since);
            const rowClass = cn(
              'border-line text-sm',
              // `.tw.cards tr` from `prototype/documents.html`: the row becomes
              // a bordered card once the table collapses into cards at 640px.
              'max-sm:flex max-sm:flex-col max-sm:gap-0.5 max-sm:rounded-md max-sm:border max-sm:p-3 max-sm:mb-2',
              isLast ? '' : 'border-b',
              !isBin && 'cursor-pointer hover:bg-subtle focus-visible:bg-subtle',
              !isBin ? 'max-sm:hover:bg-surface' : '',
              !isBin && document.isNew
                ? 'bg-accent-subtle max-sm:bg-accent-subtle'
                : 'max-sm:bg-surface',
            );
            return (
              <tr
                key={`${text(document.id ?? document.document_id ?? document.documentId) ?? 'row'}-${index}`}
                className={rowClass}
                tabIndex={!isBin ? 0 : undefined}
                onClick={!isBin ? () => onOpen(document) : undefined}
                onKeyDown={!isBin ? (event) => handleRowKeyDown(event, document) : undefined}
              >
                <td className={TITLE_CELL}>
                  <span className="flex items-center gap-2 font-medium max-sm:font-semibold">
                    <DocIcon className="size-4 text-muted" />
                    <span>{name}</span>
                    {!isBin && isStaleContent(document) ? (
                      <span
                        className="text-warning"
                        title={messages.documents.staleReason}
                      >
                        <AlertIcon className="size-3.5" />
                        <span className="sr-only">{messages.documents.staleContent}</span>
                      </span>
                    ) : null}
                  </span>
                </td>
                <td className={LABELLED_CELL} data-l={messages.documents.category}>
                  {text(document.category ?? document.document_category) ??
                    messages.documents.notAvailable}
                </td>
                <td className={LABELLED_CELL} data-l={messages.documents.period}>
                  {text(document.period ?? document.reporting_period) ??
                    messages.documents.notAvailable}
                </td>
                {isBin ? (
                  <>
                    <td className={cn(LABELLED_CELL, 'tabular-nums')} data-l={messages.documents.version}>
                      v{num(document.version ?? document.v) ?? 1}
                    </td>
                    <td className={LABELLED_CELL} data-l={messages.documents.deletedBy}>
                      {text(document.deleted_by ?? document.deletedBy) ??
                        messages.documents.notAvailable}
                    </td>
                    <td className={LABELLED_CELL} data-l={messages.documents.deleted}>
                      {daysAgo(document.deleted_at ?? document.deletedAt, since)}
                    </td>
                    <td className={cn(LABELLED_CELL, 'tabular-nums')} data-l={messages.documents.purgesIn}>
                      {purgesInDays(since, retentionDays)}
                    </td>
                    <td className={ACTIONS_CELL}>
                      {canRestore || canPurge ? (
                        <span className="flex flex-wrap justify-end gap-2">
                          {canRestore ? (
                            <Button
                              type="button"
                              variant="secondary"
                              className={DANGER_SM}
                              onClick={() => onRestore(document)}
                            >
                              {messages.documents.restore}
                            </Button>
                          ) : null}
                          {canPurge ? (
                            <Button
                              type="button"
                              variant="secondary"
                              className={DANGER_SM}
                              onClick={() => onPurge(document)}
                            >
                              {messages.documents.purge}
                            </Button>
                          ) : null}
                        </span>
                      ) : (
                        <span className="text-xs text-muted">{messages.documents.viewOnly}</span>
                      )}
                    </td>
                  </>
                ) : (
                  <>
                    <td className={cn(LABELLED_CELL)} data-l={messages.documents.status}>
                      <StatusBadge status={document.status} />
                    </td>
                    <td className={cn(LABELLED_CELL, 'tabular-nums')} data-l={messages.documents.version}>
                      v{num(document.version ?? document.v) ?? 1}
                    </td>
                    <td className={LABELLED_CELL} data-l={messages.documents.ingestionState}>
                      <IngestionBadge state={state} />
                    </td>
                    <td className={LABELLED_CELL} data-l={messages.documents.uploadedBy}>
                      {text(document.uploaded_by ?? document.uploadedBy) ??
                        messages.documents.notAvailable}
                    </td>
                    <td className={cn(LABELLED_CELL, 'tabular-nums')} data-l={messages.documents.updated}>
                      {date(
                        document.updated_at ??
                          document.updatedAt ??
                          document.created_at ??
                          document.createdAt,
                      )}
                    </td>
                  </>
                )}
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
