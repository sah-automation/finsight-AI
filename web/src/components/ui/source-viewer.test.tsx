import { readFileSync } from 'node:fs';
import { join } from 'node:path';

import { render, screen, waitFor, act } from '@testing-library/react';
import { describe, expect, it, vi, beforeEach } from 'vitest';
import userEvent from '@testing-library/user-event';

import { SourceViewer } from '@/components/ui/source-viewer';
import { messages } from '@/lib/messages';
import {
  ApiSessionExpiredError,
  ApiSourceViewerError,
  fetchSourceViewer,
  fetchOriginalDocument,
  reportWrongSource,
  type SourceViewerResponse,
} from '@/lib/api/events';
import {
  tableHighlight,
  textHighlight,
  v1Fixture,
  v1Response,
  v1Table,
  tableRefBlock,
} from '../../../test/support/source-viewer';
import { findRepoRoot } from '../../../test/support/files';

const { replaceMock } = vi.hoisted(() => ({ replaceMock: vi.fn() }));

vi.mock('next/navigation', () => ({
  useRouter: () => ({
    push: vi.fn(),
    replace: replaceMock,
    refresh: vi.fn(),
  }),
  usePathname: () => '/ask',
}));

vi.mock('@/lib/api/events', async () => {
  const actual = await vi.importActual('@/lib/api/events');
  return {
    ...actual,
    fetchSourceViewer: vi.fn(),
    fetchOriginalDocument: vi.fn(),
    reportWrongSource: vi.fn(),
  };
});

Object.assign(navigator, {
  clipboard: {
    writeText: vi.fn().mockResolvedValue(undefined),
  },
});

const MOCK_CITATION = {
  document_id: 'doc-1',
  citation_id: 'cite-1',
  document_title: 'Test Document',
  document_version: 'v2',
  page_number: 3,
  table_id: 'table-1',
  category: 'Budget',
  period: '2025-Q1',
  document_status: 'final',
};

const ORIGINAL_RESPONSE = {
  status: 'available' as const,
  original_link: 'https://example.com/original.pdf',
  original_available: true as const,
  expires_at: '2026-12-22T20:00:00Z',
};

const MOCK_SOURCE_RESPONSE = v1Response({
  document_title: 'Test Document',
  document_version: 'v2',
  version_number: 2,
  page_number: 3,
  page_count: 12,
  category: 'Budget',
  period: '2025-Q1',
  document_status: 'final',
  newer_version_available: true,
  newer_version_id: 'v3',
  highlight: textHighlight(4, 9),
});

const MOCK_TABLE_RESPONSE = v1Response({
  blocks: [tableRefBlock('table-1', 0, 0)],
  tables: [v1Table()],
});

const MOCK_NOT_AVAILABLE_RESPONSE = { status: 'not_available' as const };

describe('SourceViewer', () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  const renderOpenViewer = (props: Partial<Parameters<typeof SourceViewer>[0]> = {}) =>
    render(
      <SourceViewer citation={MOCK_CITATION} isOpen={true} onClose={vi.fn()} {...props} />,
    );

  const waitForLoaded = () =>
    waitFor(() => {
      expect(screen.getByText('Test Document')).toBeInTheDocument();
    });

  const mockWindowOpen = (popup: Record<string, unknown> | null = {}) =>
    vi.spyOn(window, 'open').mockReturnValue(popup as unknown as Window);

  it('renders loading state initially', () => {
    vi.mocked(fetchSourceViewer).mockResolvedValue(MOCK_SOURCE_RESPONSE);

    renderOpenViewer();

    expect(screen.getByText('Loading source')).toBeInTheDocument();
  });

  it('renders v1 text content with highlight and metadata', async () => {
    vi.mocked(fetchSourceViewer).mockResolvedValue(MOCK_SOURCE_RESPONSE);

    renderOpenViewer();

    await waitForLoaded();

    expect(screen.getByText('Version 2')).toBeInTheDocument();
    expect(screen.getByText('Page 3 of 12')).toBeInTheDocument();
    expect(screen.getByText('Budget')).toBeInTheDocument();
    expect(screen.getByText('2025-Q1')).toBeInTheDocument();
    expect(screen.getByText('Final')).toBeInTheDocument();

    const mark = screen.getByText('quick');
    expect(mark.tagName).toBe('MARK');
  });

  it('shows sheet_name and version_number from the v1 response', async () => {
    vi.mocked(fetchSourceViewer).mockResolvedValue(
      v1Fixture('excel_budget_with_note'),
    );

    renderOpenViewer();

    await waitFor(() => {
      expect(screen.getAllByText('Budget FY26').length).toBeGreaterThanOrEqual(1);
    });
    expect(screen.getByText('Version 4')).toBeInTheDocument();
    expect(screen.getByText('Page 1 of 3')).toBeInTheDocument();
    expect(screen.getByText('Rows 1-2 of 4')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Open full document' })).toBeInTheDocument();
  });

  it('renders table content', async () => {
    vi.mocked(fetchSourceViewer).mockResolvedValue(MOCK_TABLE_RESPONSE);

    renderOpenViewer();

    await waitForLoaded();

    expect(screen.getByText('Column A')).toBeInTheDocument();
    expect(screen.getByText('Column B')).toBeInTheDocument();
    expect(screen.getByText('Row 1 Col A')).toBeInTheDocument();
    expect(screen.getByText('Row 1 Col B')).toBeInTheDocument();
  });

  it('shows newer version banner', async () => {
    vi.mocked(fetchSourceViewer).mockResolvedValue(MOCK_SOURCE_RESPONSE);
    const onNewerVersion = vi.fn();
    renderOpenViewer({ onNewerVersion });

    await waitFor(() => {
      expect(screen.getByText('A newer version of this document exists.')).toBeInTheDocument();
    });

    const newerVersionButton = screen.getByRole('button', { name: 'View newer version' });
    await userEvent.click(newerVersionButton);
    expect(onNewerVersion).toHaveBeenCalled();
  });

  it('retries loading when Try again is clicked', async () => {
    vi.mocked(fetchSourceViewer)
      .mockRejectedValueOnce(new Error('temporary failure'))
      .mockResolvedValueOnce(MOCK_SOURCE_RESPONSE);

    renderOpenViewer();

    await waitFor(() => {
      expect(screen.getByText('Source temporarily unavailable. Please try again.')).toBeInTheDocument();
    });

    await act(async () => {
      await userEvent.click(screen.getByRole('button', { name: 'Try again' }));
    });

    await waitForLoaded();
    expect(fetchSourceViewer).toHaveBeenCalledTimes(2);
  });

  it.each([
    ['busy', 429, 'We\u2019re busy right now. Please try again in a moment.'],
    ['unavailable', 503, 'Temporarily unavailable. Please try again.'],
  ] as const)('shows the 429/503 message for %s and really refetches on Try again', async (kind, status, message) => {
    vi.mocked(fetchSourceViewer)
      .mockRejectedValueOnce(new ApiSourceViewerError(kind))
      .mockResolvedValueOnce(MOCK_SOURCE_RESPONSE);

    renderOpenViewer();

    expect(status).toBeGreaterThanOrEqual(400);
    await waitFor(() => {
      expect(screen.getByText(message)).toBeInTheDocument();
    });

    await act(async () => {
      await userEvent.click(screen.getByRole('button', { name: 'Try again' }));
    });

    await waitForLoaded();
    expect(fetchSourceViewer).toHaveBeenCalledTimes(2);
  });

  it('shows not available message', async () => {
    vi.mocked(fetchSourceViewer).mockResolvedValue(MOCK_NOT_AVAILABLE_RESPONSE);

    renderOpenViewer();

    await waitFor(() => {
      expect(screen.getByText('This source is not available.')).toBeInTheDocument();
    });
  });

  it('shows session-expiry handling on expired source-viewer responses', async () => {
    vi.mocked(fetchSourceViewer).mockRejectedValue(new ApiSessionExpiredError());

    renderOpenViewer();

    await waitFor(() => {
      expect(replaceMock).toHaveBeenCalledWith('/sign-in?reason=expired');
    });
    expect(screen.getByText('Your session ended. Please sign in again.')).toBeInTheDocument();
    expect(screen.queryByText('Source temporarily unavailable. Please try again.')).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Try again' })).not.toBeInTheDocument();
  });

  it('closes on Escape key', async () => {
    vi.mocked(fetchSourceViewer).mockResolvedValue(MOCK_SOURCE_RESPONSE);
    const onClose = vi.fn();
    renderOpenViewer({ onClose });
    await waitForLoaded();

    await userEvent.keyboard('{Escape}');
    expect(onClose).toHaveBeenCalled();
  });

  it('renders a visible close icon button and closes on click', async () => {
    vi.mocked(fetchSourceViewer).mockResolvedValue(MOCK_SOURCE_RESPONSE);
    const onClose = vi.fn();
    renderOpenViewer({ onClose });
    await waitForLoaded();

    const closeButton = screen.getByRole('button', { name: 'Close' });
    const icon = closeButton.querySelector('svg');

    expect(icon).not.toBeNull();
    expect(icon).toHaveAttribute('aria-hidden', 'true');
    expect(icon?.getAttribute('width')).not.toBe('0');
    expect(icon?.getAttribute('height')).not.toBe('0');

    // Icon-only control must not inherit default text-button padding/size
    // classes that collapse the icon (issue #612), while keeping an adequate
    // touch target.
    expect(closeButton.className).toMatch(/\bmin-h-11\b/);
    expect(closeButton.className).toMatch(/\bmin-w-11\b/);
    expect(closeButton.className).toMatch(/\bp-0\b/);
    expect(closeButton.className).not.toMatch(/\bpx-4\b/);
    expect(closeButton.className).not.toMatch(/\btext-sm\b/);

    await userEvent.click(closeButton);
    expect(onClose).toHaveBeenCalledTimes(1);
  });

  it('keeps the close icon visible in loading, unavailable, and error states', async () => {
    vi.mocked(fetchSourceViewer).mockImplementation(() => new Promise<never>(() => {}));
    const { rerender } = renderOpenViewer();
    let closeButton = await screen.findByRole('button', { name: 'Close' });
    expect(closeButton.querySelector('svg')?.getAttribute('width')).not.toBe('0');

    vi.mocked(fetchSourceViewer).mockResolvedValue(MOCK_NOT_AVAILABLE_RESPONSE);
    rerender(<SourceViewer citation={{ ...MOCK_CITATION, citation_id: 'cite-na' }} isOpen={true} onClose={vi.fn()} />);
    closeButton = await screen.findByRole('button', { name: 'Close' });
    expect(closeButton.querySelector('svg')?.getAttribute('width')).not.toBe('0');
    await waitFor(() => {
      expect(screen.getByText('This source is not available.')).toBeInTheDocument();
    });
    expect(screen.getByRole('button', { name: 'Close' }).querySelector('svg')).not.toBeNull();

    vi.mocked(fetchSourceViewer).mockRejectedValue(new Error('temporary failure'));
    rerender(<SourceViewer citation={{ ...MOCK_CITATION, citation_id: 'cite-err' }} isOpen={true} onClose={vi.fn()} />);
    closeButton = await screen.findByRole('button', { name: 'Close' });
    expect(closeButton.querySelector('svg')?.getAttribute('width')).not.toBe('0');
    await waitFor(() => {
      expect(screen.getByText('Source temporarily unavailable. Please try again.')).toBeInTheDocument();
    });
    expect(screen.getByRole('button', { name: 'Close' }).querySelector('svg')).not.toBeNull();
  });

  it('navigates with J/K keys', async () => {
    vi.mocked(fetchSourceViewer).mockResolvedValue(MOCK_SOURCE_RESPONSE);
    const onNext = vi.fn();
    const onPrevious = vi.fn();

    renderOpenViewer({
      onNext,
      onPrevious,
      hasNext: true,
      hasPrevious: true,
      totalCitations: 3,
      currentCitationIndex: 1,
    });
    await waitForLoaded();

    await userEvent.keyboard('j');
    expect(onNext).toHaveBeenCalled();

    await userEvent.keyboard('k');
    expect(onPrevious).toHaveBeenCalled();
  });

  it('does not navigate with Arrow keys', async () => {
    vi.mocked(fetchSourceViewer).mockResolvedValue(MOCK_SOURCE_RESPONSE);
    const onNext = vi.fn();
    const onPrevious = vi.fn();

    renderOpenViewer({ onNext, onPrevious, hasNext: true, hasPrevious: true, totalCitations: 3, currentCitationIndex: 1 });
    await waitForLoaded();

    await userEvent.keyboard('{ArrowDown}');
    await userEvent.keyboard('{ArrowUp}');
    expect(onNext).not.toHaveBeenCalled();
    expect(onPrevious).not.toHaveBeenCalled();
  });

  it.each(['input', 'textarea', 'contenteditable'])(
    'does not navigate with J/K while typing in a %s',
    async (field) => {
      vi.mocked(fetchSourceViewer).mockResolvedValue(MOCK_SOURCE_RESPONSE);
      const onNext = vi.fn();
      const onPrevious = vi.fn();
      const onClose = vi.fn();

      render(
        <div>
          {field === 'contenteditable' ? (
            <div contentEditable role="textbox" aria-label="Notes" />
          ) : field === 'textarea' ? (
            <textarea aria-label="Notes" />
          ) : (
            <input aria-label="Notes" />
          )}
          <SourceViewer
            citation={MOCK_CITATION}
            isOpen={true}
            onClose={onClose}
            onNext={onNext}
            onPrevious={onPrevious}
            hasNext={true}
            hasPrevious={true}
            totalCitations={3}
            currentCitationIndex={1}
          />
        </div>,
      );

      await waitForLoaded();
      await userEvent.click(screen.getByRole('textbox', { name: 'Notes' }));
      await userEvent.keyboard('jk{Escape}');
      expect(onNext).not.toHaveBeenCalled();
      expect(onPrevious).not.toHaveBeenCalled();
      expect(onClose).not.toHaveBeenCalled();
    },
  );

  it('copies citation to clipboard', async () => {
    vi.mocked(fetchSourceViewer).mockResolvedValue(MOCK_SOURCE_RESPONSE);
    renderOpenViewer();
    await waitForLoaded();

    const copyButton = screen.getByRole('button', { name: 'Copy citation' });
    await userEvent.click(copyButton);
    expect(copyButton).toBeInTheDocument();
  });

  it('reports wrong source', async () => {
    vi.mocked(fetchSourceViewer).mockResolvedValue(MOCK_SOURCE_RESPONSE);
    vi.mocked(reportWrongSource).mockResolvedValue(undefined);
    renderOpenViewer();
    await waitForLoaded();

    await act(async () => {
      await userEvent.click(screen.getByRole('button', { name: 'Report wrong source' }));
    });

    await waitFor(() => {
      expect(reportWrongSource).toHaveBeenCalled();
    });
  });

  it('opens original document', async () => {
    const openSpy = mockWindowOpen({ location: { href: '' } });
    vi.mocked(fetchSourceViewer).mockResolvedValue(MOCK_SOURCE_RESPONSE);
    vi.mocked(fetchOriginalDocument).mockResolvedValue(ORIGINAL_RESPONSE);

    renderOpenViewer();
    await waitForLoaded();

    await userEvent.click(screen.getByRole('button', { name: 'Open full document' }));

    expect(fetchOriginalDocument).toHaveBeenCalled();
    expect(openSpy).toHaveBeenCalledWith('', '_blank');
    openSpy.mockRestore();
  });

  it('shows session-expiry message when original-document opening fails with expired session', async () => {
    const openSpy = mockWindowOpen({ close: vi.fn(), location: { href: '' } });
    vi.mocked(fetchSourceViewer).mockResolvedValue(MOCK_SOURCE_RESPONSE);
    vi.mocked(fetchOriginalDocument).mockRejectedValue(new ApiSessionExpiredError());

    renderOpenViewer();
    await waitForLoaded();

    await userEvent.click(screen.getByRole('button', { name: 'Open full document' }));

    await waitFor(() => {
      expect(replaceMock).toHaveBeenCalledWith('/sign-in?reason=expired');
    });
    expect(screen.getByText('Your session ended. Please sign in again.')).toBeInTheDocument();
    expect(screen.queryByText('Source temporarily unavailable. Please try again.')).not.toBeInTheDocument();
    expect(fetchOriginalDocument).toHaveBeenCalledTimes(1);
    openSpy.mockRestore();
  });

  it.each([
    ['busy', messages.results.busy],
    ['unavailable', messages.results.temporarilyUnavailable],
  ] as const)('shows the %s message when original-document opening fails with that status', async (kind, message) => {
    const close = vi.fn();
    const openSpy = mockWindowOpen({ close, location: { href: '' } });
    vi.mocked(fetchSourceViewer).mockResolvedValue(MOCK_SOURCE_RESPONSE);
    vi.mocked(fetchOriginalDocument).mockRejectedValue(new ApiSourceViewerError(kind));

    renderOpenViewer();
    await waitForLoaded();

    await userEvent.click(screen.getByRole('button', { name: 'Open full document' }));

    await waitFor(() => {
      expect(screen.getByText(message)).toBeInTheDocument();
    });
    expect(close).toHaveBeenCalled();
    expect(fetchOriginalDocument).toHaveBeenCalledTimes(1);
    openSpy.mockRestore();
  });

  it('renders nothing when isOpen is false', () => {
    vi.mocked(fetchSourceViewer).mockResolvedValue(MOCK_SOURCE_RESPONSE);

    const { queryByText } = render(
      <SourceViewer citation={MOCK_CITATION} isOpen={false} onClose={vi.fn()} />,
    );

    expect(queryByText('Test Document')).not.toBeInTheDocument();
    expect(queryByText('Loading source')).not.toBeInTheDocument();
  });

  it('shows needs review badge when applicable', async () => {
    vi.mocked(fetchSourceViewer).mockResolvedValue(
      v1Response({ needs_review: true }),
    );

    renderOpenViewer();

    await waitFor(() => {
      expect(screen.getByText("Needs review. Some numbers couldn\u2019t be read with confidence.")).toBeInTheDocument();
    });
  });

  it.each([
    ['currency_missing', 'Needs review. The currency is not specified in this table.'],
    ['units_missing', 'Needs review. The units or scale are not specified in this table.'],
    ['low_confidence', 'Needs review. Some numbers couldn\u2019t be read with confidence.'],
    ['table_ambiguous', 'Needs review. This table layout could not be interpreted confidently.'],
  ])('shows the reason-specific review banner for %s', async (reason, expected) => {
    vi.mocked(fetchSourceViewer).mockResolvedValue(
      v1Response({
        needs_review: true,
        needs_review_reason: reason as SourceViewerResponse['needs_review_reason'],
      }),
    );

    renderOpenViewer();

    await waitFor(() => {
      expect(screen.getByText(expected)).toBeInTheDocument();
    });
    if (reason === 'currency_missing' || reason === 'units_missing') {
      expect(screen.queryByText(/couldn't be read with confidence/)).not.toBeInTheDocument();
    }
  });

  it('renders the table title from the v1 response without hiding it', async () => {
    vi.mocked(fetchSourceViewer).mockResolvedValue(
      v1Response({
        blocks: [tableRefBlock('table-1', 0, 0)],
        tables: [v1Table({ title: '2. Pricing', sheet_name: null })],
      }),
    );

    renderOpenViewer();

    await waitFor(() => {
      expect(screen.getByText('2. Pricing')).toBeInTheDocument();
    });
  });

  it('matches the prototype layout: bottom sheet on mobile, floating 901–1180px, in-flow above 1180px', () => {
    vi.mocked(fetchSourceViewer).mockResolvedValue(MOCK_SOURCE_RESPONSE);
    const { container } = renderOpenViewer();

    const panel = screen.getByTestId('shared-source-viewer');
    expect(panel).toHaveClass('panel', 'open');
    expect(panel.className).not.toContain('/*');
    expect(panel.className).not.toContain('fixed');
    expect(container.querySelectorAll('div[aria-hidden="true"]')).toHaveLength(1);
    expect(container.querySelector('div[aria-hidden="true"]')).toHaveClass('pscrim', 'on');

    const css = readFileSync(join(findRepoRoot(), 'web', 'src', 'app', 'globals.css'), 'utf8');
    expect(css).toMatch(/\.panel\.open\s*\{[^}]*width:\s*480px/);
    expect(css).toMatch(/@media\s*\(max-width:\s*900px\)\s*\{[\s\S]*?\.panel\.open\s*\{[^}]*position:\s*fixed/);
    expect(css).toMatch(/@media\s*\(min-width:\s*901px\)\s*and\s*\(max-width:\s*1180px\)\s*\{[\s\S]*?\.panel\.open\s*\{[^}]*position:\s*fixed/);
    expect(css).toMatch(/@media\s*\(min-width:\s*901px\)\s*\{\s*\.pscrim,\s*\.pscrim\.on\s*\{\s*display:\s*none/);
  });

  it('scrolls to a highlighted text mark when one is rendered', async () => {
    const scrollIntoView = vi.fn();
    Object.defineProperty(Element.prototype, 'scrollIntoView', {
      value: scrollIntoView,
      configurable: true,
      writable: true,
    });
    vi.mocked(fetchSourceViewer).mockResolvedValue(MOCK_SOURCE_RESPONSE);

    renderOpenViewer();
    await waitForLoaded();
    await waitFor(() => {
      expect(scrollIntoView).toHaveBeenCalledWith({ behavior: 'smooth', block: 'center' });
    });
    expect(scrollIntoView.mock.instances[0]).toBe(screen.getByText('quick'));
  });

  it('scrolls to a highlighted table row when no text mark is rendered', async () => {
    const scrollIntoView = vi.fn();
    Object.defineProperty(Element.prototype, 'scrollIntoView', {
      value: scrollIntoView,
      configurable: true,
      writable: true,
    });
    const table = v1Table({
      headers: ['Description', 'Amount'],
      rows: [['Steel sheets', '45,000.00'], ['Total', '70,500.00']],
      column_types: ['text', 'currency'],
    });
    vi.mocked(fetchSourceViewer).mockResolvedValue(
      v1Response({
        blocks: [tableRefBlock(table.table_id, 0, 0)],
        tables: [table],
        highlight: tableHighlight({ region: 'row', row_index: 0, col_index: null }),
      }),
    );

    renderOpenViewer();

    await waitFor(() => {
      expect(screen.getByText('Steel sheets')).toBeInTheDocument();
    });
    await waitFor(() => {
      expect(scrollIntoView).toHaveBeenCalledWith({ behavior: 'smooth', block: 'center' });
    });
    expect(scrollIntoView.mock.instances[0]).toBe(screen.getByText('Steel sheets').closest('tr'));
  });

  it('supports an inline layout without fixed positioning or overlays', () => {
    vi.mocked(fetchSourceViewer).mockResolvedValue(MOCK_SOURCE_RESPONSE);

    const { container } = render(
      <SourceViewer
        citation={MOCK_CITATION}
        isOpen={true}
        onClose={vi.fn()}
        layout="inline"
        className="panel open"
      />,
    );

    const panel = screen.getByTestId('shared-source-viewer');
    expect(panel).toHaveClass('panel', 'open');
    expect(panel.className).not.toContain('fixed');
    expect(panel.className).not.toContain('lg:');
    expect(container.querySelectorAll('div[aria-hidden="true"]')).toHaveLength(0);
  });

  it('shows Draft or Final only and never shows raw internal status values', async () => {
    vi.mocked(fetchSourceViewer).mockResolvedValue(
      v1Response({ document_status: null }),
    );

    renderOpenViewer({ citation: { ...MOCK_CITATION, document_status: 'committed' } });
    await waitForLoaded();

    expect(screen.queryByText('available')).not.toBeInTheDocument();
    expect(screen.queryByText('Available')).not.toBeInTheDocument();
    expect(screen.queryByText('committed')).not.toBeInTheDocument();
  });

  it('shows Draft status when document is draft', async () => {
    vi.mocked(fetchSourceViewer).mockResolvedValue(
      v1Response({ document_status: 'draft' }),
    );

    renderOpenViewer({ citation: { ...MOCK_CITATION, document_status: 'draft' } });

    await waitFor(() => {
      expect(screen.getByText('Draft')).toBeInTheDocument();
    });
  });

  it('opens original document in a window before fetch resolves (Safari-safe)', async () => {
    const openSpy = mockWindowOpen({ location: { href: '' } });
    let resolveOriginal!: (value: typeof ORIGINAL_RESPONSE) => void;
    vi.mocked(fetchSourceViewer).mockResolvedValue(MOCK_SOURCE_RESPONSE);
    vi.mocked(fetchOriginalDocument).mockReturnValue(
      new Promise((resolve) => {
        resolveOriginal = resolve;
      }),
    );

    renderOpenViewer();
    await waitForLoaded();

    await userEvent.click(screen.getByRole('button', { name: 'Open full document' }));

    expect(openSpy).toHaveBeenCalledWith('', '_blank');
    expect(fetchOriginalDocument).toHaveBeenCalled();

    const popup = openSpy.mock.results[0]?.value as { location: { href: string } };
    expect(popup.location.href).toBe('');

    await act(async () => {
      resolveOriginal(ORIGINAL_RESPONSE);
    });

    expect(popup.location.href).toBe('https://example.com/original.pdf');
    openSpy.mockRestore();
  });

  it('does not refetch when the citation object changes but ids stay the same', async () => {
    vi.mocked(fetchSourceViewer).mockResolvedValue(MOCK_SOURCE_RESPONSE);

    const { rerender } = renderOpenViewer({ citation: { ...MOCK_CITATION } });
    await waitForLoaded();
    expect(fetchSourceViewer).toHaveBeenCalledTimes(1);

    rerender(
      <SourceViewer
        citation={{ ...MOCK_CITATION, document_title: 'Different Title' }}
        isOpen={true}
        onClose={vi.fn()}
      />,
    );

    expect(fetchSourceViewer).toHaveBeenCalledTimes(1);
  });

  it('refetches when the active citation id changes', async () => {
    vi.mocked(fetchSourceViewer).mockResolvedValue(MOCK_SOURCE_RESPONSE);

    const { rerender } = renderOpenViewer();
    await waitForLoaded();

    rerender(
      <SourceViewer
        citation={{ ...MOCK_CITATION, citation_id: 'cite-2' }}
        isOpen={true}
        onClose={vi.fn()}
      />,
    );

    await waitFor(() => {
      expect(fetchSourceViewer).toHaveBeenCalledTimes(2);
    });
    expect(fetchSourceViewer).toHaveBeenLastCalledWith(
      expect.objectContaining({ document_id: 'doc-1', citation_id: 'cite-2' }),
      expect.objectContaining({ signal: expect.any(AbortSignal) }),
    );
  });

  it('ignores a slow response from a previous citation after switching', async () => {
    let resolveOld!: (value: typeof MOCK_SOURCE_RESPONSE) => void;
    const oldPromise = new Promise<typeof MOCK_SOURCE_RESPONSE>((resolve) => {
      resolveOld = resolve;
    });
    vi.mocked(fetchSourceViewer)
      .mockImplementationOnce(() => oldPromise)
      .mockResolvedValueOnce(v1Response({ document_title: 'New Document' }));

    const { rerender } = renderOpenViewer();
    rerender(
      <SourceViewer
        citation={{ ...MOCK_CITATION, citation_id: 'cite-2' }}
        isOpen={true}
        onClose={vi.fn()}
      />,
    );

    await waitFor(() => {
      expect(screen.getByText('New Document')).toBeInTheDocument();
    });

    await act(async () => {
      resolveOld(MOCK_SOURCE_RESPONSE);
    });

    expect(screen.queryByText('Test Document')).not.toBeInTheDocument();
    expect(screen.getByText('New Document')).toBeInTheDocument();
  });

  it('closes the popup and shows an error notice if opening the original document fails', async () => {
    const close = vi.fn();
    const openSpy = mockWindowOpen({ close, location: { href: '' } });
    vi.mocked(fetchSourceViewer).mockResolvedValue(MOCK_SOURCE_RESPONSE);
    vi.mocked(fetchOriginalDocument).mockRejectedValue(new Error('network error'));

    renderOpenViewer();
    await waitForLoaded();

    await userEvent.click(screen.getByRole('button', { name: 'Open full document' }));

    await waitFor(() => {
      expect(close).toHaveBeenCalled();
      expect(screen.getByText('Source temporarily unavailable. Please try again.')).toBeInTheDocument();
    });
    openSpy.mockRestore();
  });

  it('shows an error notice when the original-document popup is blocked', async () => {
    const openSpy = mockWindowOpen(null);
    vi.mocked(fetchSourceViewer).mockResolvedValue(MOCK_SOURCE_RESPONSE);

    renderOpenViewer();
    await waitForLoaded();

    await userEvent.click(screen.getByRole('button', { name: 'Open full document' }));

    await waitFor(() => {
      expect(screen.getByText('Source temporarily unavailable. Please try again.')).toBeInTheDocument();
    });
    openSpy.mockRestore();
  });
});
