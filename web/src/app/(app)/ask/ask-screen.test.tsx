import { render, screen, fireEvent, act, within } from '@testing-library/react';
import { describe, expect, it, vi, beforeEach, afterEach } from 'vitest';

import { AskScreen } from './ask-screen';
import { fetchSourceViewer, reportWrongSource, streamAskQuestion } from '@/lib/api/events';

import type { CurrentUser } from '@/lib/auth/current-user';
import { v1Response } from '../../../../test/support/source-viewer';

const USER = {
  company_id: 'company-1',
  user_id: 'user-1',
  role: 'executive_leadership',
  permissions: ['read', 'dashboard_view', 'kpi_view'],
  category_permissions: {},
} as CurrentUser;
const PERMISSIONS = ['read', 'dashboard_view', 'kpi_view'];

vi.mock('next/navigation', () => ({
  useRouter: () => ({
    push: vi.fn(),
    replace: vi.fn(),
    refresh: vi.fn(),
  }),
}));

vi.mock('@/lib/api/events', async () => {
  const actual = await vi.importActual('@/lib/api/events');
  return {
    ...actual,
    streamAskQuestion: vi.fn(),
    fetchSourceViewer: vi.fn(),
    reportWrongSource: vi.fn(),
  };
});

const MOCKED_STREAM = vi.mocked(streamAskQuestion);
const MOCKED_SOURCE = vi.mocked(fetchSourceViewer);
const MOCKED_REPORT = vi.mocked(reportWrongSource);
const MOCK_CLIPBOARD = vi.fn().mockResolvedValue(undefined);

const SENTENCE_1 =
  'Gross margin fell from 41.2% in Q2 to 37.8% in Q3 2026, a drop of 3.4 points.';
const SENTENCE_2 =
  "Cost of goods sold rose faster than revenue. Revenue grew 4.6%, while cost of goods sold grew 10.1%, mostly from higher freight and raw material costs.";

function renderAsk() {
  return render(<AskScreen user={USER} permissions={PERMISSIONS} />);
}

function sendQuestion(text = 'Why did gross margin fall in Q3?') {
  const textarea = screen.getByPlaceholderText('Ask about your documents');
  fireEvent.change(textarea, { target: { value: text } });
  fireEvent.click(screen.getByRole('button', { name: 'Send question' }));
}

function answerCol(): HTMLElement {
  const col = document.querySelector('.col');
  if (!col) throw new Error('answer column missing');
  return col as HTMLElement;
}

function mockDemoStream() {
  MOCKED_STREAM.mockImplementation(async (_input, options) => {
    const { onEvent, signal } = options;
    const timers: NodeJS.Timeout[] = [];
    const later = (f: () => void, ms: number) => {
      const t = setTimeout(f, ms);
      timers.push(t);
    };
    later(() => onEvent?.({ type: 'status', status: 'checking_numbers' }), 500);
    later(() => onEvent?.({ type: 'status', status: 'verifying_sources' }), 1000);
    later(
      () =>
        onEvent?.({
          type: 'citation',
          citation: {
            document_id: 'doc-1',
            citation_id: 'c1',
            document_title: 'Q3 Management Report',
            page_number: 12,
            table_id: '4',
            document_version: '2',
          },
        }),
      1050,
    );
    later(() => onEvent?.({ type: 'delta', text: SENTENCE_1 }), 1100);
    later(
      () =>
        onEvent?.({
          type: 'citation',
          citation: {
            document_id: 'doc-2',
            citation_id: 'c2',
            document_title: 'Q3 Cost Breakdown',
            page_number: 3,
            table_id: '1',
          },
        }),
      1150,
    );
    later(() => onEvent?.({ type: 'delta', text: SENTENCE_2 }), 1200);
    later(() => onEvent?.({ type: 'complete' }), 1600);
    signal?.addEventListener('abort', () => {
      timers.forEach((t) => clearTimeout(t));
    });
    return Promise.resolve();
  });
}

describe('AskScreen', () => {
  beforeEach(() => {
    vi.useFakeTimers();
    MOCK_CLIPBOARD.mockClear();
    Object.assign(navigator, { clipboard: { writeText: MOCK_CLIPBOARD } });
    MOCKED_REPORT.mockResolvedValue(undefined);
    mockDemoStream();
    MOCKED_SOURCE.mockImplementation(async (citation) => {
      const text = `Verified text for ${citation.document_id}`;
      return v1Response({
        document_id: citation.document_id,
        document_title: citation.document_title ?? 'Document',
        document_version: String(citation.document_version ?? 'v1'),
        page_number: typeof citation.page_number === 'number' ? citation.page_number : null,
        blocks: [{ block_type: 'paragraph', text, start_char: 0, end_char: text.length }],
      });
    });
  });

  afterEach(() => {
    vi.useRealTimers();
    vi.restoreAllMocks();
  });

  it('renders the empty state on first load', () => {
    renderAsk();
    expect(screen.getByRole('heading', { name: 'What would you like to know?' })).toBeInTheDocument();
    expect(screen.getByText('Searching 124 documents, latest versions only.')).toBeInTheDocument();
  });

  // --- icon geometry (viewBox) ---

  it('declares a viewBox on every inline SVG in every Ask screen state', () => {
    const seen = new Set<string>();
    const check = (container: HTMLElement) => {
      for (const svg of container.querySelectorAll('svg')) {
        expect(
          svg.getAttribute('viewBox'),
          `svg without viewBox clips its 24-unit path: ${svg.outerHTML.slice(0, 100)}`,
        ).not.toBeNull();
        seen.add(svg.outerHTML);
      }
    };

    // denied state (info icon)
    const denied = render(<AskScreen user={USER} permissions={[]} />);
    check(denied.container);
    denied.unmount();

    // empty state: filter-chip close, send arrow, panel close
    const empty = renderAsk();
    check(empty.container);
    expect(empty.container.querySelector('button.send svg')).toHaveAttribute(
      'viewBox',
      '0 0 24 24',
    );
    expect(empty.container.querySelector('.fchip svg')).toHaveAttribute(
      'viewBox',
      '0 0 24 24',
    );
    empty.unmount();

    // "Waking up" notice (2s fake clock)
    MOCKED_STREAM.mockImplementation(async () => {});
    const waking = renderAsk();
    sendQuestion();
    act(() => {
      vi.advanceTimersByTime(2000);
    });
    check(waking.container);
    waking.unmount();

    // answered: done check, citation chips, feedback buttons, related chevrons
    MOCKED_STREAM.mockImplementation(async (_input, options) => {
      const { onEvent } = options;
      setTimeout(
        () =>
          onEvent?.({
            type: 'citation',
            citation: { document_id: 'doc-1', citation_id: 'c1', document_title: 'Q3 Report' },
          }),
        100,
      );
      setTimeout(() => onEvent?.({ type: 'delta', text: SENTENCE_1 }), 150);
      setTimeout(
        () => onEvent?.({ type: 'complete', relatedQuestions: ['Cash position at end of August?'] }),
        200,
      );
    });
    const answered = renderAsk();
    sendQuestion();
    act(() => {
      vi.advanceTimersByTime(200);
    });
    check(answered.container);
    answered.unmount();

    // stopped mid-stream: warning triangle
    MOCKED_STREAM.mockImplementation(async () => {});
    const stopped = renderAsk();
    sendQuestion();
    act(() => {
      vi.advanceTimersByTime(150);
    });
    fireEvent.click(screen.getByRole('button', { name: 'Stop' }));
    check(stopped.container);
    stopped.unmount();

    // stream error: warning notice
    MOCKED_STREAM.mockImplementation(async (_input, options) => {
      setTimeout(() => options.onEvent?.({ type: 'error', code: 'busy' }), 100);
    });
    const errored = renderAsk();
    sendQuestion();
    act(() => {
      vi.advanceTimersByTime(100);
    });
    check(errored.container);
    errored.unmount();

    // The inline panel's close icon moved to SourceViewer, covered by source-viewer.test.tsx.
    expect(seen.size, 'the state walk must cover every icon in the screen').toBeGreaterThanOrEqual(11);
  });

  it('sends an example question when its button is clicked', () => {
    renderAsk();
    fireEvent.click(screen.getByRole('button', { name: 'Why did gross margin fall in Q3?' }));
    expect(MOCKED_STREAM).toHaveBeenCalledTimes(1);
    expect(MOCKED_STREAM.mock.calls[0]?.[0]?.question).toBe('Why did gross margin fall in Q3?');
    expect(screen.getAllByTestId('skeleton')).toHaveLength(2);
    expect(screen.getByRole('button', { name: 'Stop' })).toBeInTheDocument();
  });

  it('shows the question bubble when a question is sent', () => {
    renderAsk();
    sendQuestion();
    expect(screen.getAllByText('Why did gross margin fall in Q3?').length).toBeGreaterThanOrEqual(1);
  });

  it('shows status and skeletons while streaming', () => {
    renderAsk();
    sendQuestion();
    expect(screen.getByText('Searching documents')).toBeInTheDocument();
    expect(screen.getAllByTestId('skeleton')).toHaveLength(2);
  });

  it('changes the send button to Stop while streaming', () => {
    renderAsk();
    sendQuestion();
    expect(screen.getByRole('button', { name: 'Stop' })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Send question' })).toBeNull();
  });

  it('keeps sentences already shown when stopping', async () => {
    MOCKED_STREAM.mockImplementation(async (_input, options) => {
      setTimeout(() => options.onEvent?.({ type: 'delta', text: SENTENCE_1 }), 100);
    });
    renderAsk();
    sendQuestion();
    await act(async () => {
      vi.advanceTimersByTime(100);
    });
    expect(screen.getByText(SENTENCE_1)).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Stop' }));
    expect(screen.getByText('Stopped. Ask again or rephrase.')).toBeInTheDocument();
    expect(screen.getByText(SENTENCE_1)).toBeInTheDocument();
  });

  it('opens the source viewer panel when a citation chip is clicked', async () => {
    renderAsk();
    sendQuestion();
    await act(async () => {
      vi.advanceTimersByTime(1600);
    });
    const chipButton = screen.getAllByRole('button', {
      name: 'Source 1: Q3 Management Report, page 12',
    });
    fireEvent.click(chipButton[0]!);
    const panel = screen.getByTestId('shared-source-viewer');
    expect(panel).toBeInTheDocument();
    expect(panel).toHaveClass('panel', 'open');
    expect(panel.className).not.toContain('fixed');
    expect(screen.getByRole('dialog', { name: 'Source viewer' })).toHaveAttribute('data-open', 'true');
    expect(screen.getByRole('heading', { name: 'Q3 Management Report' })).toBeInTheDocument();
  });

  it('shows a readable version number instead of a UUID in the source panel', async () => {
    const uuid = 'bcb284f1-986b-4ed8-a79a-89aa2485c7a4';
    MOCKED_SOURCE.mockImplementationOnce(async (citation) =>
      v1Response({
        document_id: citation.document_id,
        document_title: citation.document_title ?? 'Document',
        document_version: uuid,
        version_number: 1,
        page_number: typeof citation.page_number === 'number' ? citation.page_number : null,
        blocks: [{ block_type: 'paragraph', text: 'Verified text', start_char: 0, end_char: 13 }],
      }),
    );

    renderAsk();
    sendQuestion();
    await act(async () => {
      vi.advanceTimersByTime(1600);
    });
    await act(async () => {
      fireEvent.click(screen.getAllByRole('button', { name: 'Source 1: Q3 Management Report, page 12' })[0]!);
    });

    const panel = screen.getByRole('dialog', { name: 'Source viewer' });
    expect(within(panel).getByText('Version 1')).toBeInTheDocument();
    expect(panel.textContent).not.toContain(uuid);
  });

  it('closes the source viewer panel on Escape and returns focus to the chip', async () => {
    renderAsk();
    sendQuestion();
    await act(async () => {
      vi.advanceTimersByTime(1600);
    });
    const chipButton = screen.getAllByRole('button', {
      name: 'Source 1: Q3 Management Report, page 12',
    });
    fireEvent.click(chipButton[0]!);
    const panel = screen.getByRole('dialog', { name: 'Source viewer' });
    expect(panel).toHaveAttribute('data-open', 'true');
    fireEvent.keyDown(document, { key: 'Escape' });
    expect(screen.queryByRole('dialog', { name: 'Source viewer' })).toBeNull();
    expect(chipButton[0]).toHaveFocus();
  });

  it('traps focus inside the source viewer panel', async () => {
    renderAsk();
    sendQuestion();
    await act(async () => {
      vi.advanceTimersByTime(1600);
    });
    const chipButton = screen.getAllByRole('button', {
      name: 'Source 1: Q3 Management Report, page 12',
    });
    fireEvent.click(chipButton[0]!);
    const closeBtn = screen.getByRole('button', { name: 'Close' });
    expect(closeBtn).toHaveFocus();
    fireEvent.keyDown(document, { key: 'Tab', shiftKey: true });
    expect(screen.getByRole('button', { name: 'Next' })).toHaveFocus();
    fireEvent.keyDown(document, { key: 'Tab' });
    expect(closeBtn).toHaveFocus();
  });

  it('shows one citation chip per citation event', async () => {
    renderAsk();
    sendQuestion();
    await act(async () => {
      vi.advanceTimersByTime(1600);
    });
    expect(
      screen.getAllByRole('button', { name: 'Source 1: Q3 Management Report, page 12' }),
    ).toHaveLength(1);
    expect(
      screen.getAllByRole('button', { name: 'Source 2: Q3 Cost Breakdown, page 3' }),
    ).toHaveLength(1);
  });

  it('opens the selected citation with one tab per citation and API-backed content', async () => {
    renderAsk();
    sendQuestion();
    await act(async () => {
      vi.advanceTimersByTime(1600);
    });

    const chips = screen.getAllByRole('button', { name: /^Source \d:/ });
    await act(async () => {
      fireEvent.click(chips[1]!);
    });

    const tabs = screen.getAllByRole('tab');
    expect(tabs).toHaveLength(2);
    expect(tabs[0]).toHaveAttribute('aria-selected', 'false');
    expect(tabs[1]).toHaveAttribute('aria-selected', 'true');
    expect(screen.getByRole('heading', { name: 'Q3 Cost Breakdown' })).toBeInTheDocument();
    expect(screen.getByText('Verified text for doc-2')).toBeInTheDocument();
    expect(screen.queryByText('4,820.5')).toBeNull();
    expect(MOCKED_SOURCE).toHaveBeenCalledWith(
      expect.objectContaining({ citation_id: 'c2' }),
      expect.objectContaining({ signal: expect.any(AbortSignal) }),
    );
  });

  it('loads the source for the tab clicked in the source viewer', async () => {
    renderAsk();
    sendQuestion();
    await act(async () => {
      vi.advanceTimersByTime(1600);
    });
    await act(async () => {
      fireEvent.click(screen.getAllByRole('button', { name: 'Source 1: Q3 Management Report, page 12' })[0]!);
    });

    MOCKED_SOURCE.mockClear();
    await act(async () => {
      fireEvent.click(screen.getAllByRole('tab')[1]!);
    });

    expect(MOCKED_SOURCE).toHaveBeenCalledWith(
      expect.objectContaining({ citation_id: 'c2' }),
      expect.objectContaining({ signal: expect.any(AbortSignal) }),
    );
    expect(screen.getByRole('heading', { name: 'Q3 Cost Breakdown' })).toBeInTheDocument();
  });

  it('moves between citations with J and K while the viewer is open', async () => {
    renderAsk();
    sendQuestion();
    await act(async () => {
      vi.advanceTimersByTime(1600);
    });
    await act(async () => {
      fireEvent.click(screen.getAllByRole('button', { name: 'Source 1: Q3 Management Report, page 12' })[0]!);
    });

    await act(async () => {
      fireEvent.keyDown(document, { key: 'j' });
    });
    expect(screen.getAllByRole('tab')[1]).toHaveAttribute('aria-selected', 'true');
    expect(screen.getByRole('heading', { name: 'Q3 Cost Breakdown' })).toBeInTheDocument();

    await act(async () => {
      fireEvent.keyDown(document, { key: 'k' });
    });
    expect(screen.getAllByRole('tab')[0]).toHaveAttribute('aria-selected', 'true');
    expect(screen.getByRole('heading', { name: 'Q3 Management Report' })).toBeInTheDocument();
  });

  it('shows a non-leaking unavailable state for a citation without API content', async () => {
    MOCKED_SOURCE.mockResolvedValueOnce({ status: 'not_available' });
    renderAsk();
    sendQuestion();
    await act(async () => {
      vi.advanceTimersByTime(1600);
    });
    await act(async () => {
      fireEvent.click(screen.getAllByRole('button', { name: /^Source \d:/ })[0]!);
    });
    expect(screen.getByText('This source is not available.')).toBeInTheDocument();
  });

  it('does not render fabricated figures for an API-driven answer', async () => {
    renderAsk();
    sendQuestion();
    await act(async () => {
      vi.advanceTimersByTime(1600);
    });
    expect(within(answerCol()).queryByText('USD thousands, Q2 2026 vs Q3 2026')).toBeNull();
    expect(within(answerCol()).queryByText('4,608.0')).toBeNull();
    expect(within(answerCol()).queryByText('4,820.5')).toBeNull();
    expect(screen.getByText(SENTENCE_1)).toBeInTheDocument();
    expect(screen.getByText(SENTENCE_2)).toBeInTheDocument();
  });

  // --- Fake clock (ticket #389) ---

  it('shows "Waking up, please wait." after 2 seconds with an indeterminate bar', () => {
    MOCKED_STREAM.mockImplementation(async () => {});
    renderAsk();
    sendQuestion();
    expect(screen.queryByText('Waking up, please wait.')).toBeNull();
    act(() => { vi.advanceTimersByTime(2000); });
    expect(screen.getByText('Waking up, please wait.')).toBeInTheDocument();
    expect(screen.getAllByTestId('skeleton')).toHaveLength(2);
  });

  it('shows "Still working on your question." after 8 seconds', () => {
    MOCKED_STREAM.mockImplementation(async () => {});
    renderAsk();
    sendQuestion();
    act(() => { vi.advanceTimersByTime(2000); });
    act(() => { vi.advanceTimersByTime(6000); });
    expect(screen.getByText('Still working on your question.')).toBeInTheDocument();
  });

  it('clears fake-clock notices when the stream completes at 1600ms', async () => {
    renderAsk();
    sendQuestion();
    await act(async () => {
      vi.advanceTimersByTime(1600);
    });
    expect(screen.queryByText('Waking up, please wait.')).toBeNull();
    expect(screen.queryByText('Still working on your question.')).toBeNull();
    expect(screen.getByText('Searched documents, checked numbers, verified sources')).toBeInTheDocument();
  });

  it('clears fake-clock notices when stopping', () => {
    renderAsk();
    sendQuestion();
    act(() => { vi.advanceTimersByTime(1000); });
    fireEvent.click(screen.getByRole('button', { name: 'Stop' }));
    expect(screen.queryByText('Waking up, please wait.')).toBeNull();
    expect(screen.queryByText('Still working on your question.')).toBeNull();
  });

  // --- failure modes (non-leaking, keep shown sentences) ---

  it('shows a generic notice when the stream request fails, with no fabricated answer', async () => {
    MOCKED_STREAM.mockImplementation(() =>
      Promise.reject(new Error('connect ECONNREFUSED 127.0.0.1:8000')),
    );
    renderAsk();
    sendQuestion();
    await act(async () => {
      vi.advanceTimersByTime(1);
    });
    expect(screen.getByText('Temporarily unavailable. Please try again.')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Try again' })).toBeInTheDocument();
    expect(within(answerCol()).queryByText('4,608.0')).toBeNull();
    expect(within(answerCol()).queryByText('USD thousands, Q2 2026 vs Q3 2026')).toBeNull();
    expect(screen.queryByText(/ECONNREFUSED/)).toBeNull();
    expect(screen.queryByText(/TypeError/)).toBeNull();
  });

  it('keeps shown sentences when the stream reports an error', async () => {
    MOCKED_STREAM.mockImplementation(async (_input, options) => {
      const { onEvent, signal } = options;
      const t1 = setTimeout(() => onEvent?.({ type: 'delta', text: SENTENCE_1 }), 100);
      const t2 = setTimeout(() => onEvent?.({ type: 'error', code: 'busy' }), 200);
      signal?.addEventListener('abort', () => {
        clearTimeout(t1);
        clearTimeout(t2);
      });
    });
    renderAsk();
    sendQuestion();
    await act(async () => {
      vi.advanceTimersByTime(200);
    });
    expect(screen.getByText(SENTENCE_1)).toBeInTheDocument();
    expect(screen.getByText('We’re busy right now. Please try again in a moment.')).toBeInTheDocument();
    expect(within(answerCol()).queryByText('4,608.0')).toBeNull();
  });

  // --- denied / insufficient states ---

  it('denied view leaks nothing when read permission is missing', () => {
    render(<AskScreen user={USER} permissions={[]} />);
    expect(screen.queryByText('You don’t have access to this.')).toBeInTheDocument();
    expect(screen.queryByText('Waking up, please wait.')).toBeNull();
    expect(screen.queryByText('Still working on your question.')).toBeNull();
  });

  it('insufficient data state shows the card and Upload/Rephrase buttons', () => {
    render(<AskScreen user={USER} permissions={['read', 'dashboard_view', 'kpi_view', 'upload']} />);
    sendQuestion();
    act(() => {
      MOCKED_STREAM.mock.calls[0]?.[1]?.onEvent?.({
        type: 'insufficient_data',
        reason: "I couldn't find Q4 2026 figures.",
      });
    });
    act(() => { vi.advanceTimersByTime(1); });
    expect(screen.getByText("I don’t have enough data to answer this.")).toBeInTheDocument();
    expect(screen.getByText("I couldn't find Q4 2026 figures.")).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Upload a document' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Rephrase' })).toBeInTheDocument();
  });

  it('keeps the insufficient card when complete follows insufficient_data', () => {
    render(<AskScreen user={USER} permissions={['read', 'dashboard_view', 'kpi_view', 'upload']} />);
    sendQuestion();
    act(() => {
      const onEvent = MOCKED_STREAM.mock.calls[0]?.[1]?.onEvent;
      onEvent?.({ type: 'insufficient_data', reason: 'no_evidence' });
      onEvent?.({ type: 'complete', insufficientData: true });
    });
    act(() => { vi.advanceTimersByTime(1); });
    expect(screen.getByText("I don’t have enough data to answer this.")).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Try again' })).toBeNull();
  });

  it('does not leak raw backend reason codes', () => {
    render(<AskScreen user={USER} permissions={['read', 'dashboard_view', 'kpi_view', 'upload']} />);
    sendQuestion();
    act(() => {
      MOCKED_STREAM.mock.calls[0]?.[1]?.onEvent?.({
        type: 'insufficient_data',
        reason: 'no_evidence',
      });
    });
    act(() => { vi.advanceTimersByTime(1); });
    expect(screen.getByText("I don’t have enough data to answer this.")).toBeInTheDocument();
    expect(screen.queryByText('no_evidence')).toBeNull();
  });

  it('shows the insufficient card when complete carries the insufficient_data flag alone', () => {
    render(<AskScreen user={USER} permissions={['read', 'dashboard_view', 'kpi_view', 'upload']} />);
    sendQuestion();
    act(() => {
      MOCKED_STREAM.mock.calls[0]?.[1]?.onEvent?.({
        type: 'complete',
        insufficientData: true,
      });
    });
    act(() => { vi.advanceTimersByTime(1); });
    expect(screen.getByText("I don’t have enough data to answer this.")).toBeInTheDocument();
  });

  it('strips inline citation markers from answer text', () => {
    MOCKED_STREAM.mockImplementation(async (_input, options) => {
      setTimeout(() => options.onEvent?.({ type: 'delta', text: 'Revenue was $416,161 million [1][2][3].' }), 100);
      setTimeout(
        () =>
          options.onEvent?.({
            type: 'citation',
            citation: { document_id: 'doc-1', citation_id: 'c1', document_title: 'FY2025 10-K', page_number: 1 },
          }),
        110,
      );
      setTimeout(() => options.onEvent?.({ type: 'complete' }), 150);
    });
    renderAsk();
    sendQuestion();
    act(() => {
      vi.advanceTimersByTime(150);
    });
    expect(screen.getByText('Revenue was $416,161 million.')).toBeInTheDocument();
    expect(screen.queryByText('Revenue was $416,161 million [1][2][3].')).toBeNull();
  });

  it('copies the selected citation from the shared SourceViewer', async () => {
    renderAsk();
    sendQuestion();
    await act(async () => {
      vi.advanceTimersByTime(1600);
    });
    const chips = screen.getAllByRole('button', { name: /^Source \d:/ });
    await act(async () => {
      fireEvent.click(chips[1]!);
    });
    const copyButton = screen.getByRole('button', { name: 'Copy citation' });
    await act(async () => {
      fireEvent.click(copyButton);
    });
    expect(MOCK_CLIPBOARD).toHaveBeenCalledWith(expect.stringContaining('Q3 Cost Breakdown'));
    expect(MOCK_CLIPBOARD).toHaveBeenCalledWith(expect.stringContaining('Citation ID: c2'));
  });

  it('reports a wrong source from the shared SourceViewer', async () => {
    renderAsk();
    sendQuestion();
    await act(async () => {
      vi.advanceTimersByTime(1600);
    });
    const chips = screen.getAllByRole('button', { name: /^Source \d:/ });
    await act(async () => {
      fireEvent.click(chips[1]!);
    });
    await act(async () => {
      fireEvent.click(screen.getByRole('button', { name: 'Report wrong source' }));
    });
    expect(MOCKED_REPORT).toHaveBeenCalledWith(expect.objectContaining({
      document_id: 'doc-2',
      citation_id: 'c2',
      document_title: 'Q3 Cost Breakdown',
    }));
  });

});
