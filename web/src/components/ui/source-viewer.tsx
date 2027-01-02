'use client';

import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
} from 'react';
import { useRouter } from 'next/navigation';

import { Button } from '@/components/ui/button';
import { InlineNotice } from '@/components/ui/inline-notice';
import {
  SourceViewerContent,
  sourceHighlightStart,
} from '@/components/ui/source-viewer-content';
import { messages, sourceViewerNeedsReviewMessage } from '@/lib/messages';
import {
  ApiSessionExpiredError,
  ApiSourceViewerError,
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
type SourceViewerErrorKind = 'busy' | 'unavailable' | 'session_expired' | 'generic';

const UUID_PATTERN = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const EXPIRED_SIGN_IN_PATH = '/sign-in?reason=expired';
const FOCUSABLE_SELECTOR =
  'button:not([disabled]), [href], input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])';

function messageForErrorKind(kind: SourceViewerErrorKind): string {
  switch (kind) {
    case 'busy':
      return messages.results.busy;
    case 'unavailable':
      return messages.results.temporarilyUnavailable;
    case 'session_expired':
      return messages.session.ended;
    default:
      return messages.sourceViewer.error;
  }
}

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
  const router = useRouter();
  const routerRef = useRef(router);
  useEffect(() => {
    routerRef.current = router;
  }, [router]);

  const [state, setState] = useState<SourceViewerState>('loading');
  const [data, setData] = useState<SourceViewerResponse | null>(null);
  const [errorKind, setErrorKind] = useState<SourceViewerErrorKind | null>(null);
  const [originalLoading, setOriginalLoading] = useState(false);
  const [originalError, setOriginalError] = useState<SourceViewerErrorKind | null>(null);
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

  const documentTitle = data?.document_title ?? activeCitation.document_title ?? 'Document';
  const version = useMemo(() => {
    if (data?.version_number !== null && data?.version_number !== undefined) {
      return String(data.version_number);
    }
    const raw = String(activeCitation.document_version ?? '');
    return UUID_PATTERN.test(raw) ? '' : raw;
  }, [data?.version_number, activeCitation.document_version]);
  const page = data?.page_number ?? null;
  const pageTotal = data?.page_count ?? null;
  // "Page X of Y" only when both page_number and page_count exist.
  const pageLabel =
    page !== null && pageTotal !== null ? messages.actions.pageOf(page, pageTotal) : '';
  const category = data?.category ?? activeCitation.category ?? '';
  const period = data?.period ?? activeCitation.period ?? '';
  // Only spreadsheets carry a sheet_name; never invent one from a document heading.
  const sheetName = data?.sheet_name ?? null;
  const documentStatus =
    data?.document_status === 'final'
      ? messages.documents.final
      : data?.document_status === 'draft'
        ? messages.documents.draft
        : '';
  const needsReview = data?.needs_review ?? false;
  const newerVersionAvailable = data?.newer_version_available ?? false;
  const newerVersionId = data?.newer_version_id ?? '';
  const originalAvailable = data?.original_available ?? false;
  // Keep the latest citation available to the fetch effect without making the
  // whole (potentially unstable) object a dependency.
  const activeCitationRef = useRef(activeCitation);
  useEffect(() => {
    activeCitationRef.current = activeCitation;
  }, [activeCitation]);

  useEffect(() => {
    if (!isOpen) return;

    const controller = new AbortController();
    let cancelled = false;
    scrollDoneRef.current = false;
    // eslint-disable-next-line react-hooks/set-state-in-effect -- Setting initial loading state on mount
    setState('loading');
    setData(null);
    setErrorKind(null);

    async function load() {
      try {
        const response = await fetchSourceViewer(activeCitationRef.current, { signal: controller.signal });
        if (cancelled) return;
        setErrorKind(null);
        if (response.status === 'not_available') {
          setData(null);
          setState('not_available');
        } else {
          setData(response);
          setState('success');
        }
      } catch (error) {
        if (cancelled) return;
        if (error instanceof DOMException && error.name === 'AbortError') return;
        setData(null);
        if (error instanceof ApiSessionExpiredError) {
          routerRef.current.replace(EXPIRED_SIGN_IN_PATH);
          setErrorKind('session_expired');
        } else {
          setErrorKind(error instanceof ApiSourceViewerError ? error.kind : 'generic');
        }
        setState('error');
      }
    }

    load();
    return () => {
      cancelled = true;
      controller.abort();
    };
  }, [isOpen, activeDocumentId, activeCitationId, retryCount]);

  // Scroll to highlight after content renders
  useEffect(() => {
    if (state !== 'success' || !contentRef.current || scrollDoneRef.current) return;

    const highlight = data?.highlight;
    if (sourceHighlightStart(highlight) === null && highlight?.highlight_type !== 'table') return;

    // Find the highlighted mark or table region and scroll to it
    const targetEl = contentRef.current.querySelector('mark, tr.hl, th.hl, td.hl');
    if (targetEl && typeof targetEl.scrollIntoView === 'function') {
      targetEl.scrollIntoView({ behavior: 'smooth', block: 'center' });
    }
    scrollDoneRef.current = true;
  }, [state, data?.highlight]);

  const handleOpenOriginal = useCallback(async () => {
    if (!originalAvailable) return;
    setOriginalLoading(true);
    setOriginalError(null);
    // Open the window synchronously in the click handler so Safari does not block it,
    // then navigate to the original link once the API returns it.
    const popup = window.open('', '_blank');
    if (!popup) {
      setOriginalError('generic');
      setOriginalLoading(false);
      return;
    }
    try {
      const response = await fetchOriginalDocument({
        document_id: activeDocumentId,
        citation_id: activeCitationId,
      });
      if (response.original_link) {
        popup.opener = null;
        popup.location.href = response.original_link;
      } else {
        popup.close();
        setOriginalError('generic');
      }
    } catch (error) {
      popup.close();
      if (error instanceof ApiSessionExpiredError) {
        routerRef.current.replace(EXPIRED_SIGN_IN_PATH);
        setOriginalError('session_expired');
      } else if (error instanceof ApiSourceViewerError) {
        setOriginalError(error.kind);
      } else {
        setOriginalError('generic');
      }
    } finally {
      setOriginalLoading(false);
    }
  }, [activeDocumentId, activeCitationId, originalAvailable]);

  const handleCopyCitation = useCallback(async () => {
    const citationText = [
      `Document: ${documentTitle}`,
      version ? `Version: ${version}` : null,
      page !== null ? `Page: ${page}` : null,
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

  const sourceCounter =
    total > 1 ? messages.sourceViewer.sourceOf(activeIndex + 1, total) : '';
  const errorMessage = messageForErrorKind(errorKind ?? 'generic');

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
            {pageLabel && citationList.length <= 1 && (
              <span className="inline-flex items-center rounded-full bg-subtle px-2 py-0.5 text-xs font-medium text-secondary shrink-0">
                {pageLabel}
              </span>
            )}
            {sheetName && (
              <span className="inline-flex items-center rounded-full bg-subtle px-2 py-0.5 text-xs font-medium text-secondary shrink-0">
                {sheetName}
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
          <div className="flex items-center gap-2 shrink-0">
            <Button type="button" variant="ghost" size="icon" onClick={onClose} aria-label={messages.actions.close}>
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
            {(pageLabel || sourceCounter) && (
              <div className="ml-auto flex shrink-0 items-center gap-2 text-xs text-secondary">
                {pageLabel && <span>{pageLabel}</span>}
                {sourceCounter && <span>{sourceCounter}</span>}
              </div>
            )}
          </div>
        )}

        {/* Notices: one wrapper keeps equal top/bottom padding and gap. */}
        {(newerVersionAvailable && newerVersionId && onNewerVersion) ||
        needsReview ||
        originalError ? (
          <div className="px-4 py-4 space-y-4">
            {newerVersionAvailable && newerVersionId && onNewerVersion && (
              <InlineNotice tone="info">
                <div className="flex items-center justify-between gap-2">
                  <span className="text-sm text-primary">
                    {messages.sourceViewer.newerVersionAvailable}
                  </span>
                  <Button type="button" variant="secondary" className="h-8 px-3 text-xs shrink-0" onClick={onNewerVersion}>
                    {messages.sourceViewer.viewNewerVersion}
                  </Button>
                </div>
              </InlineNotice>
            )}

            {needsReview && (
              <InlineNotice tone="warning">
                <span className="text-sm text-primary">
                  {sourceViewerNeedsReviewMessage(data?.needs_review_reason)}
                </span>
              </InlineNotice>
            )}

            {originalError && (
              <InlineNotice tone={originalError === 'session_expired' ? 'info' : 'error'}>
                <span className="text-sm text-primary">
                  {messageForErrorKind(originalError)}
                </span>
              </InlineNotice>
            )}
          </div>
        ) : null}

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
              <InlineNotice tone={errorKind === 'session_expired' ? 'info' : 'error'}>
                <span>{errorMessage}</span>
                {errorKind !== 'session_expired' ? (
                  <div className="mt-2">
                    <Button type="button" variant="secondary" onClick={() => { setRetryCount((n) => n + 1); }}>
                      {messages.actions.tryAgain}
                    </Button>
                  </div>
                ) : null}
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
              <span>{sourceCounter}</span>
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
