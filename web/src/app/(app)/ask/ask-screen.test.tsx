import { render, screen, fireEvent, act } from '@testing-library/react';
import { describe, expect, it, vi, beforeEach, afterEach } from 'vitest';

import { AskScreen } from './ask-screen';
import { streamAskQuestion } from '@/lib/api/events';

import type { CurrentUser } from '@/lib/auth/current-user';

const USER = {
  company_id: 'company-1',
  user_id: 'user-1',
  role: 'executive_leadership',
  permissions: ['read', 'dashboard_view', 'kpi_view'],
  category_permissions: {},
} as CurrentUser;
const PERMISSIONS = ['read', 'dashboard_view', 'kpi_view'];

vi.mock('@/lib/api/events', () => ({
  streamAskQuestion: vi.fn(),
}));

const MOCKED_STREAM = vi.mocked(streamAskQuestion);

function renderAsk() {
  return render(<AskScreen user={USER} permissions={PERMISSIONS} />);
}

function sendQuestion(text = 'Why did gross margin fall in Q3?') {
  const textarea = screen.getByPlaceholderText('Ask about your documents');
  fireEvent.change(textarea, { target: { value: text } });
  fireEvent.click(screen.getByRole('button', { name: 'Send question' }));
}

function mockDemoStream() {
  const SENTENCE_1 =
    'Gross margin fell from 41.2% in Q2 to 37.8% in Q3 2026, a drop of 3.4 points.';
  const SENTENCE_2 =
    "Cost of goods sold rose faster than revenue. Revenue grew 4.6%, while cost of goods sold grew 10.1%, mostly from higher freight and raw material costs.";
  MOCKED_STREAM.mockImplementation(async (_input, options) => {
    const { onEvent, signal } = options;
    const timers: NodeJS.Timeout[] = [];
    const later = (f: () => void, ms: number) => {
      const t = setTimeout(f, ms);
      timers.push(t);
    };
    later(() => onEvent?.({ type: 'status', status: 'checking_numbers' }), 500);
    later(() => onEvent?.({ type: 'status', status: 'verifying_sources' }), 1000);
    later(() => onEvent?.({ type: 'delta', text: SENTENCE_1 }), 1100);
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
    mockDemoStream();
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

  it('shows the question bubble when a question is sent', () => {
    renderAsk();
    sendQuestion();
    expect(screen.getAllByText('Why did gross margin fall in Q3?')).toHaveLength(2);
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

  it('keeps sentences already shown when stopping', () => {
    renderAsk();
    sendQuestion();
    fireEvent.click(screen.getByRole('button', { name: 'Stop' }));
    expect(screen.getByText('Stopped. Ask again or rephrase.')).toBeInTheDocument();
    act(() => { vi.advanceTimersByTime(1600); });
    expect(
      screen.queryByText('Gross margin fell from 41.2% in Q2 to 37.8% in Q3 2026, a drop of 3.4 points.'),
    ).toBeNull();
  });

  it('opens the source viewer panel when a citation chip is clicked', () => {
    renderAsk();
    sendQuestion();
    act(() => { vi.advanceTimersByTime(1600); });
    const chipButton = screen.getAllByRole('button', {
      name: 'Source 1: Q3 Management Report, page 12, table 4',
    });
    fireEvent.click(chipButton[0]!);
    expect(screen.getByRole('complementary', { name: 'Source viewer' })).toHaveAttribute('data-open', 'true');
    expect(screen.getByRole('heading', { name: 'Q3 Management Report' })).toBeInTheDocument();
  });

  it('closes the source viewer panel on Escape', () => {
    renderAsk();
    sendQuestion();
    act(() => { vi.advanceTimersByTime(1600); });
    const chipButton = screen.getAllByRole('button', {
      name: 'Source 1: Q3 Management Report, page 12, table 4',
    });
    fireEvent.click(chipButton[0]!);
    const panel = screen.getByRole('complementary', { name: 'Source viewer' });
    expect(panel).toHaveAttribute('data-open', 'true');
    fireEvent.keyDown(document, { key: 'Escape' });
    expect(panel).toHaveAttribute('data-open', 'false');
    expect(chipButton[0]).toHaveFocus();
  });

  it('shows the [2] citation chip for the second sentence', () => {
    renderAsk();
    sendQuestion();
    act(() => { vi.advanceTimersByTime(1600); });
    expect(
      screen.getAllByRole('button', { name: 'Source 2: Q3 Cost Breakdown, page 3, table 1' }),
    ).toHaveLength(2);
  });

  it('renders the figures table with citation chips', () => {
    renderAsk();
    sendQuestion();
    act(() => { vi.advanceTimersByTime(1600); });
    expect(screen.getByText('USD thousands, Q2 2026 vs Q3 2026')).toBeInTheDocument();
    expect(screen.getAllByText('4,608.0')).toHaveLength(2);
    expect(screen.getAllByText('4,820.5')).toHaveLength(2);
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

  it('clears fake-clock notices when the stream completes at 1600ms', () => {
    renderAsk();
    sendQuestion();
    act(() => { vi.advanceTimersByTime(1600); });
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
});
