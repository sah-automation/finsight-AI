'use client';

import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
} from 'react';

import { Button } from '@/components/ui/button';
import { InlineNotice } from '@/components/ui/inline-notice';
import {
  SourceViewerContent,
  sourceHighlightStart,
} from '@/components/ui/source-viewer-content';
import { messages } from '@/lib/messages';
import {
  fetchOriginalDocument,
  fetchSourceViewer,
  reportWrongSource,
  type SourceViewerCitation,
  type SourceViewerResponse,
} from '@/lib/api/events';

export interface SourceViewerProps {
  citation: SourceViewerCitation;
  isOpen: boolean;
  onClose: () => void;
  onNext?: () => void;
  onPrevious?: () => void;
  onNewerVersion?: () => void;
  hasNext?: boolean;
  hasPrevious?: boolean;
  totalCitations?: number;
  currentCitationIndex?: number;
  /** When provided, renders citation tabs and uses this list for navigation. */
  citations?: SourceViewerCitation[];
  /** Called when a citation tab is selected. */
  onSelectCitation?: (index: number) => void;
  /** Optional class name for the aside container. */
  className?: string;
  /** `overlay` is a fixed sheet/dialog; `inline` lets the host control layout via `className`. */
  layout?: 'overlay' | 'inline';
}

type SourceViewerState = 'loading' | 'error' | 'success' | 'not_available';

function getText(record: SourceViewerResponse | null | undefined, ...names: string[]): string | undefined {
  if (!record) return undefined;
  for (const name of names) {
    const value = record[name as keyof SourceViewerResponse];
    if (typeof value === 'string' && value) return value;
    if (typeof value === 'number' && Number.isFinite(value)) return String(value);
  }
  return undefined;
}

function getNumber(record: SourceViewerResponse | null | undefined, ...names: string[]): number | undefined {
  if (!record) return undefined;
  for (const name of names) {
    const value = record[name as keyof SourceViewerResponse];
    if (typeof value === 'number' && Number.isFinite(value)) {
      return value;
    }
    if (typeof value === 'string') {
      const parsed = Number(value);
      if (Number.isFinite(parsed)) return parsed;
    }
  }
  return undefined;
}

/** Total pages are optional and not yet part of the OpenAPI response shape. */
function getPageTotal(record: SourceViewerResponse | null): number | undefined {
  const raw = (record as Record<string, unknown> | null)?.total_pages;
  const parsed = typeof raw === 'number' ? raw : typeof raw === 'string' ? Number(raw) : NaN;
  return Number.isFinite(parsed) && parsed > 0 ? parsed : undefined;
}

function getBoolean(record: SourceViewerResponse | null | undefined, ...names: string[]): boolean | undefined {
  if (!record) return undefined;
  for (const name of names) {
    const value = record[name as keyof SourceViewerResponse];
    if (typeof value === 'boolean') {
      return value;
    }
  }
  return undefined;
}

const UUID_PATTERN = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const FOCUSABLE_SELECTOR =
  'button:not([disabled]), [href], input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])';

export function SourceViewer({
  citation,
  isOpen,
  onClose,
  onNext,
  onPrevious,
  onNewerVersion,
  hasNext,
  hasPrevious,
  totalCitations,
  currentCitationIndex,
  citations,
  onSelectCitation,
  className,
  layout = 'overlay',
}: SourceViewerProps) {
  const [state, setState] = useState<SourceViewerState>('loading');
  const [data, setData] = useState<SourceViewerResponse | null>(null);
  const [originalLoading, setOriginalLoading] = useState(false);
  const [originalError, setOriginalError] = useState(false);
  const [copied, setCopied] = useState(false);
  const [reported, setReported] = useState(false);
  const [retryCount, setRetryCount] = useState(0);
  const contentRef = useRef<HTMLDivElement>(null);
  const scrollDoneRef = useRef(false);

  const citationList = useMemo(
    () => (citations && citations.length > 0 ? citations : [citation]),
    [citations, citation],
  );
  const activeIndex = useMemo(() => {
    if (currentCitationIndex !== undefined) return currentCitationIndex;
    const byId = citationList.findIndex((item) => item.citation_id === citation.citation_id);
    return byId >= 0 ? byId : 0;
  }, [citationList, citation, currentCitationIndex]);
  const activeCitation = citationList[activeIndex] ?? citation;
  const activeDocumentId = activeCitation.document_id;
  const activeCitationId = activeCitation.citation_id;
  const total = totalCitations ?? citationList.length;
  const canGoPrevious = hasPrevious ?? activeIndex > 0;
  const canGoNext = hasNext ?? activeIndex < total - 1;

  const selectCitation = useCallback((index: number) => {
    if (index < 0 || index >= citationList.length) return;
    onSelectCitation?.(index);
  }, [citationList, onSelectCitation]);

  const goPrevious = useCallback(() => {
    if (onPrevious) { onPrevious(); return; }
    if (onSelectCitation && canGoPrevious) selectCitation(activeIndex - 1);
  }, [onPrevious, onSelectCitation, canGoPrevious, selectCitation, activeIndex]);

  const goNext = useCallback(() => {
    if (onNext) { onNext(); return; }
    if (onSelectCitation && canGoNext) selectCitation(activeIndex + 1);
  }, [onNext, onSelectCitation, canGoNext, selectCitation, activeIndex]);

  const isLoading = state === 'loading';
  const isNotAvailable = state === 'not_available';
  const isError = state === 'error';

  const documentTitle = useMemo(
    () => getText(data!, 'document_title', 'title') ?? activeCitation.document_title ?? 'Document',
    [data, activeCitation.document_title],
  );
  const version = useMemo(() => {
    const raw = getText(data!, 'document_version', 'version', 'version_id') ?? String(activeCitation.document_version ?? '');
    const versionNumber = getText(data!, 'version_number');
    return versionNumber ?? (UUID_PATTERN.test(raw) ? '' : raw);
  }, [data, activeCitation.document_version]);
  const page = useMemo(
    () => getNumber(data!, 'page_number', 'page') ?? Number(activeCitation.page_number ?? NaN),
    [data, activeCitation.page_number],
  );
  const pageTotal = useMemo(() => getPageTotal(data), [data]);
  const hasPage = page !== undefined && !Number.isNaN(page);
  const pageLabel = hasPage
    ? pageTotal !== undefined
      ? messages.actions.pageOf(page, pageTotal)
      : `${messages.actions.page} ${page}`
    : '';
  const category = useMemo(
    () => getText(data!, 'category', 'document_category') ?? activeCitation.category ?? '',
    [data, activeCitation.category],
  );
  const period = useMemo(
    () => getText(data!, 'period', 'document_period') ?? activeCitation.period ?? '',
    [data, activeCitation.period],
  );
  const documentStatus = useMemo(() => {
    const raw = getText(data!, 'document_status') ?? activeCitation.document_status;
    const normalized = raw?.trim().toLowerCase();
    if (normalized === 'committed' || normalized === 'final') return messages.documents.final;
    if (normalized === 'draft') return messages.documents.draft;
    return '';
  }, [data, activeCitation.document_status]);
  const needsReview = useMemo(() => getBoolean(data!, 'needs_review') ?? false, [data]);
  const newerVersionAvailable = useMemo(
    () => getBoolean(data!, 'newer_version_available') ?? false,
    [data],
  );
  const newerVersionId = useMemo(
    () => getText(data!, 'newer_version_id') ?? '',
    [data],
  );
  const originalAvailable = useMemo(
    () => getBoolean(data!, 'original_available') ?? false,
    [data],
  );
  // Keep the latest citation available to the fetch effect without making the
  // whole (potentially unstable) object a dependency.
  const activeCitationRef = useRef(activeCitation);
  useEffect(() => {
    activeCitationRef.current = activeCitation;
  }, [activeCitation]);

  useEffect(() => {
    if (!isOpen) return;

    let cancelled = false;
    scrollDoneRef.current = false;
    // eslint-disable-next-line react-hooks/set-state-in-effect -- Setting initial loading state on mount
    setState('loading');
    setData(null);

    async function load() {
      try {
        const response = await fetchSourceViewer(activeCitationRef.current);
        if (cancelled) return;
        setData(response);
        if (response.status === 'not_available') {
          setState('not_available');
        } else {
          setState('success');
        }
      } catch {
        if (cancelled) return;
        setState('error');
      }
    }

    load();
    return () => {
      cancelled = true;
    };
  }, [isOpen, activeDocumentId, activeCitationId, retryCount]);

  // Scroll to highlight after content renders
  useEffect(() => {
    if (state !== 'success' || !contentRef.current || scrollDoneRef.current) return;

    const highlight = data?.highlight;
    const targetOffset = sourceHighlightStart(highlight);
    if (targetOffset === null) return;

    // Find the highlighted mark or table row and scroll to it
    const targetEl = contentRef.current.querySelector('mark, tr.hl');
    if (targetEl && typeof targetEl.scrollIntoView === 'function') {
      targetEl.scrollIntoView({ behavior: 'smooth', block: 'center' });
    }
    scrollDoneRef.current = true;
  }, [state, data?.highlight]);

  const handleOpenOriginal = useCallback(async () => {
    if (!originalAvailable) return;
    setOriginalLoading(true);
    setOriginalError(false);
    // Open the window synchronously in the click handler so Safari does not block it,
    // then navigate to the original link once the API returns it.
    const popup = window.open('', '_blank');
    try {
      const response = await fetchOriginalDocument({
        document_id: activeDocumentId,
        citation_id: activeCitationId,
      });
      if (response.original_link) {
        if (popup) {
          popup.opener = null;
          popup.location.href = response.original_link;
        } else {
          window.open(response.original_link, '_blank', 'noopener,noreferrer');
        }
      } else {
        popup?.close();
        setOriginalError(true);
      }
    } catch {
      popup?.close();
      setOriginalError(true);
    } finally {
      setOriginalLoading(false);
    }
  }, [activeDocumentId, activeCitationId, originalAvailable]);

  const handleCopyCitation = useCallback(async () => {
    const citationText = [
      `Document: ${documentTitle}`,
      version ? `Version: ${version}` : null,
      page !== undefined && !Number.isNaN(page) ? `Page: ${page}` : null,
      activeCitation.table_id ? `Table: ${activeCitation.table_id}` : null,
      activeCitation.citation_id ? `Citation ID: ${activeCitation.citation_id}` : null,
    ]
      .filter(Boolean)
      .join('\n');

    try {
      await navigator.clipboard.writeText(citationText);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch {
      // ignore
    }
  }, [activeCitation, documentTitle, version, page]);

  const handleReportWrongSource = useCallback(async () => {
    try {
      await reportWrongSource({
        document_id: activeCitation.document_id,
        citation_id: activeCitation.citation_id,
        document_title: documentTitle,
        version,
        page,
        table_id: activeCitation.table_id,
      });
      setReported(true);
      setTimeout(() => setReported(false), 3000);
    } catch {
      // ignore
    }
  }, [activeCitation, documentTitle, version, page]);

  const handleKeyDown = useCallback(
    (event: KeyboardEvent) => {
      const target = event.target as HTMLElement | null;
      const tag = target?.tagName?.toLowerCase();
      const isEditable =
        tag === 'input' ||
        tag === 'textarea' ||
        target?.isContentEditable === true ||
        (typeof target?.closest === 'function' &&
          !!target.closest('[contenteditable]:not([contenteditable="false"])'));
      if (isEditable || event.ctrlKey || event.metaKey || event.altKey) return;
      if (event.key === 'Escape') {
        onClose();
        return;
      }
      if (event.key === 'j' && canGoNext) {
        event.preventDefault();
        goNext();
      } else if (event.key === 'k' && canGoPrevious) {
        event.preventDefault();
        goPrevious();
      }
    },
    [onClose, goNext, goPrevious, canGoNext, canGoPrevious],
  );

  useEffect(() => {
    if (!isOpen) return;
    document.addEventListener('keydown', handleKeyDown as EventListener);
    return () => document.removeEventListener('keydown', handleKeyDown as EventListener);
  }, [isOpen, handleKeyDown]);

  // Focus first control when opened and trap focus inside the panel.
  useEffect(() => {
    if (!isOpen) return;
    const root = contentRef.current;
    const close = root?.querySelector<HTMLElement>('button[aria-label="' + messages.actions.close + '"]');
    if (close) close.focus();
    else {
      const first = root?.querySelector<HTMLElement>(FOCUSABLE_SELECTOR);
      first?.focus();
    }

    const onTab = (e: KeyboardEvent) => {
      if (e.key !== 'Tab') return;
      const panel = contentRef.current;
      if (!panel) return;
      const focusable = Array.from(panel.querySelectorAll<HTMLElement>(FOCUSABLE_SELECTOR));
      if (focusable.length === 0) {
        e.preventDefault();
        return;
      }
      const firstEl = focusable[0]!;
      const active = document.activeElement as HTMLElement | null;
      const activeFocusIndex = active ? focusable.indexOf(active) : -1;
      if (e.shiftKey) {
        e.preventDefault();
        const target = activeFocusIndex > 0 ? focusable[activeFocusIndex - 1]! : focusable[focusable.length - 1]!;
        target.focus();
      } else {
        e.preventDefault();
        const target = activeFocusIndex >= 0 && activeFocusIndex < focusable.length - 1 ? focusable[activeFocusIndex + 1]! : firstEl;
        target.focus();
      }
    };
    document.addEventListener('keydown', onTab);
    return () => document.removeEventListener('keydown', onTab);
  }, [isOpen]);

  const citationLabel = useMemo(() => {
    const parts = [`Citation ${activeIndex + 1}`];
    if (total > 1) {
      parts.push(`of ${total}`);
    }
    return parts.join(' ');
  }, [activeIndex, total]);
  const tabRowLabel = pageTotal !== undefined && pageLabel ? pageLabel : total > 1 ? citationLabel : '';

  if (!isOpen) return null;

  const isInline = layout === 'inline';
  const asideClassName = [
    // .panel/.pscrim implement the prototype breakpoints in globals.css:
    // bottom sheet <=900px, floating 901–1180px, in-flow 480px column >1180px.
    isInline ? '' : 'panel open',
    'flex min-h-0 flex-col',
    className ?? '',
  ].join(' ');

  return (
    <>
      {!isInline ? (
        <div className="pscrim on" onClick={onClose} aria-hidden="true" />
      ) : null}
      <aside
        ref={contentRef}
        data-open={isOpen ? 'true' : 'false'}
        data-testid="shared-source-viewer"
        className={asideClassName}
        role="dialog"
        aria-modal="true"
        aria-label="Source viewer"
        tabIndex={-1}
      >
        {/* Header */}
        <div className="flex items-center justify-between border-b border-line p-4 flex-shrink-0">
          <div className="flex items-center gap-3 min-w-0 flex-1">
            <h2 className="text-base font-semibold text-primary truncate">{documentTitle}</h2>
            {version && (
              <span className="inline-flex items-center rounded-full bg-subtle px-2 py-0.5 text-xs font-medium text-secondary shrink-0">
                {messages.actions.version} {version}
              </span>
            )}
            {pageLabel && (citationList.length <= 1 || pageTotal === undefined) && (
              <span className="inline-flex items-center rounded-full bg-subtle px-2 py-0.5 text-xs font-medium text-secondary shrink-0">
                {pageLabel}
              </span>
            )}
            {category && (
              <span className="inline-flex items-center rounded-full bg-subtle px-2 py-0.5 text-xs font-medium text-secondary shrink-0">
                {category}
              </span>
            )}
            {period && (
              <span className="inline-flex items-center rounded-full bg-subtle px-2 py-0.5 text-xs font-medium text-secondary shrink-0">
                {period}
              </span>
            )}
            {documentStatus && (
              <span className="inline-flex items-center rounded-full bg-subtle px-2 py-0.5 text-xs font-medium text-secondary shrink-0">
                {documentStatus}
              </span>
            )}
          </div>
          <div className="flex items-center gap-2">
            <Button type="button" variant="ghost" className="h-8 w-8 p-0" onClick={onClose} aria-label={messages.actions.close}>
              <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.5" aria-hidden="true">
                <path d="M18 6 6 18M6 6l12 12" />
              </svg>
            </Button>
          </div>
        </div>

        {citationList.length > 1 && (
          <div className="flex min-w-0 items-center gap-2 border-b border-line px-4 py-2">
            <div className="flex min-w-0 items-center gap-2 overflow-x-auto" role="tablist" aria-label={messages.sourceViewer.citation}>
              {citationList.map((item, index) => (
                <button
                  key={item.citation_id || `${item.document_id}-${index}`}
                  role="tab"
                  aria-selected={activeIndex === index}
                  aria-label={`${messages.sourceViewer.citation} ${index + 1}${item.document_title ? `: ${item.document_title}` : ''}`}
                  onClick={() => selectCitation(index)}
                  className={`size-8 shrink-0 rounded-md border text-xs font-medium ${
                    activeIndex === index
                      ? 'border-inverse bg-inverse text-white'
                      : 'border-line text-secondary hover:bg-subtle'
                  }`}
                >
                  {index + 1}
                </button>
              ))}
            </div>
            {tabRowLabel && (
              <span className="ml-auto shrink-0 text-xs text-secondary">{tabRowLabel}</span>
            )}
          </div>
        )}

        {/* Newer version banner */}
        {newerVersionAvailable && newerVersionId && onNewerVersion && (
          <InlineNotice tone="info" className="m-4 rounded-md">
            <div className="flex items-center justify-between">
              <span className="text-sm text-primary">
                {messages.sourceViewer.newerVersionAvailable}
              </span>
              <Button type="button" variant="secondary" className="h-8 px-3 text-xs" onClick={onNewerVersion}>
                {messages.sourceViewer.viewNewerVersion}
              </Button>
            </div>
          </InlineNotice>
        )}

        {/* Needs review badge */}
        {needsReview && (
          <InlineNotice tone="warning" className="mx-4 mb-4 rounded-md">
            <span className="text-sm text-primary">{messages.sourceViewer.needsReview}</span>
          </InlineNotice>
        )}

        {/* Content */}
        <div
          className="flex-1 overflow-y-auto p-4 space-y-4 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus focus-visible:ring-offset-2 focus-visible:ring-offset-surface"
          tabIndex={0}
        >
          {isLoading ? (
            <div className="space-y-4" aria-busy="true" aria-live="polite">
              <p className="text-sm text-secondary">{messages.sourceViewer.loading}</p>
              <div className="h-20 animate-pulse rounded-md bg-subtle" />
              <div className="h-20 animate-pulse rounded-md bg-subtle" />
              <div className="h-20 animate-pulse rounded-md bg-subtle" />
            </div>
          ) : isNotAvailable ? (
            <div className="text-center py-8">
              <InlineNotice tone="error">
                <span>{messages.sourceViewer.notAvailable}</span>
              </InlineNotice>
            </div>
          ) : isError ? (
            <div className="text-center py-8">
              <InlineNotice tone="error">
                <span>{messages.sourceViewer.error}</span>
                <div className="mt-2">
                  <Button type="button" variant="secondary" onClick={() => { setRetryCount((n) => n + 1); }}>
                    {messages.actions.tryAgain}
                  </Button>
                </div>
              </InlineNotice>
            </div>
          ) : data ? (
            <SourceViewerContent data={data} />
          ) : (
            <div className="text-center py-8 text-secondary">
              {messages.sourceViewer.noContent}
            </div>
          )}
        </div>

        {originalError && (
          <InlineNotice tone="error" className="mx-4 mb-4 rounded-md">
            <span className="text-sm text-primary">{messages.sourceViewer.error}</span>
          </InlineNotice>
        )}

        {/* Footer */}
        <div className="border-t border-line p-4 flex-shrink-0 space-y-3">
          <div className="flex flex-wrap items-center gap-2">
            <Button
              type="button"
              variant="secondary"
              className="h-8 px-3 text-xs"
              onClick={handleCopyCitation}
              disabled={copied}
              aria-label={messages.actions.copyCitation}
            >
              {copied ? 'Copied' : messages.actions.copyCitation}
            </Button>
            <Button
              type="button"
              variant="secondary"
              className="h-8 px-3 text-xs"
              onClick={handleReportWrongSource}
              disabled={reported}
              aria-label={messages.actions.reportWrongSource}
            >
              {reported ? 'Reported' : messages.actions.reportWrongSource}
            </Button>
            {originalAvailable && (
              <Button
                type="button"
                variant="primary"
                className="h-8 px-3 text-xs"
                onClick={handleOpenOriginal}
                disabled={originalLoading}
                aria-label={messages.actions.openFullDocument}
              >
                {originalLoading ? 'Loading...' : messages.actions.openFullDocument}
              </Button>
            )}
          </div>

          {/* Navigation for multiple citations */}
          {total > 1 && (
            <div className="flex items-center justify-between text-xs text-secondary">
              <span>{activeIndex + 1} / {total}</span>
              <div className="flex items-center gap-2">
                <Button
                  type="button"
                  variant="secondary"
                  className="h-8 px-3 text-xs"
                  onClick={goPrevious}
                  disabled={!canGoPrevious}
                  aria-label={messages.actions.previous}
                >
                  {messages.actions.previous}
                </Button>
                <Button
                  type="button"
                  variant="secondary"
                  className="h-8 px-3 text-xs"
                  onClick={goNext}
                  disabled={!canGoNext}
                  aria-label={messages.actions.next}
                >
                  {messages.actions.next}
                </Button>
              </div>
            </div>
          )}
        </div>
      </aside>
    </>
  );
}

export default SourceViewer;
