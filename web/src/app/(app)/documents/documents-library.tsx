'use client';

import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useRouter } from 'next/navigation';

import { SearchIcon, UploadIcon } from '@/components/shell/icons';
import { Button } from '@/components/ui/button';
import { InlineNotice } from '@/components/ui/inline-notice';
import { Input } from '@/components/ui/input';
import type { CurrentUser } from '@/lib/auth/current-user';
import { capabilitiesFor, hasPermission } from '@/lib/auth/permissions';
import { API_BASE_PATH } from '@/lib/api/client';
import { cn } from '@/lib/cn';
import { devMockDocuments } from '@/lib/dev-mock-documents';
import { messages } from '@/lib/messages';

import { DeleteDocumentDialog, PurgeDocumentDialog } from './documents-dialog';
import { DocumentsDrawer } from './documents-drawer';
import { DocumentsTable } from './documents-table';
import { DocumentsToast } from './documents-toast';
import type { ToastState } from './documents-toast';

type JsonRecord = Record<string, unknown>;

/**
 * Select sizing shared by the filter row: §13's 44px / 16px on phones, 40px /
 * 14px from the `shell` breakpoint, and the prototype's 140px phone flex basis.
 */
const SELECT_CLASS =
  'h-11 rounded-md border border-line-strong bg-surface px-3 text-base text-primary appearance-auto shell:h-10 shell:text-sm max-[640px]:min-w-0 max-[640px]:flex-1 max-[640px]:basis-[140px]';

export interface DocumentVersionRecord {
  id?: string | null;
  document_id?: string | null;
  documentId?: string | null;
  version?: string | number | null;
  version_number?: string | number | null;
  state?: string | null;
  status?: string | null;
  ingestion_state?: string | null;
  ingestionState?: string | null;
  lifecycle_state?: string | null;
  page_count?: number | string | null;
  pageCount?: number | string | null;
  pages?: number | string | null;
  filename?: string | null;
  label?: string | null;
  name?: string | null;
  date?: string | null;
  created_at?: string | null;
  updated_at?: string | null;
  may_be_affected?: boolean | string | number | null;
  mayBeAffected?: boolean | string | number | null;
  stale?: boolean | string | number | null;
  stale_content?: boolean | string | number | null;
  affected?: boolean | string | number | null;
}

export interface DocumentRecord {
  id?: string | null;
  document_id?: string | null;
  documentId?: string | null;
  filename?: string | null;
  file_name?: string | null;
  name?: string | null;
  title?: string | null;
  category?: string | null;
  document_category?: string | null;
  period?: string | null;
  reporting_period?: string | null;
  status?: string | null;
  state?: string | null;
  ingestion_state?: string | null;
  ingestionState?: string | null;
  lifecycle_state?: string | null;
  page_count?: number | string | null;
  pageCount?: number | string | null;
  pages?: number | string | null;
  uploaded_by?: string | null;
  uploadedBy?: string | null;
  created_at?: string | null;
  createdAt?: string | null;
  updated_at?: string | null;
  updatedAt?: string | null;
  deleted_at?: string | null;
  deletedAt?: string | null;
  deleted_by?: string | null;
  deletedBy?: string | null;
  since?: number | string | null;
  version?: number | string | null;
  v?: number | string | null;
  isNew?: boolean | null;
  may_be_affected?: boolean | string | number | null;
  mayBeAffected?: boolean | string | number | null;
  stale?: boolean | string | number | null;
  stale_content?: boolean | string | number | null;
  affected?: boolean | string | number | null;
  note?: string | null;
  reason?: string | null;
  status_reason?: string | null;
  ingestion_reason?: string | null;
  processing_note?: string | null;
  aff?: string | null;
  affected_reason?: string | null;
  may_be_affected_reason?: string | null;
  versions?: DocumentVersionRecord[] | null;
  document_versions?: DocumentVersionRecord[] | null;
  version_history?: DocumentVersionRecord[] | null;
  history?: DocumentVersionRecord[] | null;
}

export interface DocumentsLibraryProps {
  user?: CurrentUser;
  permissions?: readonly string[];
  retentionDays?: number | string | null;
  initialDocuments?: DocumentRecord[];
  canUpload?: boolean;
  canDelete?: boolean;
}

export function text(value: unknown): string | undefined {
  if (value === null || value === undefined) {
    return undefined;
  }
  const result = String(value).trim();
  return result || undefined;
}

export function num(value: unknown): number | undefined {
  if (value === null || value === undefined || value === '') {
    return undefined;
  }
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed : undefined;
}

function bool(value: unknown): boolean {
  if (value === true || value === 1) {
    return true;
  }
  if (typeof value === 'string') {
    return value.trim().toLowerCase() === 'true' || value.trim().toLowerCase() === 'yes';
  }
  return false;
}

export function date(value: unknown): string {
  const raw = text(value);
  if (!raw) {
    return '';
  }
  const parsed = new Date(raw);
  if (Number.isNaN(parsed.getTime())) {
    return raw;
  }
  return new Intl.DateTimeFormat(undefined, {
    year: 'numeric',
    month: 'short',
    day: 'numeric',
  }).format(parsed);
}

export function idOf(record: unknown): string {
  const candidate =
    record && typeof record === 'object'
      ? (record as Record<string, unknown>)
      : {};
  return String(
    text(
      candidate.id ?? candidate.document_id ?? candidate.documentId,
    ) ?? 'unknown',
  );
}

export function ingestionState(record: DocumentRecord | DocumentVersionRecord): string {
  const value = text(
    record.ingestion_state ??
      record.ingestionState ??
      record.state,
  );
  if (!value) {
    return 'received';
  }
  const normalized = value.toLowerCase().replace(/[^a-z]/g, '');
  if (normalized.includes('need') || normalized.includes('review')) {
    return 'needs_review';
  }
  if (normalized.includes('process')) {
    return 'processing';
  }
  if (normalized.includes('commit')) {
    return 'committed';
  }
  if (normalized.includes('ready')) {
    return 'ready';
  }
  if (normalized.includes('store')) {
    return 'stored';
  }
  if (normalized.includes('fail')) {
    return 'failed';
  }
  if (normalized.includes('reject')) {
    return 'rejected';
  }
  if (normalized.includes('supersede')) {
    return 'superseded';
  }
  if (normalized.includes('delete')) {
    return 'deleted';
  }
  return value.toLowerCase().replace(/\s+/g, '_');
}

export function ingestionLabel(state: string): string {
  const labels: Record<string, string> = {
    received: 'Received',
    stored: 'Stored',
    processing: 'Processing',
    committed: 'Committed',
    ready: 'Ready',
    needs_review: 'Needs review',
    failed: 'Failed',
    rejected: 'Rejected',
    superseded: 'Superseded',
    deleted: 'Deleted',
  };
  return labels[state] ?? state.replace(/_/g, ' ');
}

export function isStaleContent(record: DocumentRecord | DocumentVersionRecord): boolean {
  return (
    bool(record.may_be_affected ?? record.mayBeAffected) ||
    bool(record.stale) ||
    bool(record.stale_content) ||
    bool(record.affected)
  );
}

/** Display name: filename, then the other aliases, then the untitled copy. */
export function docName(record: DocumentRecord): string {
  return (
    text(record.filename ?? record.file_name ?? record.name ?? record.title) ??
    messages.documents.untitled
  );
}

/**
 * "2 days ago" for a recycled row. The API's day counter wins; otherwise the
 * days are derived from `deleted_at`, falling back to "Just now".
 */
export function daysAgo(deletedAt: unknown, since?: number | string | null): string {
  const days = num(since);
  if (days !== undefined) {
    return days <= 0 ? messages.documents.justNow : messages.documents.daysAgo(days);
  }
  const raw = text(deletedAt);
  const parsed = raw ? new Date(raw) : null;
  if (!parsed || Number.isNaN(parsed.getTime())) {
    return messages.documents.justNow;
  }
  const elapsed = Math.floor((Date.now() - parsed.getTime()) / 86_400_000);
  return elapsed <= 0 ? messages.documents.justNow : messages.documents.daysAgo(elapsed);
}

/** Retention left before the purge: `KEEP - days since deleted` (§7.4). */
export function purgesInDays(since: unknown, retentionDays: number): string {
  const elapsed = Math.max(0, num(since) ?? 0);
  return messages.documents.purgesInDays(Math.max(0, retentionDays - elapsed));
}

function normalizeDocument(raw: unknown): DocumentRecord {
  if (raw && typeof raw === 'object') {
    return raw as DocumentRecord;
  }
  return { id: String(raw) };
}

function toList(payload: unknown): DocumentRecord[] {
  if (Array.isArray(payload)) {
    return payload.map(normalizeDocument);
  }
  if (payload && typeof payload === 'object') {
    const record = payload as JsonRecord;
    for (const key of [
      'documents',
      'items',
      'results',
      'records',
      'recycle_bin',
      'deleted_documents',
      'deleted',
    ]) {
      const value = record[key];
      if (Array.isArray(value)) {
        return value.map(normalizeDocument);
      }
    }
    if (record.document && typeof record.document === 'object') {
      return [normalizeDocument(record.document)];
    }
    if (record.data && Array.isArray(record.data)) {
      return record.data.map(normalizeDocument);
    }
  }
  return [];
}

export function parseVersions(detail: unknown): DocumentVersionRecord[] {
  if (!detail || typeof detail !== 'object') {
    return [];
  }
  const record = detail as JsonRecord;
  for (const key of ['versions', 'document_versions', 'version_history', 'history', 'items', 'records', 'results']) {
    const value = record[key];
    if (Array.isArray(value)) {
      return value as DocumentVersionRecord[];
    }
  }
  return [];
}

export type DocumentsView = 'library' | 'recycle';
export type DocumentsSortKey = 'name' | 'updated' | 'period' | 'category';

type View = DocumentsView;

export function DocumentsLibrary({
  user,
  permissions,
  retentionDays,
  initialDocuments,
  canUpload,
  canDelete,
}: DocumentsLibraryProps) {
  const router = useRouter();
  const routerRef = useRef(router);
  useEffect(() => {
    routerRef.current = router;
  }, [router]);
  const resolvedPermissions = permissions ?? (user ? capabilitiesFor(user) : []);
  const uploadAllowed = canUpload ?? hasPermission(resolvedPermissions, 'upload');
  const deleteAllowed = canDelete ?? hasPermission(resolvedPermissions, 'delete');
  const purgeAllowed = hasPermission(resolvedPermissions, 'document_purge');
  // §7.4: the bin actions are shown to upload-capable roles only; a view-only
  // role sees "View only". Purge additionally needs `document_purge`.
  const restoreAllowed = uploadAllowed;

  const [view, setView] = useState<View>('library');
  const [documents, setDocuments] = useState<DocumentRecord[]>(initialDocuments ?? []);
  const [binCount, setBinCount] = useState(0);
  const [loading, setLoading] = useState(!initialDocuments);
  const [error, setError] = useState<string | null>(null);
  const [query, setQuery] = useState('');
  const [categoryFilter, setCategoryFilter] = useState('');
  const [statusFilter, setStatusFilter] = useState('');
  const [ingestionFilter, setIngestionFilter] = useState('');
  const [sortBy, setSortBy] = useState<DocumentsSortKey>('updated');
  const [sortDirection, setSortDirection] = useState<'asc' | 'desc'>('desc');
  const [selected, setSelected] = useState<DocumentRecord | null>(null);
  const [detail, setDetail] = useState<DocumentRecord | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [confirmAction, setConfirmAction] = useState<{
    document: DocumentRecord;
    type: 'delete' | 'purge' | 'restore';
  } | null>(null);
  const [toast, setToast] = useState<ToastState | null>(null);
  const [page, setPage] = useState(1);
  const pageSize = 8;

  const loadDocuments = useCallback(
    async (targetView: View) => {
      setLoading(true);
      setError(null);
      try {
        const response = await fetch(`${API_BASE_PATH}/documents`, {
          method: 'POST',
          credentials: 'same-origin',
          cache: 'no-store',
          headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
          body: JSON.stringify({
            action: targetView === 'recycle' ? 'recycle' : 'list',
            company_id: user?.company_id,
          }),
        });

        if (response.status === 401) {
          throw new Error('session');
        }
        if (!response.ok) {
          throw new Error('request_failed');
        }
        const body = (await response.json().catch(() => null)) as unknown;
        let rows = toList(body);
        if (targetView === 'recycle') {
          rows = rows.filter((item) => Boolean(item.deleted_at ?? item.deletedAt));
        } else {
          rows = rows.filter((item) => !Boolean(item.deleted_at ?? item.deletedAt));
        }
        setDocuments(rows);
        setPage(1);
      } catch (err) {
        if (err instanceof Error && err.message === 'session') {
          routerRef.current.replace('/sign-in?reason=expired');
          return;
        }
        const seeded = devMockDocuments();
        if (seeded) {
          // Development (and the snapshot run) has no backend: replay the
          // prototype's rows instead of an error. A live API never gets here.
          setDocuments(
            targetView === 'recycle'
              ? seeded.filter((row) => Boolean(row.deleted_at ?? row.deletedAt))
              : seeded.filter((row) => !Boolean(row.deleted_at ?? row.deletedAt)),
          );
          setPage(1);
        } else {
          setError(messages.documents.error);
        }
      } finally {
        setLoading(false);
      }
    },
    [user],
  );

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect
    void loadDocuments(view);
  }, [loadDocuments, view]);

  /**
   * The segmented "Recycle bin (N)" label needs the bin size even while the
   * Library is on screen, so it is read separately from the list action.
   */
  const loadBinCount = useCallback(async () => {
    const fallback = devMockDocuments();
    try {
      const response = await fetch(`${API_BASE_PATH}/documents`, {
        method: 'POST',
        credentials: 'same-origin',
        cache: 'no-store',
        headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
        body: JSON.stringify({ action: 'recycle', company_id: user?.company_id }),
      });
      if (response.ok) {
        const body = (await response.json().catch(() => null)) as unknown;
        const rows = toList(body).filter((row) => Boolean(row.deleted_at ?? row.deletedAt));
        setBinCount(rows.length);
        return;
      }
    } catch {
      // Fall through to the development seed when there is one.
    }
    if (fallback) {
      setBinCount(
        fallback.filter((row) => Boolean(row.deleted_at ?? row.deletedAt)).length,
      );
    }
  }, [user]);

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect
    void loadBinCount();
  }, [loadBinCount]);

  const categories = useMemo(
    () =>
      Array.from(
        new Set(
          documents
            .map((doc) => text(doc.category ?? doc.document_category))
            .filter(Boolean),
        ),
      ) as string[],
    [documents],
  );
  const statuses = useMemo(
    () =>
      Array.from(
        new Set(documents.map((doc) => text(doc.status)).filter(Boolean)),
      ) as string[],
    [documents],
  );
  const ingestionStates = useMemo(
    () => Array.from(new Set(documents.map((doc) => ingestionState(doc)))),
    [documents],
  );

  const filteredDocuments = useMemo(() => {
    const needle = query.trim().toLowerCase();
    let result = documents;
    if (needle) {
      result = result.filter((doc) => {
        const name =
          text(doc.filename ?? doc.file_name ?? doc.name ?? doc.title) ?? '';
        return name.toLowerCase().includes(needle);
      });
    }
    if (categoryFilter) {
      result = result.filter(
        (doc) => text(doc.category ?? doc.document_category) === categoryFilter,
      );
    }
    if (statusFilter) {
      result = result.filter((doc) => text(doc.status) === statusFilter);
    }
    if (ingestionFilter) {
      result = result.filter((doc) => ingestionState(doc) === ingestionFilter);
    }
    return result;
  }, [categoryFilter, documents, ingestionFilter, query, statusFilter]);

  const sortedDocuments = useMemo(() => {
    const copy = [...filteredDocuments];
    copy.sort((left, right) => {
      const read = (doc: DocumentRecord): string | number => {
        if (sortBy === 'name') {
          return text(doc.filename ?? doc.file_name ?? doc.name ?? doc.title) ?? '';
        }
        if (sortBy === 'period') {
          return text(doc.period ?? doc.reporting_period) ?? '';
        }
        if (sortBy === 'category') {
          return text(doc.category ?? doc.document_category) ?? '';
        }
        return text(doc.updated_at ?? doc.updatedAt ?? doc.created_at ?? doc.createdAt) ?? '';
      };
      const a = read(left);
      const b = read(right);
      const compare =
        typeof a === 'number' && typeof b === 'number'
          ? a - b
          : String(a).localeCompare(String(b));
      return sortDirection === 'asc' ? compare : -compare;
    });
    return copy;
  }, [filteredDocuments, sortBy, sortDirection]);

  const pageCount = Math.max(1, Math.ceil(sortedDocuments.length / pageSize));
  const currentPage = Math.min(Math.max(page, 1), pageCount);
  const pagedDocuments = useMemo(() => {
    const start = (currentPage - 1) * pageSize;
    return sortedDocuments.slice(start, start + pageSize);
  }, [sortedDocuments, currentPage, pageSize]);

  const openDetail = useCallback(async (doc: DocumentRecord) => {
    setSelected(doc);
    setDetailLoading(true);
    try {
      const response = await fetch(
        `${API_BASE_PATH}/documents/${encodeURIComponent(idOf(doc))}${
          user?.company_id ? `?company_id=${encodeURIComponent(user.company_id)}` : ''
        }`,
        {
          method: 'GET',
          credentials: 'same-origin',
          cache: 'no-store',
          headers: { Accept: 'application/json' },
        },
      );
      if (response.ok) {
        const body = (await response.json().catch(() => null)) as unknown;
        if (body && typeof body === 'object' && !Array.isArray(body)) {
          setDetail(normalizeDocument(body));
        } else {
          const rows = toList(body);
          setDetail(rows[0] ?? doc);
        }
      } else {
        setDetail(doc);
      }
    } catch {
      setDetail(doc);
    } finally {
      setDetailLoading(false);
    }
  }, [user]);

  const executeMutation = useCallback(
    async (document: DocumentRecord, type: 'delete' | 'purge' | 'restore') => {
      const id = idOf(document);
      try {
        let response: Response;
        if (type === 'delete') {
          response = await fetch(`${API_BASE_PATH}/documents`, {
            method: 'POST',
            credentials: 'same-origin',
            cache: 'no-store',
            headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
            body: JSON.stringify({
              action: 'delete',
              delete: true,
              document_id: id,
              id,
              company_id: user?.company_id,
            }),
          });
        } else if (type === 'purge') {
          response = await fetch(`${API_BASE_PATH}/documents`, {
            method: 'POST',
            credentials: 'same-origin',
            cache: 'no-store',
            headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
            body: JSON.stringify({
              action: 'purge',
              purge: true,
              permanent: true,
              document_id: id,
              id,
              company_id: user?.company_id,
            }),
          });
        } else {
          response = await fetch(`${API_BASE_PATH}/documents`, {
            method: 'POST',
            credentials: 'same-origin',
            cache: 'no-store',
            headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
            body: JSON.stringify({
              action: 'restore',
              restore: true,
              document_id: id,
              id,
              company_id: user?.company_id,
            }),
          });
        }

        if (!response.ok) {
          throw new Error('mutation_failed');
        }
        setDocuments((current) => current.filter((item) => idOf(item) !== id));
        setSelected(null);
        setDetail(null);
        setConfirmAction(null);
        if (type === 'delete') {
          setToast({ id: Date.now(), message: messages.documents.deleteSuccess });
        } else if (type === 'purge') {
          setToast({ id: Date.now(), message: messages.documents.purgeSuccess });
        } else {
          setToast({ id: Date.now(), message: messages.documents.restoreSuccess });
        }
        await loadDocuments(view);
        await loadBinCount();
      } catch {
        setError(messages.documents.error);
        setConfirmAction(null);
      }
    },
    [loadBinCount, loadDocuments, view, user],
  );

  const toggleSort = (column: string) => {
    const key = column as 'name' | 'updated' | 'period' | 'category';
    if (sortBy === key) {
      setSortDirection((current) => (current === 'asc' ? 'desc' : 'asc'));
    } else {
      setSortBy(key);
      setSortDirection(key === 'name' || key === 'category' ? 'asc' : 'desc');
    }
  };

  const handleDelete = (doc: DocumentRecord) => {
    setConfirmAction({ document: doc, type: 'delete' });
  };
  // §7.4: only "Delete permanently" and "Delete this document?" ask first;
  // Restore is immediate (prototype: `d.bin=0; render(); flash(...)`).
  const handleRestore = (doc: DocumentRecord) => {
    void executeMutation(doc, 'restore');
  };
  const handlePurge = (doc: DocumentRecord) => {
    setConfirmAction({ document: doc, type: 'purge' });
  };

  const retention = num(retentionDays) ?? 30;
  const hasFilters = Boolean(
    query.trim() || categoryFilter || statusFilter || ingestionFilter,
  );
  const clearFilters = () => {
    setQuery('');
    setCategoryFilter('');
    setStatusFilter('');
    setIngestionFilter('');
    setPage(1);
  };

  const countLabel =
    view === 'recycle'
      ? messages.documents.countDeletedDocuments(sortedDocuments.length)
      : messages.documents.countDocuments(sortedDocuments.length);

  // §7.4 empty states: filtered → "No documents match", an untouched recycle
  // bin → "The recycle bin is empty", an untouched library → "No documents yet".
  const filtersAreEmpty = view === 'library' && documents.length === 0 && !hasFilters;
  const emptyTitle = filtersAreEmpty
    ? messages.documents.emptyNone
    : view === 'recycle' && !hasFilters
      ? messages.documents.emptyRecycle
      : messages.documents.empty;
  const emptyDescription = filtersAreEmpty
    ? undefined
    : view === 'recycle' && !hasFilters
      ? messages.documents.emptyRecycleSub
      : messages.documents.emptySub;

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <header className="flex flex-wrap items-center justify-between gap-3 border-b border-line bg-surface px-4 py-3 shell:px-6 shell:py-4">
        <div className="min-w-0">
          <h1 className="text-lg font-semibold text-primary">
            {messages.navigation.documents}
          </h1>
          <p className="mt-0.5 text-xs text-muted">
            {uploadAllowed ? messages.documents.sub : messages.documents.subViewOnly}
          </p>
        </div>
        {uploadAllowed ? (
          <Button
            type="button"
            variant="primary"
            // Inline with the heading once past the phone breakpoint (prototype
            // switches .bar to a column only at ≤640px).
            className="max-[640px]:w-full px-4 shell:w-auto"
            onClick={() => router.push('/upload')}
          >
            <UploadIcon className="size-4" />
            {messages.documents.upload}
          </Button>
        ) : null}
      </header>

      <div className="flex min-h-0 flex-1 flex-col gap-4 overflow-auto px-4 py-4 shell:px-6 shell:py-6">
        {/* Row 1: view switcher + search (inline together at 768px+, stacked on phones). */}
        <div
          className="flex flex-wrap items-center gap-3 min-w-0 max-[640px]:flex-col max-[640px]:gap-2"
        >
          <div
            role="group"
            aria-label={messages.documents.view}
            className="inline-flex rounded-md bg-subtle p-0.5 max-[640px]:w-full"
          >
            <button
              type="button"
              aria-pressed={view === 'library'}
              onClick={() => {
                setView('library');
                setPage(1);
              }}
              className={cn(
                'h-9 rounded-md px-3 text-13 font-medium shell:h-8 max-[640px]:min-w-0 max-[640px]:flex-1',
                view === 'library'
                  ? 'bg-surface text-primary shadow-[0_0_0_1px_var(--border-subtle)]'
                  : 'text-secondary',
              )}
            >
              {messages.documents.library}
            </button>
            <button
              type="button"
              aria-pressed={view === 'recycle'}
              onClick={() => {
                setView('recycle');
                setPage(1);
              }}
              className={cn(
                'h-9 rounded-md px-3 text-13 font-medium shell:h-8 max-[640px]:min-w-0 max-[640px]:flex-1',
                view === 'recycle'
                  ? 'bg-surface text-primary shadow-[0_0_0_1px_var(--border-subtle)]'
                  : 'text-secondary',
              )}
            >
              {messages.documents.recycleBin}{' '}
              <span className="tabular-nums">({binCount})</span>
            </button>
          </div>
          <div className="relative min-w-[200px] max-w-[300px] flex-1 max-[640px]:min-w-0 max-[640px]:max-w-none max-[640px]:basis-full">
            <SearchIcon className="pointer-events-none absolute left-2.5 top-1/2 size-4 -translate-y-1/2 text-muted" />
            <label htmlFor="documents-search" className="sr-only">
              {messages.documents.searchPlaceholder}
            </label>
            <Input
              id="documents-search"
              type="search"
              placeholder={messages.documents.searchPlaceholder}
              value={query}
              onChange={(event) => setQuery(event.target.value)}
              className="min-h-11 pl-8 text-base shell:min-h-10 shell:text-sm"
            />
          </div>
        </div>

        {/* Row 2: the three filter selects (category, status, ingestion — sort is
             phone-only and hidden here). Inline together at 768px+, stacked on phones. */}
        {view === 'library' ? (
          <div className="flex flex-wrap gap-3 min-w-0 max-[640px]:basis-full">
            <select
              aria-label={messages.documents.category}
              value={categoryFilter}
              onChange={(event) => setCategoryFilter(event.target.value)}
              className={SELECT_CLASS}
            >
              <option value="">{messages.documents.categoryAll}</option>
              {categories.map((item) => (
                <option key={item} value={item}>{item}</option>
              ))}
            </select>
            <select
              aria-label={messages.documents.sort}
              value={`${sortBy}:${sortDirection}`}
              onChange={(event) => {
                const [key, direction] = event.target.value.split(':');
                setSortBy(key as DocumentsSortKey);
                setSortDirection(direction === 'asc' ? 'asc' : 'desc');
              }}
              className={cn(SELECT_CLASS, 'hidden max-[640px]:block')}
            >
              <option value="updated:desc">{messages.documents.sortNewest}</option>
              <option value="updated:asc">{messages.documents.sortOldest}</option>
              <option value="name:asc">{messages.documents.sortName}</option>
            </select>
            <select
              aria-label={messages.documents.status}
              value={statusFilter}
              onChange={(event) => setStatusFilter(event.target.value)}
              className={SELECT_CLASS}
            >
              <option value="">{messages.documents.statusAll}</option>
              {statuses.map((item) => (
                <option key={item} value={item}>{item}</option>
              ))}
            </select>
            <select
              aria-label={messages.documents.ingestionState}
              value={ingestionFilter}
              onChange={(event) => setIngestionFilter(event.target.value)}
              className={SELECT_CLASS}
            >
              <option value="">{messages.documents.ingestionAll}</option>
              {ingestionStates.map((item) => (
                <option key={item} value={item}>
                  {ingestionLabel(item)}
                </option>
              ))}
            </select>
          </div>
        ) : null}

        {view === 'recycle' ? (
          <InlineNotice tone="info">
            <span>{messages.documents.binNotice}</span>
          </InlineNotice>
        ) : null}

        {!loading && !error ? (
          <p className="text-xs text-muted" aria-live="polite">
            {countLabel}
          </p>
        ) : null}

      {loading ? (
        <div className="space-y-3" aria-busy="true" aria-live="polite">
          <p className="text-sm text-secondary">{messages.documents.loading}</p>
          <div className="h-10 animate-pulse rounded-md bg-subtle" />
          <div className="h-10 animate-pulse rounded-md bg-subtle" />
          <div className="h-10 animate-pulse rounded-md bg-subtle" />
        </div>
      ) : null}

      {error && !loading ? (
        <InlineNotice tone="error">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <span>{error}</span>
            <Button
              type="button"
              variant="secondary"
              onClick={() => void loadDocuments(view)}
            >
              {messages.actions.tryAgain}
            </Button>
          </div>
        </InlineNotice>
      ) : null}

      {!loading && !error && sortedDocuments.length > 0 ? (
        <DocumentsTable
          view={view}
          documents={pagedDocuments}
          sortBy={sortBy}
          sortDirection={sortDirection}
          onToggleSort={toggleSort}
          canRestore={restoreAllowed}
          canPurge={purgeAllowed && restoreAllowed}
          retentionDays={retention}
          onOpen={openDetail}
          onRestore={handleRestore}
          onPurge={handlePurge}
        />
      ) : null}

      {!loading && !error && sortedDocuments.length === 0 ? (
        <div className="rounded-md border border-line bg-surface px-4 py-12 text-center">
          <h2 className="mb-1 text-lg font-semibold text-primary">{emptyTitle}</h2>
          {emptyDescription ? (
            <p className="text-sm text-secondary">{emptyDescription}</p>
          ) : null}
          {hasFilters ? (
            <div className="mt-4">
              <Button type="button" variant="secondary" onClick={clearFilters}>
                {messages.documents.clearFilters}
              </Button>
            </div>
          ) : null}
          {filtersAreEmpty && uploadAllowed ? (
            <div className="mt-4">
              <Button type="button" variant="primary" onClick={() => router.push('/upload')}>
                {messages.documents.upload}
              </Button>
            </div>
          ) : null}
        </div>
      ) : null}

      {!loading && !error && pageCount > 1 ? (
        <nav
          aria-label={messages.documents.pagination}
          className="flex items-center justify-between gap-3"
        >
          <Button
            type="button"
            variant="secondary"
            disabled={currentPage === 1}
            onClick={() => setPage(currentPage - 1)}
          >
            {messages.actions.previous}
          </Button>
          <span className="text-xs text-secondary tabular-nums">
            {messages.actions.page} {currentPage} {messages.documents.of} {pageCount}
          </span>
          <Button
            type="button"
            variant="secondary"
            disabled={currentPage === pageCount}
            onClick={() => setPage(currentPage + 1)}
          >
            {messages.actions.next}
          </Button>
        </nav>
      ) : null}

      <DocumentsToast toast={toast} />

      <DeleteDocumentDialog
        open={confirmAction?.type === 'delete' && Boolean(confirmAction.document)}
        onConfirm={() => {
          const doc = confirmAction?.document;
          if (doc) {
            void executeMutation(doc, 'delete');
          }
        }}
        onCancel={() => setConfirmAction(null)}
      />

      <PurgeDocumentDialog
        open={confirmAction?.type === 'purge' && Boolean(confirmAction.document)}
        onConfirm={() => {
          const doc = confirmAction?.document;
          if (doc) {
            void executeMutation(doc, 'purge');
          }
        }}
        onCancel={() => setConfirmAction(null)}
      />

      {selected ? (
        <DocumentsDrawer
          open={true}
          document={detail ?? selected}
          loading={detailLoading}
          canUpdate={uploadAllowed}
          canDelete={deleteAllowed}
          onClose={() => {
            setSelected(null);
            setDetail(null);
          }}
          onUpdate={() => {
            // §7.4: "goes to Upload with Update chosen".
            router.push('/upload?type=update');
          }}
          onDelete={() => {
            if (selected) {
              handleDelete(selected);
            }
          }}
        />
      ) : null}
      </div>
    </div>
  );
}

export default DocumentsLibrary;

// Compatibility aliases for page/route and test imports.
export const DocumentsPageClient = DocumentsLibrary;
export const DocumentsScreen = DocumentsLibrary;
export const DocumentLibrary = DocumentsLibrary;
