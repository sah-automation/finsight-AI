'use client';

import { useCallback, useEffect, useRef, useState } from 'react';

import type { CurrentUser } from '@/lib/auth/current-user';
import { messages } from '@/lib/messages';

import { streamAskQuestion, type AskEvent } from '@/lib/api/events';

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

function errorNoticeFor(code: string): string {
  if (code === 'busy') return messages.results.busy;
  if (code === 'permission_denied') return messages.permission.denied;
  return messages.results.temporarilyUnavailable;
}

/** Backend reasons like `no_evidence` are internal codes — never render them. */
function isCodeLike(value: string): boolean {
  return /^[a-z0-9_ ]+$/.test(value);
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
  const composerRef = useRef<HTMLTextAreaElement>(null);
  const sourceTriggerRef = useRef<HTMLButtonElement | null>(null);
  const panelRef = useRef<HTMLElement | null>(null);
  const timerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const settledRef = useRef(false);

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
      setRelated([]);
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
                                  c.version ? `Version ${c.version}` : null,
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
        <div className="ph flex items-start gap-3 border-b border-line p-4">
          <div className="flex-1">
            <h2 className="text-lg font-semibold text-primary">Q3 Management Report</h2>
            <div className="m flex flex-wrap gap-2 mt-1 text-xs text-muted leading-4">
              <span>Page 12 of 48</span>
              <span className="badge inline-flex items-center gap-1 h-5.5 rounded-sm bg-subtle px-2 text-xs font-medium text-secondary whitespace-nowrap">Final</span>
            </div>
          </div>
          <button className="ib size-8 rounded-md text-secondary hover:bg-subtle hover:text-primary" onClick={closeSourcePanel} aria-label={messages.actions.close}>
            <svg className="size-4" viewBox="0 0 24 24" aria-hidden="true"><path d="M6 6l12 12M18 6 6 18" fill="none" stroke="currentColor" strokeWidth="1.75" /></svg>
          </button>
        </div>
        <div className="tabs flex items-center gap-2 p-3 border-b border-line" role="tablist">
          <button role="tab" aria-selected="true" className="h-8 w-8 rounded-md border border-line font-medium bg-inverse text-white border-inverse">1</button>
          <button role="tab" aria-selected="false" className="h-8 w-8 rounded-md border border-line font-medium text-secondary hover:bg-subtle">2</button>
          <span className="sp ml-auto text-xs text-muted">Page 12 of 48</span>
        </div>
        <div className="pb flex-1 overflow-y-auto p-5">
          <div className="src">
            <p className="ctx text-sm leading-5 text-secondary mb-3">Gross profit improved in absolute terms, but margin pressure continued through the quarter.</p>
            <h3 className="text-sm font-semibold text-primary">Table 4: Gross margin by quarter</h3>
            <p className="u text-xs text-muted mb-3">Percent of revenue, USD thousands for revenue</p>
            <div className="fig overflow-x-auto border border-line rounded-md bg-surface">
              <table className="border-collapse w-full text-sm">
                <thead>
                  <tr>
                    <th className="r px-3 py-2 text-left border-b border-line bg-subtle font-medium text-secondary text-xs">Quarter</th>
                    <th className="r px-3 py-2 text-right border-b border-line bg-subtle font-medium text-secondary text-xs">Revenue</th>
                    <th className="r px-3 py-2 text-right border-b border-line bg-subtle font-medium text-secondary text-xs">Margin %</th>
                  </tr>
                </thead>
                <tbody>
                  <tr>
                    <td className="r px-3 py-2 border-b border-line">Q4 2025</td>
                    <td className="r px-3 py-2 border-b border-line tabular-nums">4,310.7</td>
                    <td className="r px-3 py-2 border-b border-line tabular-nums">39.8</td>
                  </tr>
                  <tr>
                    <td className="r px-3 py-2 border-b border-line">Q1 2026</td>
                    <td className="r px-3 py-2 border-b border-line tabular-nums">4,402.3</td>
                    <td className="r px-3 py-2 border-b border-line tabular-nums">40.6</td>
                  </tr>
                  <tr>
                    <td className="r px-3 py-2 border-b border-line">Q2 2026</td>
                    <td className="r px-3 py-2 border-b border-line tabular-nums">4,608.0</td>
                    <td className="r px-3 py-2 border-b border-line tabular-nums">41.2</td>
                  </tr>
                  <tr className="hl">
                    <td className="r px-3 py-2 border-b border-line font-medium">Q3 2026</td>
                    <td className="r px-3 py-2 border-b border-line tabular-nums font-medium">4,820.5</td>
                    <td className="r px-3 py-2 border-b border-line tabular-nums font-medium bg-highlight">37.8</td>
                  </tr>
                </tbody>
              </table>
            </div>
          </div>
        </div>
        <div className="pf flex gap-2 p-3 border-t border-line">
          <button className="btn inline-flex min-h-9 items-center justify-center gap-2 rounded-md border border-line-strong bg-surface px-4 text-sm font-medium text-primary hover:bg-subtle">{messages.actions.copyCitation}</button>
          <button className="btn inline-flex min-h-9 items-center justify-center gap-2 rounded-md border border-line-strong bg-surface px-4 text-sm font-medium text-primary hover:bg-subtle">{messages.actions.reportWrongSource}</button>
        </div>
      </aside>
    </div>
  );
}

export default AskScreen;
