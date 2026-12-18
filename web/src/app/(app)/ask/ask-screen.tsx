'use client';

import { useCallback, useEffect, useRef, useState } from 'react';

import { AnswerBlockRenderer } from '@/components/ui/answer-block-renderer';
import { SourceViewerContent } from '@/components/ui/source-viewer-content';
import type { CurrentUser } from '@/lib/auth/current-user';
import { messages } from '@/lib/messages';

import {
  fetchSourceViewer,
  streamAskQuestion,
  type AnswerTableBlock,
  type AskEvent,
  type ChartPayload,
  type SourceViewerCitation,
  type SourceViewerResponse,
} from '@/lib/api/events';

export interface AskScreenProps {
  user: CurrentUser;
  permissions: readonly string[];
}

function statusMessage(status: string): string {
  const value = String(status ?? '').toLowerCase().trim();
  if (value.includes('wak')) return messages.results.wakingUp;
  if (value.includes('busy')) return messages.results.busy;
  if (value.includes('unavail')) return messages.results.temporarilyUnavailable;
  if (value === 'received' || value === 'searching' || value === 'searching_documents')
    return messages.working.search;
  if (value === 'checking_numbers' || value === 'numbers' || value === 'metrics')
    return messages.working.numbers;
  if (
    value === 'checking_evidence' ||
    value === 'verifying_sources' ||
    value === 'verifying' ||
    value === 'sources'
  )
    return messages.working.sources;
  if (value === 'answering' || value === 'generating' || value === 'generating_answer')
    return messages.working.search;
  return messages.working.search;
}

function isNotice(status: string): boolean {
  return status === messages.results.wakingUp || status === messages.results.stillWorking;
}

interface CitationChip {
  n: number;
  documentId: string;
  citationId: string;
  title: string;
  page?: string | number;
  tableId?: string;
  version?: string;
}

function str(value: unknown): string | undefined {
  return typeof value === 'string' && value.length > 0 ? value : undefined;
}

function num(value: unknown): string | number | undefined {
  if (typeof value === 'number') return value;
  if (typeof value === 'string' && value.length > 0) return value;
  return undefined;
}

function toCitationChip(n: number, record: Record<string, unknown>): CitationChip | null {
  const documentId = str(record.document_id) ?? str(record.documentId);
  if (!documentId) return null;
  return {
    n,
    documentId,
    citationId: str(record.citation_id) ?? str(record.citationId) ?? documentId,
    title:
      str(record.document_title) ?? str(record.documentTitle) ?? str(record.title) ?? messages.ask.source,
    page: num(record.page_number) ?? num(record.pageNumber) ?? num(record.page),
    tableId: str(record.table_id) ?? str(tableIdFallback(record)),
    version: str(record.document_version) ?? str(record.documentVersion) ?? str(record.version),
  };
}

function tableIdFallback(record: Record<string, unknown>): unknown {
  return record.table;
}

function citationForSource(chip: CitationChip): SourceViewerCitation {
  return {
    document_id: chip.documentId,
    citation_id: chip.citationId,
    document_title: chip.title,
    document_version: chip.version,
    page_number: chip.page,
    table_id: chip.tableId,
  };
}

function errorNoticeFor(code: string): string {
  if (code === 'busy') return messages.results.busy;
  if (code === 'permission_denied') return messages.permission.denied;
  return messages.results.temporarilyUnavailable;
}

/** Backend reasons like `no_evidence` are internal codes — never render them. */
function isCodeLike(value: string): boolean {
  return /^[a-z0-9_ ]+$/.test(value);
}

const UUID_PATTERN = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

/** Version ids are UUIDs internally; the panel shows a readable version number. */
function readableVersion(value: unknown): string | undefined {
  const text = typeof value === 'number' && Number.isFinite(value) ? String(value) : str(value);
  if (!text || UUID_PATTERN.test(text)) return undefined;
  if (isCodeLike(text) && !/^\d+$/.test(text)) return undefined;
  return text;
}

function versionLabel(value: unknown): string | undefined {
  const readable = readableVersion(value);
  return readable ? `${messages.actions.version} ${readable}` : undefined;
}

function stripCitationMarkers(text: string): string {
  return text
    .replace(/\s*\[\d+\]/g, '')
    .replace(/\s+([.,;:!?])/g, '$1')
    .replace(/\s{2,}/g, ' ')
    .trim();
}

export function AskScreen({ user, permissions }: AskScreenProps) {
  const allowed = permissions.includes('read');
  const uploadAllowed = permissions.includes('upload');

  const [state, setState] = useState<'answer' | 'empty' | 'stream' | 'insufficient'>('empty');
  const [question, setQuestion] = useState('');
  const [sentences, setSentences] = useState<string[]>([]);
  const [tableBlocks, setTableBlocks] = useState<AnswerTableBlock[]>([]);
  const [chartBlocks, setChartBlocks] = useState<ChartPayload[]>([]);
  const [citations, setCitations] = useState<CitationChip[]>([]);
  const [related, setRelated] = useState<string[]>([]);
  const [workingStatus, setWorkingStatus] = useState<string>('');
  const [errorNotice, setErrorNotice] = useState<string | null>(null);
  const [streamAbort, setStreamAbort] = useState<AbortController | null>(null);
  const [stopped, setStopped] = useState(false);
  const [insufficientReason, setInsufficientReason] = useState<string>('');
  const [sourcePanel, setSourcePanel] = useState<{ open: boolean; src: number | null }>({
    open: false,
    src: null,
  });
  const [sourceLoading, setSourceLoading] = useState(false);
  const [sourceData, setSourceData] = useState<SourceViewerResponse | null>(null);
  const [sourceError, setSourceError] = useState(false);
  const [sourceRetry, setSourceRetry] = useState(0);
  const composerRef = useRef<HTMLTextAreaElement>(null);
  const sourceTriggerRef = useRef<HTMLButtonElement | null>(null);
  const panelRef = useRef<HTMLElement | null>(null);
  const sourceBodyRef = useRef<HTMLDivElement | null>(null);
  const timerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const settledRef = useRef(false);

  useEffect(() => {
    if (!sourcePanel.open || sourcePanel.src === null) return;
    const chip = citations.find((item) => item.n === sourcePanel.src);
    if (!chip) return;

    const controller = new AbortController();
    let cancelled = false;
    /* eslint-disable react-hooks/set-state-in-effect -- Reset the viewer when the selected citation changes. */
    setSourceLoading(true);
    setSourceError(false);
    setSourceData(null);
    /* eslint-enable react-hooks/set-state-in-effect */

    void fetchSourceViewer(citationForSource(chip), { signal: controller.signal })
      .then((response) => {
        if (cancelled) return;
        setSourceData(response);
      })
      .catch(() => {
        if (cancelled) return;
        setSourceError(true);
      })
      .finally(() => {
        if (!cancelled) setSourceLoading(false);
      });

    return () => {
      cancelled = true;
      controller.abort();
    };
  }, [sourcePanel.open, sourcePanel.src, citations, sourceRetry]);

  useEffect(() => {
    if (!sourcePanel.open || sourceLoading || !sourceData?.highlight) return;
    const mark = sourceBodyRef.current?.querySelector('mark');
    if (mark && typeof mark.scrollIntoView === 'function') {
      mark.scrollIntoView({ behavior: 'smooth', block: 'center' });
    }
  }, [sourcePanel.open, sourceLoading, sourceData]);

  const closeSourcePanel = useCallback(() => {
    setSourcePanel({ open: false, src: null });
    const t = sourceTriggerRef.current;
    if (t) {
      t.focus();
      sourceTriggerRef.current = null;
    }
  }, []);

  useEffect(() => {
    if (!sourcePanel.open) return;
    const panel = panelRef.current;
    const first = panel?.querySelector<HTMLElement>(
      'button:not([disabled]), [href], input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])',
    );
    first?.focus();
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        e.preventDefault();
        closeSourcePanel();
        return;
      }
      if (e.key !== 'Tab') return;
      const panel = panelRef.current;
      if (!panel) return;
      const focusable = panel.querySelectorAll<HTMLElement>(
        'button:not([disabled]), [href], input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])',
      );
      if (focusable.length === 0) {
        e.preventDefault();
        return;
      }
      const first = focusable[0]!;
      const last = focusable[focusable.length - 1]!;
      const active = document.activeElement as HTMLElement | null;
      if (e.shiftKey && (active === first || !panel.contains(active))) {
        e.preventDefault();
        last.focus();
      } else if (!e.shiftKey && (active === last || !panel.contains(active))) {
        e.preventDefault();
        first.focus();
      }
    };
    document.addEventListener('keydown', onKey);
    return () => document.removeEventListener('keydown', onKey);
  }, [sourcePanel.open, closeSourcePanel]);

  useEffect(() => {
    if (!sourcePanel.open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== 'j' && e.key !== 'k') return;
      const target = e.target as HTMLElement | null;
      if (target && (target.tagName === 'INPUT' || target.tagName === 'TEXTAREA')) return;
      e.preventDefault();
      setSourcePanel((prev) => {
        const current = citations.findIndex((item) => item.n === prev.src);
        const step = e.key === 'j' ? 1 : -1;
        const next = citations[Math.min(Math.max(current + step, 0), citations.length - 1)];
        return next ? { ...prev, src: next.n } : prev;
      });
    };
    document.addEventListener('keydown', onKey);
    return () => document.removeEventListener('keydown', onKey);
  }, [sourcePanel.open, citations]);

  const clearTimers = useCallback(() => {
    if (timerRef.current) {
      clearTimeout(timerRef.current);
      timerRef.current = null;
    }
  }, []);

  const scheduleNotices = useCallback(() => {
    clearTimers();
    timerRef.current = setTimeout(() => {
      setWorkingStatus(messages.results.wakingUp);
      timerRef.current = setTimeout(() => {
        setWorkingStatus((prev) =>
          prev !== messages.results.stillWorking ? messages.results.stillWorking : prev,
        );
      }, 6000);
    }, 2000);
  }, [clearTimers]);

  const handleSend = useCallback(
    (textOverride?: string) => {
      if (streamAbort) return;
      const v = (textOverride ?? question).trim();
      if (!v) return;
      settledRef.current = false;
      setQuestion(v);
      setSentences([]);
      setCitations([]);
      setSourcePanel({ open: false, src: null });
      setSourceData(null);
      setRelated([]);
      setTableBlocks([]);
      setChartBlocks([]);
      setErrorNotice(null);
      setWorkingStatus(messages.working.search);
      setStopped(false);
      setState('stream');
      clearTimers();
      scheduleNotices();

      const controller = new AbortController();
      setStreamAbort(controller);
      void streamAskQuestion(
        {
          question: v,
          companyId: user.company_id,
          role: user.role,
          accessScope: Object.keys(user.category_permissions ?? {}),
        },
        {
          signal: controller.signal,
          onEvent: (event: AskEvent) => {
            if (event.type === 'status') {
              setWorkingStatus(statusMessage(event.status));
              return;
            }
            if (event.type === 'delta') {
              const text = stripCitationMarkers(event.text);
              if (text) {
                setSentences((prev) => [...prev, text]);
              }
              setWorkingStatus('');
              clearTimers();
              return;
            }
            if (event.type === 'block:table') {
              setTableBlocks((prev) => [...prev, event.block]);
              return;
            }
            if (event.type === 'block:chart') {
              setChartBlocks((prev) => [...prev, event.block]);
              return;
            }
            if (event.type === 'block:text') {
              // The same text is streamed as a legacy `delta`; ignore here to
              // avoid rendering it twice.
              return;
            }
            if (event.type === 'citation') {
              setCitations((prev) => {
                const chip = toCitationChip(prev.length + 1, event.citation);
                return chip ? [...prev, chip] : prev;
              });
              return;
            }
            if (event.type === 'insufficient_data') {
              clearTimers();
              setWorkingStatus('');
              const raw = String(event.reason ?? '');
              setInsufficientReason(isCodeLike(raw) ? '' : raw);
              settledRef.current = true;
              setState('insufficient');
              setStreamAbort(null);
              return;
            }
            if (event.type === 'complete') {
              clearTimers();
              setWorkingStatus('');
              if (settledRef.current) return;
              if (event.insufficientData) {
                setInsufficientReason('');
                setState('insufficient');
                setStreamAbort(null);
                return;
              }
              setRelated(event.relatedQuestions ?? event.related ?? []);
              setState('answer');
              setStreamAbort(null);
              return;
            }
            if (event.type === 'error') {
              clearTimers();
              setWorkingStatus('');
              settledRef.current = true;
              setErrorNotice(errorNoticeFor(event.code));
              setState('answer');
              setStreamAbort(null);
            }
          },
        },
      ).catch(() => {
        clearTimers();
        setWorkingStatus('');
        setErrorNotice(messages.results.temporarilyUnavailable);
        setState('answer');
        setStreamAbort(null);
      });
    },
    [question, user, streamAbort, clearTimers, scheduleNotices],
  );

  const handleStop = useCallback(() => {
    if (streamAbort) {
      streamAbort.abort();
      setStreamAbort(null);
    }
    settledRef.current = true;
    clearTimers();
    setWorkingStatus('');
    setStopped(true);
    setState('answer');
  }, [streamAbort, clearTimers]);

  useEffect(() => {
    return () => {
      if (timerRef.current) clearTimeout(timerRef.current);
    };
  }, []);

  const handleKeyDown = useCallback(
    (event: React.KeyboardEvent<HTMLTextAreaElement>) => {
      if (event.key === 'Enter' && !event.shiftKey) {
        event.preventDefault();
        handleSend();
      }
    },
    [handleSend],
  );

  const isStreaming = state === 'stream';
  const selectedCitation = citations.find((item) => item.n === sourcePanel.src) ?? null;
  const sourceTitle =
    str(sourceData?.document_title) ??
    str(sourceData?.title) ??
    selectedCitation?.title ??
    messages.ask.source;
  const sourceVersion =
    readableVersion(sourceData?.version_number) ??
    readableVersion(sourceData?.version) ??
    readableVersion(selectedCitation?.version);
  const sourcePage =
    num(sourceData?.page_number) ??
    num(sourceData?.page) ??
    selectedCitation?.page;
  const sourceCategory = str(sourceData?.category);
  const sourcePeriod = str(sourceData?.period);
  const sourceStatus = str(sourceData?.document_status) ?? str(sourceData?.status);
  const statusLabel =
    sourceStatus === 'committed'
      ? messages.documents.final
      : sourceStatus === 'draft'
        ? messages.documents.draft
        : sourceStatus;

  if (!allowed) {
    return (
      <div className="space-y-6">
        <h1 className="text-[18px] leading-[26px] font-semibold text-primary">
          {messages.navigation.ask}
        </h1>
        <div className="notice flex items-start gap-2">
          <svg className="size-4 shrink-0" viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="9" fill="none" stroke="currentColor" strokeWidth="1.75"/><path d="M12 11v5M12 8h.01" fill="none" stroke="currentColor" strokeWidth="1.75"/></svg>
          {messages.permission.denied}
        </div>
      </div>
    );
  }

  return (
    <div className="flex h-full min-w-0 flex-row">
      <section className="flex min-h-0 min-w-0 flex-1 flex-col">
        <header className="bar flex flex-wrap items-center justify-between gap-2 border-b border-line bg-surface px-4 py-4">
          <h1 className="text-[18px] leading-[26px] font-semibold text-primary">
            {messages.navigation.ask}
          </h1>
          <span className="scope text-xs leading-4 text-muted">
            {messages.ask.scopePeriod} · {messages.ask.scopeAllCategories}
          </span>
        </header>
        <div className="scroll flex-1 overflow-y-auto p-6 relative">
          <div className="col flex flex-col gap-5 max-w-[720px] mx-auto">
            {question ? (
              <div className="q" aria-live="polite">
                {question}
              </div>
            ) : null}
            {state === 'empty' && (
              <div className="empty flex flex-col items-center gap-4 text-center p-7">
                <h2 className="text-xl font-semibold text-primary tracking-tight">
                  {messages.ask.empty}
                </h2>
                <div className="ex flex flex-col w-full max-w-[480px] gap-2">
                  {messages.ask.exampleQuestions.map((example) => (
                    <button
                      key={example}
                      data-ex={example}
                      type="button"
                      className="ex-button text-left px-4 py-3 rounded-md border border-line bg-surface text-primary"
                      onClick={() => handleSend(example)}
                    >
                      {example}
                    </button>
                  ))}
                </div>
                <p className="meta text-xs text-muted">
                  {messages.ask.searching}
                </p>
              </div>
            )}
            {state === 'stream' && (
              <>
                {isNotice(workingStatus) ? null : (
                  <div className="status flex items-center gap-2 text-xs text-muted" role="status" aria-live="polite">
                    <span className="spin inline-block size-3.5 border-2 border-line border-t-accent rounded-full animate-spin" aria-hidden="true" />
                    <span id="stx">{workingStatus}</span>
                  </div>
                )}
                {sentences.length === 0 && (
                  <>
                    <div className="sk h-[14px] rounded-sm bg-subtle" data-testid="skeleton" />
                    <div className="sk h-[14px] rounded-sm bg-subtle w-[70%]" data-testid="skeleton" />
                  </>
                )}
                {isNotice(workingStatus) && (
                  <div className="notice info">
                    <svg className="size-4 shrink-0" viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="9" fill="none" stroke="currentColor" strokeWidth="1.75"/><path d="M12 11v5M12 8h.01" fill="none" stroke="currentColor" strokeWidth="1.75"/></svg>
                    <div className="min-w-0">
                      <b className="block">{workingStatus}</b>
                      {workingStatus === messages.results.wakingUp && (
                        <div className="pbi"><i /></div>
                      )}
                    </div>
                  </div>
                )}
              </>
            )}
            {(state === 'answer' || state === 'insufficient' || state === 'stream') && (
              <>
                {state !== 'stream' && (
                <div className="status flex items-center gap-2 text-xs text-secondary" role="status" aria-live="polite">
                  {stopped ? (
                    <>
                      <svg className="size-4" viewBox="0 0 24 24" aria-hidden="true"><path d="M12 9v4M12 17h.01M10.3 3.9 1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z" fill="none" stroke="currentColor" strokeWidth="1.75"/></svg>
                      {messages.results.stopped}
                    </>
                  ) : sentences.length > 0 && !errorNotice ? (
                    <>
                      <svg className="size-4" viewBox="0 0 24 24" aria-hidden="true"><path d="m5 12 5 5 9-10" fill="none" stroke="currentColor" strokeWidth="1.75"/></svg>
                      {messages.ask.statusDone}
                    </>
                  ) : null}
                </div>
                )}
                {errorNotice && (
                  <div className="notice warn" role="alert">
                    <svg className="size-4 shrink-0" viewBox="0 0 24 24" aria-hidden="true"><path d="M12 9v4M12 17h.01M10.3 3.9 1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z" fill="none" stroke="currentColor" strokeWidth="1.75"/></svg>
                    <div className="min-w-0">
                      <b className="block">{errorNotice}</b>
                    </div>
                    <button
                      type="button"
                      className="btn inline-flex min-h-9 items-center justify-center rounded-md border border-line-strong bg-surface px-4 text-sm font-medium text-primary hover:bg-subtle"
                      onClick={() => handleSend()}
                    >
                      {messages.actions.tryAgain}
                    </button>
                  </div>
                )}
                {state === 'insufficient' && (
                  <div className="card rounded-lg border border-line bg-surface p-4 flex flex-col gap-3">
                    <div className="t flex items-start gap-3">
                      <span aria-hidden="true" className="text-info">i</span>
                      <div className="flex-1">
                        <h2 className="text-[16px] leading-[24px] font-semibold text-primary">
                          {messages.results.insufficientData}
                        </h2>
                        {insufficientReason ? (
                          <p className="text-xs text-secondary">{insufficientReason}</p>
                        ) : null}
                      </div>
                    </div>
                    <div className="row flex gap-2 flex-wrap">
                      {uploadAllowed ? (
                        <button
                          type="button"
                          className="inline-flex min-h-9 items-center justify-center gap-2 rounded-md border border-line-strong bg-surface px-4 text-sm font-medium text-primary hover:bg-subtle"
                          onClick={() => {}}
                        >
                          {messages.ask.upload ?? 'Upload a document'}
                        </button>
                      ) : null}
                      <button
                        type="button"
                        className="inline-flex min-h-9 items-center justify-center gap-2 rounded-md border border-line-strong bg-surface px-4 text-sm font-medium text-primary hover:bg-subtle"
                        onClick={() => {
                          setQuestion('');
                          composerRef.current?.focus();
                        }}
                      >
                        {messages.ask.rephrase ?? 'Rephrase'}
                      </button>
                    </div>
                  </div>
                )}
                {(tableBlocks.length > 0 || chartBlocks.length > 0) && (
                  <AnswerBlockRenderer tableBlocks={tableBlocks} chartBlocks={chartBlocks} />
                )}
                {sentences.length > 0 && (
                  <div className="ans flex flex-col gap-3 text-base leading-6">
                    {sentences.map((s, i) => (
                      <p key={i} className="fade">
                        {s}
                      </p>
                    ))}
                    {citations.length > 0 && (
                      <div className="srcrow flex flex-wrap items-center gap-3" role="list" aria-label={messages.ask.sources(citations.length)}>
                        {citations.map((c) => (
                          <span className="chip" key={c.citationId} role="listitem">
                            <button
                              data-src={String(c.n)}
                              aria-label={
                                c.page !== undefined
                                  ? messages.ask.citationChip(c.n, c.title, c.page)
                                  : `${messages.ask.source} ${c.n}: ${c.title}`
                              }
                              ref={sourceTriggerRef}
                              aria-pressed={sourcePanel.open && sourcePanel.src === c.n}
                              onClick={(e) => {
                                sourceTriggerRef.current = e.currentTarget;
                                setSourcePanel({ open: true, src: c.n });
                              }}
                            >
                              [{c.n}]
                            </button>
                            <span className="pop" role="tooltip">
                              <b>{c.title}</b>
                              <small>
                                {[
                                  versionLabel(c.version),
                                  c.page !== undefined ? `page ${c.page}` : null,
                                  c.tableId ? `table ${c.tableId}` : null,
                                ]
                                  .filter(Boolean)
                                  .join(', ')}
                              </small>
                            </span>
                          </span>
                        ))}
                        <div className="acts flex gap-0 ml-auto relative">
                          <button className="ib size-9 rounded-md text-secondary hover:bg-subtle hover:text-primary" aria-label={messages.ask.copyAnswer}>
                            <svg className="size-4" viewBox="0 0 24 24" aria-hidden="true"><rect x="9" y="9" width="11" height="11" rx="2" fill="none" stroke="currentColor" strokeWidth="1.75" /><path d="M5 15V6a2 2 0 0 1 2-2h9" fill="none" stroke="currentColor" strokeWidth="1.75" /></svg>
                          </button>
                          <button className="ib size-9 rounded-md text-secondary hover:bg-subtle hover:text-primary" aria-label={messages.ask.goodAnswer}>
                            <svg className="size-4" viewBox="0 0 24 24" aria-hidden="true"><path d="M7 11v9H4v-9zM7 11l4-8a2 2 0 0 1 2 2v4h6a2 2 0 0 1 2 2l-1.500 7a2 2 0 0 1-2 1.600H7" fill="none" stroke="currentColor" strokeWidth="1.75" /></svg>
                          </button>
                          <button
                            className="ib size-9 rounded-md text-secondary hover:bg-subtle hover:text-primary"
                            aria-label={messages.ask.badAnswer}
                            aria-expanded="false"
                          >
                            <svg className="size-4" viewBox="0 0 24 24" aria-hidden="true"><path d="M7 13V4H4v9zM7 13l4 8a2 2 0 0 0 2-2v-4h6a2 2 0 0 0 2-2l-1.500-7A2 2 0 0 0 17.500 4H7" fill="none" stroke="currentColor" strokeWidth="1.75" /></svg>
                          </button>
                          <div className="rs hidden absolute right-0 top-9 z-10 w-[200px] border border-line rounded-lg bg-surface p-1">
                            <button className="w-full text-left px-3 py-2 rounded-sm text-sm hover:bg-subtle">{messages.ask.feedbackWrongNumbers}</button>
                            <button className="w-full text-left px-3 py-2 rounded-sm text-sm hover:bg-subtle">{messages.ask.feedbackWrongSources}</button>
                            <button className="w-full text-left px-3 py-2 rounded-sm text-sm hover:bg-subtle">{messages.ask.feedbackOutOfDate}</button>
                            <button className="w-full text-left px-3 py-2 rounded-sm text-sm hover:bg-subtle">{messages.ask.feedbackIncomplete}</button>
                          </div>
                        </div>
                      </div>
                    )}
                    <p className="meta text-xs text-muted">{messages.ask.basedOn}</p>
                  </div>
                )}
                {related.length > 0 && (
                  <div className="rel flex flex-col gap-0">
                    {related.map((q) => (
                      <button
                        key={q}
                        type="button"
                        className="rel-button flex items-center justify-between text-left px-3 py-3 border-t border-line hover:text-accent"
                        onClick={() => handleSend(q)}
                      >
                        {q}
                        <svg className="size-4" viewBox="0 0 24 24" aria-hidden="true"><path d="M9 6l6 6-6 6" fill="none" stroke="currentColor" strokeWidth="1.75" /></svg>
                      </button>
                    ))}
                  </div>
                )}
              </>
            )}
          </div>
        </div>
        <div className="composer flex-none px-6 pb-5 pt-4">
          <div className="box max-w-[720px] mx-auto rounded-lg border border-line-strong bg-surface p-3 focus-within:border-accent">
            <label className="sr-only" htmlFor="ta">
              Ask a question
            </label>
            <textarea
              id="ta"
              ref={composerRef}
              rows={2}
              placeholder={messages.ask.placeholder}
              value={question}
              onChange={(e) => setQuestion(e.target.value)}
              disabled={isStreaming}
              className="w-full border-0 resize-none font-normal text-base leading-6 outline-none bg-transparent disabled:cursor-not-allowed"
              onKeyDown={handleKeyDown}
            />
            <div className="boxbar flex flex-wrap items-center gap-2 mt-2">
              <span className="fchip inline-flex items-center gap-1.5 h-7 px-2.5 min-w-0 rounded-full border border-line bg-surface text-xs text-secondary overflow-hidden">
                <span className="block w-full min-w-0 overflow-hidden whitespace-nowrap text-overflow-ellipsis">
                  {messages.ask.scopePeriod}
                </span>
                <svg className="size-3 shrink-0" viewBox="0 0 24 24" aria-hidden="true"><path d="M6 6l12 12M18 6 6 18" fill="none" stroke="currentColor" strokeWidth="1.75" /></svg>
              </span>
              <span className="fchip inline-flex items-center gap-1.5 h-7 px-2.5 min-w-0 rounded-full border border-line bg-surface text-xs text-secondary overflow-hidden">
                <span className="block w-full min-w-0 overflow-hidden whitespace-nowrap text-overflow-ellipsis">
                  {messages.ask.scopeAllCategories}
                </span>
              </span>
              <button
                className="send inline-flex min-h-9 min-w-9 shrink-0 items-center justify-center rounded-md bg-inverse text-white"
                onClick={isStreaming ? handleStop : () => handleSend()}
                aria-label={isStreaming ? 'Stop' : 'Send question'}
              >
                <svg className="size-4" viewBox="0 0 24 24" aria-hidden="true">
                  {isStreaming ? (
                    <rect x="7" y="7" width="10" height="10" rx="1.5" fill="none" stroke="currentColor" strokeWidth="1.75" />
                  ) : (
                    <path d="M12 19V5M5 12l7-7 7 7" fill="none" stroke="currentColor" strokeWidth="1.75" />
                  )}
                </svg>
              </button>
            </div>
          </div>
        </div>
      </section>
      <div className={`pscrim ${sourcePanel.open ? 'on' : ''}`} onClick={closeSourcePanel} />
      <aside
        className={`panel ${sourcePanel.open ? 'open' : ''}`}
        aria-label="Source viewer"
        data-open={sourcePanel.open ? 'true' : 'false'}
        ref={panelRef}
      >
        <div className="ph">
          <div className="min-w-0 flex-1">
            <h2 className="truncate text-base font-semibold text-primary">{sourceTitle}</h2>
            <div className="m mt-1 flex min-w-0 flex-wrap gap-x-2 gap-y-1 text-xs leading-4 text-muted">
              {sourceCategory ? <span className="min-w-0 truncate">{sourceCategory}</span> : null}
              {sourcePeriod ? <span className="min-w-0 truncate">{sourcePeriod}</span> : null}
              {sourceVersion ? (
                <span className="whitespace-nowrap">{messages.actions.version} {String(sourceVersion)}</span>
              ) : null}
              {statusLabel ? (
                <span className="badge inline-flex h-5.5 items-center gap-1 whitespace-nowrap rounded-sm bg-subtle px-2 text-xs font-medium text-secondary">{statusLabel}</span>
              ) : null}
            </div>
          </div>
          <button className="ib size-8 shrink-0 rounded-md text-secondary hover:bg-subtle hover:text-primary" onClick={closeSourcePanel} aria-label={messages.actions.close}>
            <svg className="size-4" viewBox="0 0 24 24" aria-hidden="true"><path d="M6 6l12 12M18 6 6 18" fill="none" stroke="currentColor" strokeWidth="1.75" /></svg>
          </button>
        </div>
        <div className="tabs flex min-w-0 items-center gap-2 overflow-x-auto" role="tablist" aria-label={messages.sourceViewer.citation}>
          {citations.map((c) => (
            <button
              key={c.citationId}
              role="tab"
              data-tab={String(c.n)}
              aria-selected={sourcePanel.src === c.n}
              aria-label={`${messages.sourceViewer.citation} ${c.n}: ${c.title}`}
              onClick={() => setSourcePanel((prev) => ({ ...prev, src: c.n }))}
              className={`size-8 shrink-0 rounded-md border font-medium ${
                sourcePanel.src === c.n
                  ? 'border-inverse bg-inverse text-white'
                  : 'border-line text-secondary hover:bg-subtle'
              }`}
            >
              {c.n}
            </button>
          ))}
          {sourcePage !== undefined ? (
            <span className="sp ml-auto shrink-0 whitespace-nowrap text-xs text-muted">
              {messages.actions.page} {sourcePage}
            </span>
          ) : null}
        </div>
        <div className="pb min-w-0 flex-1 overflow-y-auto" ref={sourceBodyRef}>
          {sourceLoading ? (
            <div className="space-y-4" aria-busy="true" aria-live="polite">
              <p className="text-sm text-secondary">{messages.sourceViewer.loading}</p>
              <div className="h-20 animate-pulse rounded-md bg-subtle" />
              <div className="h-20 animate-pulse rounded-md bg-subtle" />
            </div>
          ) : sourceError ? (
            <div className="py-8 text-center">
              <p className="text-sm text-secondary">{messages.sourceViewer.error}</p>
              <button
                type="button"
                className="btn mt-3 inline-flex min-h-9 items-center justify-center rounded-md border border-line-strong bg-surface px-4 text-sm font-medium text-primary hover:bg-subtle"
                onClick={() => setSourceRetry((n) => n + 1)}
              >
                {messages.actions.tryAgain}
              </button>
            </div>
          ) : sourceData?.status === 'not_available' ? (
            <div className="py-8 text-center text-sm text-secondary">
              {messages.sourceViewer.notAvailable}
            </div>
          ) : sourceData ? (
            <SourceViewerContent data={sourceData} />
          ) : (
            <div className="py-8 text-center text-sm text-secondary">
              {messages.sourceViewer.noContent}
            </div>
          )}
        </div>
        <div className="pf flex flex-wrap gap-2 border-t">
          <button className="btn inline-flex min-h-9 items-center justify-center gap-2 rounded-md border border-line-strong bg-surface px-4 text-sm font-medium text-primary hover:bg-subtle">{messages.actions.copyCitation}</button>
          <button className="btn inline-flex min-h-9 items-center justify-center gap-2 rounded-md border border-line-strong bg-surface px-4 text-sm font-medium text-primary hover:bg-subtle">{messages.actions.reportWrongSource}</button>
        </div>
      </aside>
    </div>
  );
}

export default AskScreen;
