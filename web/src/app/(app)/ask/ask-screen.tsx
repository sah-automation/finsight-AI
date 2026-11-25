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

export function AskScreen({ user, permissions }: AskScreenProps) {
  const allowed = permissions.includes('read');
  const uploadAllowed = permissions.includes('upload');

  const [state, setState] = useState<'answer' | 'empty' | 'stream' | 'insufficient'>('empty');
  const [question, setQuestion] = useState('');
  const [sentences, setSentences] = useState<string[]>([]);
  const [workingStatus, setWorkingStatus] = useState<string>('');
  const [streamAbort, setStreamAbort] = useState<AbortController | null>(null);
  const [stopped, setStopped] = useState(false);
  const [insufficientReason, setInsufficientReason] = useState<string>('');
  const [sourcePanel, setSourcePanel] = useState<{ open: boolean; src: number | null }>({
    open: false,
    src: null,
  });
  const composerRef = useRef<HTMLTextAreaElement>(null);
  const sourceTriggerRef = useRef<HTMLButtonElement | null>(null);
  const timerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const clearTimersRef = useRef<(() => void) | null>(null);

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
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        e.preventDefault();
        closeSourcePanel();
      }
    };
    document.addEventListener('keydown', onKey);
    return () => document.removeEventListener('keydown', onKey);
  }, [sourcePanel.open, closeSourcePanel]);

  const SRC: Record<number, { t: string; p: number; tb: number; m: string; x: string }> = {
    1: {
      t: 'Q3 Management Report',
      p: 12,
      tb: 4,
      m: 'Version 2, Final, page 12, table 4',
      x: 'Gross margin, % of revenue: Q2 41.2, Q3 37.8.',
    },
    2: {
      t: 'Q3 Cost Breakdown',
      p: 3,
      tb: 1,
      m: 'Version 1, Final, page 3, table 1',
      x: 'Freight and logistics: Q2 612, Q3 806.',
    },
  };

  const META: Record<number, string[]> = {
    1: ['Q3 Management Report', 'Page 12 of 48'],
    2: ['Q3 Cost Breakdown', 'Page 3 of 21'],
  };

  const chip = (n: number) => {
    const s = SRC[n];
    if (!s) return null;
    return (
      <span className="chip" key={n}>
        <button
          data-src={String(n)}
          aria-label={`Source ${n}: ${s.t}, page ${s.p}, table ${s.tb}`}
          ref={sourceTriggerRef}
          onClick={(e) => {
            sourceTriggerRef.current = e.currentTarget;
            setSourcePanel({ open: true, src: n });
          }}
        >
          [{n}]
        </button>
        <span className="pop" role="tooltip">
          <b>{s.t}</b>
          <small>{s.m}</small>
          <span className="px">{s.x}</span>
        </span>
      </span>
    );
  };

  const qh = () => (
    <div className="q" aria-live="polite">
      {question}
    </div>
  );

  const clearTimers = useCallback(() => {
    if (clearTimersRef.current) clearTimersRef.current();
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

  const handleSend = useCallback(() => {
    if (streamAbort) return;
    const v = question.trim();
    if (!v) return;
    setSentences([]);
    setWorkingStatus('Searching documents');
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
            setSentences((prev) => [...prev, event.text]);
            setWorkingStatus('');
            clearTimers();
            return;
          }
          if (event.type === 'citation') {
            return;
          }
          if (event.type === 'insufficient_data') {
            clearTimers();
            setWorkingStatus('');
            setInsufficientReason(event.reason ?? messages.results.insufficientData);
            setState('insufficient');
            setStreamAbort(null);
            return;
          }
          if (event.type === 'complete') {
            clearTimers();
            setWorkingStatus('');
            setState('answer');
            setStreamAbort(null);
            return;
          }
          if (event.type === 'error') {
            clearTimers();
            setWorkingStatus('');
            setSentences([]);
            setState('answer');
            setStreamAbort(null);
            if (event.code === 'busy') {
              setStopped(true);
            }
          }
        },
      },
    ).catch(() => {
      clearTimers();
      setWorkingStatus('');
      setState('answer');
      setStreamAbort(null);
    });
  }, [question, user, streamAbort, clearTimers, scheduleNotices]);

  const handleStop = useCallback(() => {
    if (streamAbort) {
      streamAbort.abort();
      setStreamAbort(null);
    }
    clearTimers();
    setWorkingStatus('');
    setStopped(true);
    setState('answer');
  }, [streamAbort, clearTimers]);

  useEffect(() => {
    return () => {
      if (timerRef.current) clearTimeout(timerRef.current);
      if (clearTimersRef.current) clearTimersRef.current();
    };
  }, []);

  const handleKeyDown = useCallback(
    (event: React.KeyboardEvent<HTMLTextAreaElement>) => {
      if (event.key === 'Enter' && !event.shiftKey) {
        event.preventDefault();
        void handleSend();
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
        <div className="notice flex items-start gap-2 rounded-md border border-line bg-surface p-3 text-[12px] text-secondary">
          <svg className="size-4 text-info shrink-0" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="M12 11v5M12 8h.01"/></svg>
          {messages.permission.denied}
        </div>
      </div>
    );
  }

  return (
    <div className="app flex min-h-screen flex-col h-full">
      <main className="main flex-1 flex flex-col min-w-0 min-h-0 relative">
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
            {qh()}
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
                      className="ex-button text-left px-4 py-3 rounded-md border border-line bg-surface text-primary whitespace-nowrap overflow-hidden text-overflow-ellipsis"
                      onClick={() => {
                        setQuestion(example);
                        void handleSend();
                      }}
                    >
                      {example}
                    </button>
                  ))}
                </div>
                <p className="meta text-xs text-muted">
                  Searching 124 documents, latest versions only.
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
                <div className="sk h-[14px] rounded-sm bg-subtle" data-testid="skeleton" />
                <div className="sk h-[14px] rounded-sm bg-subtle w-[70%]" data-testid="skeleton" />
                {isNotice(workingStatus) && (
                  <div className="notice flex items-start gap-2 text-xs text-secondary rounded-md border border-line bg-surface p-3 mt-3">
                    <svg className="size-4 text-info shrink-0 mt-0.5" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="M12 11v5M12 8h.01"/></svg>
                    <div className="min-w-0">
                      <b className="block text-[13px] leading-[20px] text-secondary">{workingStatus}</b>
                      {workingStatus === messages.results.wakingUp && (
                        <div className="pbi"><i /></div>
                      )}
                    </div>
                  </div>
                )}
              </>
            )}
            {state === 'answer' && (
              <>
                <div className="status flex items-center gap-2 text-xs text-secondary" role="status" aria-live="polite">
                  {stopped ? (
                    <>
                      <svg className="i size-4 text-warning" aria-hidden="true"><path d="M12 9v4M12 17h.01M10.3 3.9 1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z" /></svg>
                      {messages.results.stopped}
                    </>
                  ) : sentences.length > 0 ? (
                    <>
                      <svg className="i size-4 text-positive" aria-hidden="true"><path d="m5 12 5 5 9-10" /></svg>
                      {messages.ask.statusDone}
                    </>
                  ) : null}
                </div>
                <div className="ans flex flex-col gap-3 text-base leading-6">
                  {sentences.map((s, i) => (
                    <p key={i} className="fade">
                      {s}{' '}
                      {i === 0 && chip(1)}
                      {i === 1 && chip(2)}
                    </p>
                  ))}
                  <div className="fig fade mt-3 overflow-x-auto border border-line rounded-md bg-surface">
                    <table className="border-collapse w-full text-sm">
                      <caption className="text-left px-3 py-2 text-xs text-muted border-b border-line">
                        USD thousands, Q2 2026 vs Q3 2026
                      </caption>
                      <thead>
                        <tr>
                          <th className="r px-3 py-2 text-left border-b border-line bg-subtle font-medium text-secondary text-xs">Item</th>
                          <th className="r px-3 py-2 text-right border-b border-line bg-subtle font-medium text-secondary text-xs">Q2 2026</th>
                          <th className="r px-3 py-2 text-right border-b border-line bg-subtle font-medium text-secondary text-xs">Q3 2026</th>
                          <th className="r px-3 py-2 text-right border-b border-line bg-subtle font-medium text-secondary text-xs">Change</th>
                        </tr>
                      </thead>
                      <tbody>
                        <tr>
                          <td className="r px-3 py-2 border-b border-line">Revenue{chip(1)}</td>
                          <td className="r px-3 py-2 border-b border-line tabular-nums">4,608.0</td>
                          <td className="r px-3 py-2 border-b border-line tabular-nums">4,820.5</td>
                          <td className="r px-3 py-2 border-b border-line tabular-nums">+4.6%</td>
                        </tr>
                        <tr>
                          <td className="r px-3 py-2 border-b border-line">Cost of goods sold{chip(2)}</td>
                          <td className="r px-3 py-2 border-b border-line tabular-nums">2,710.1</td>
                          <td className="r px-3 py-2 border-b border-line tabular-nums">2,998.2</td>
                          <td className="r px-3 py-2 border-b border-line tabular-nums">+10.1%<span className="tag inline-block ml-1 text-[11px] leading-4 text-muted border border-line rounded-sm px-1.5">calculated</span></td>
                        </tr>
                        <tr>
                          <td className="r px-3 py-2 border-b border-line">Gross margin</td>
                          <td className="r px-3 py-2 border-b border-line tabular-nums">41.2%</td>
                          <td className="r px-3 py-2 border-b border-line tabular-nums">37.8%</td>
                          <td className="r px-3 py-2 border-b border-line tabular-nums text-negative">−3.4 pts<span className="tag inline-block ml-1 text-[11px] leading-4 text-muted border border-line rounded-sm px-1.5">calculated</span></td>
                        </tr>
                      </tbody>
                    </table>
                  </div>
                  <div className="srcrow flex items-center gap-3 mt-3">
                    <button className="srcbtn inline-flex items-center gap-2 h-8 px-3 rounded-md border border-line bg-surface font-medium" data-src="1">
                      <svg className="i size-4" aria-hidden="true"><path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8zM14 3v5h5M9 13h6M9 17h6" /></svg>
                      {messages.ask.sources(2)}
                    </button>
                    <div className="acts flex gap-0 ml-auto relative">
                      <button className="ib size-9 rounded-md text-secondary hover:bg-subtle hover:text-primary" aria-label="Copy answer">
                        <svg className="i size-4" aria-hidden="true"><rect x="9" y="9" width="11" height="11" rx="2" /><path d="M5 15V6a2 2 0 0 1 2-2h9" /></svg>
                      </button>
                      <button className="ib size-9 rounded-md text-secondary hover:bg-subtle hover:text-primary" aria-label="Good answer">
                        <svg className="i size-4" aria-hidden="true"><path d="M7 11v9H4v-9zM7 11l4-8a2 2 0 0 1 2 2v4h6a2 2 0 0 1 2 2l-1.5 7a2 2 0 0 1-2 1.6H7" /></svg>
                      </button>
                      <button
                        className="ib size-9 rounded-md text-secondary hover:bg-subtle hover:text-primary"
                        id="tdn"
                        aria-label="Bad answer"
                        aria-expanded="false"
                      >
                        <svg className="i size-4" aria-hidden="true"><path d="M7 13V4H4v9zM7 13l4 8a2 2 0 0 0 2-2v-4h6a2 2 0 0 0 2-2l-1.5-7A2 2 0 0 0 17.5 4H7" /></svg>
                      </button>
                      <div className="rs hidden absolute right-0 top-9 z-10 w-[200px] border border-line rounded-lg bg-surface p-1">
                        <button onClick={() => {}} className="w-full text-left px-3 py-2 rounded-sm text-sm hover:bg-subtle">Wrong numbers</button>
                        <button onClick={() => {}} className="w-full text-left px-3 py-2 rounded-sm text-sm hover:bg-subtle">Wrong sources</button>
                        <button onClick={() => {}} className="w-full text-left px-3 py-2 rounded-sm text-sm hover:bg-subtle">Out of date</button>
                        <button onClick={() => {}} className="w-full text-left px-3 py-2 rounded-sm text-sm hover:bg-subtle">Incomplete</button>
                      </div>
                    </div>
                  </div>
                  <p className="meta text-xs text-muted mt-2">{messages.ask.basedOn}</p>
                </div>
                <div className="rel flex flex-col gap-0">
                  <button className="rel-button flex items-center justify-between text-left px-3 py-3 border-t border-line hover:text-accent">
                    What drove the increase in freight costs?<svg className="i size-4" aria-hidden="true"><path d="M9 6l6 6-6 6" /></svg>
                  </button>
                  <button className="rel-button flex items-center justify-between text-left px-3 py-3 border-t border-line hover:text-accent">
                    How does Q3 margin compare with budget?<svg className="i size-4" aria-hidden="true"><path d="M9 6l6 6-6 6" /></svg>
                  </button>
                </div>
              </>
            )}
            {state === 'insufficient' && (
              <div className="card rounded-lg border border-line bg-surface p-4 flex flex-col gap-3">
                <div className="t flex items-start gap-3">
                  <span aria-hidden="true" className="text-info">i</span>
                  <div className="flex-1">
                    <h2 className="text-[16px] leading-[24px] font-semibold text-primary">
                      {messages.results.insufficientData}
                    </h2>
                    <p className="text-xs text-secondary">{insufficientReason}</p>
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
            <div className="boxbar flex items-center gap-2 mt-2">
              <span className="fchip inline-flex items-center gap-1.5 h-7 px-2.5 rounded-full border border-line bg-surface text-xs text-secondary">
                {messages.ask.scopePeriod}
                <svg className="i size-3" aria-hidden="true"><path d="M6 6l12 12M18 6 6 18" /></svg>
              </span>
              <span className="fchip inline-flex items-center gap-1.5 h-7 px-2.5 rounded-full border border-line bg-surface text-xs text-secondary">
                {messages.ask.scopeAllCategories}
              </span>
              <button
                className={`send inline-flex min-h-9 min-w-9 items-center justify-center rounded-md bg-inverse text-white ${isStreaming ? '' : ''}`}
                onClick={isStreaming ? handleStop : handleSend}
                aria-label={isStreaming ? 'Stop' : 'Send question'}
              >
                <svg className="i size-4" aria-hidden="true">
                  {isStreaming ? (
                    <rect x="7" y="7" width="10" height="10" rx="1.5" />
                  ) : (
                    <path d="M12 19V5M5 12l7-7 7 7" />
                  )}
                </svg>
              </button>
            </div>
          </div>
        </div>
      </main>
      <div className={`pscrim fixed inset-0 z-40 ${sourcePanel.open ? 'on' : ''} bg-inverse/35`} onClick={closeSourcePanel} />
      <aside
        className={`
          panel ${sourcePanel.open ? 'open' : ''}
          fixed z-50 w-[480px] overflow-hidden bg-surface border-l border-line flex flex-col min-h-0 transition-all duration-150 ease-out
        `}
        aria-label="Source viewer"
        data-open={sourcePanel.open ? 'true' : 'false'}
      >
        <div className="ph flex items-start gap-3 border-b border-line p-4">
          <div className="flex-1">
            <h2 id="pt" className="text-lg font-semibold text-primary">{META[sourcePanel.src ?? 1]![0]}</h2>
            <div className="m flex flex-wrap gap-2 mt-1 text-xs text-muted leading-4">
              <span>{META[sourcePanel.src ?? 1]![1]}</span>
              <span className="badge inline-flex items-center gap-1 h-5.5 rounded-sm bg-subtle px-2 text-xs font-medium text-secondary whitespace-nowrap">Final</span>
            </div>
          </div>
          <button className="ib size-8 rounded-md text-secondary hover:bg-subtle hover:text-primary" onClick={closeSourcePanel} aria-label="Close source viewer">
            <svg className="i size-4" aria-hidden="true"><path d="M6 6l12 12M18 6 6 18" /></svg>
          </button>
        </div>
        <div className="tabs flex items-center gap-2 p-3 border-b border-line" role="tablist">
          <button role="tab" aria-selected="true" data-tab="1" className="h-8 w-8 rounded-md border border-line font-medium bg-inverse text-white border-inverse">1</button>
          <button role="tab" aria-selected="false" data-tab="2" className="h-8 w-8 rounded-md border border-line font-medium text-secondary hover:bg-subtle">2</button>
          <span className="sp ml-auto text-xs text-muted" id="pg">{META[sourcePanel.src ?? 1]![1]}</span>
        </div>
        <div className="pb flex-1 overflow-y-auto p-5">
          <div className={sourcePanel.src === 1 ? 'src' : 'src hidden'} id="s1">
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
                    <td className="r px-3 py-2 border-b border-line tabular-nums font-medium bg-highlight font-medium">37.8</td>
                  </tr>
                </tbody>
              </table>
            </div>
          </div>
          <div className={sourcePanel.src === 2 ? 'src' : 'src hidden'} id="s2">
            <p className="ctx text-sm leading-5 text-secondary mb-3">Freight and logistics costs were the largest single driver of the quarter’s <mark className="bg-highlight px-1 rounded">cost of goods sold increase</mark>.</p>
            <h3 className="text-sm font-semibold text-primary">Table 1: Cost breakdown</h3>
            <p className="u text-xs text-muted mb-3">USD thousands</p>
            <div className="fig overflow-x-auto border border-line rounded-md bg-surface">
              <table className="border-collapse w-full text-sm">
                <thead>
                  <tr>
                    <th className="r px-3 py-2 text-left border-b border-line bg-subtle font-medium text-secondary text-xs">Item</th>
                    <th className="r px-3 py-2 text-right border-b border-line bg-subtle font-medium text-secondary text-xs">Q2 2026</th>
                    <th className="r px-3 py-2 text-right border-b border-line bg-subtle font-medium text-secondary text-xs">Q3 2026</th>
                  </tr>
                </thead>
                <tbody>
                  <tr>
                    <td className="r px-3 py-2 border-b border-line">Raw materials</td>
                    <td className="r px-3 py-2 border-b border-line tabular-nums">1,402.6</td>
                    <td className="r px-3 py-2 border-b border-line tabular-nums">2,998.2</td>
                  </tr>
                  <tr className="hl">
                    <td className="r px-3 py-2 border-b border-line font-medium">Freight and logistics</td>
                    <td className="r px-3 py-2 border-b border-line tabular-nums font-medium">612.0</td>
                    <td className="r px-3 py-2 border-b border-line tabular-nums font-medium bg-highlight font-medium">806.0</td>
                  </tr>
                  <tr>
                    <td className="r px-3 py-2 border-b border-line">Direct labour</td>
                    <td className="r px-3 py-2 border-b border-line tabular-nums">695.5</td>
                    <td className="r px-3 py-2 border-b border-line tabular-nums">680.3</td>
                  </tr>
                </tbody>
              </table>
            </div>
          </div>
        </div>
        <div className="pf flex gap-2 p-3 border-t border-line">
          <button className="btn inline-flex min-h-9 items-center justify-center gap-2 rounded-md border border-line-strong bg-surface px-4 text-sm font-medium text-primary hover:bg-subtle">Copy citation</button>
          <button className="btn inline-flex min-h-9 items-center justify-center gap-2 rounded-md border border-line-strong bg-surface px-4 text-sm font-medium text-primary hover:bg-subtle">Report wrong source</button>
        </div>
      </aside>
    </div>
  );
}

export default AskScreen;
