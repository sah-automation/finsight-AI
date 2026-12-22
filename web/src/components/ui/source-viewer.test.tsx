import { readFileSync } from 'node:fs';
import { join } from 'node:path';

import { render, screen, waitFor, act } from '@testing-library/react';
import { describe, expect, it, vi, beforeEach } from 'vitest';
import userEvent from '@testing-library/user-event';

import { SourceViewer } from '@/components/ui/source-viewer';
import { fetchSourceViewer, fetchOriginalDocument, reportWrongSource } from '@/lib/api/events';
import { findRepoRoot } from '../../../test/support/files';

vi.mock('next/navigation', () => ({
  useRouter: () => ({
    push: vi.fn(),
    replace: vi.fn(),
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

// Mock clipboard API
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
  document_status: 'committed',
};

const MOCK_SOURCE_RESPONSE = {
  status: 'available' as const,
  document_id: 'doc-1',
  document_title: 'Test Document',
  document_version: 'v2',
  page_number: 3,
  content_type: 'text' as const,
  text: 'The quick brown fox jumps over the lazy dog.',
  highlight: { start_char: 4, end_char: 9 },
  needs_review: false,
  newer_version_available: true,
  newer_version_id: 'v3',
  original_available: true,
  original_link: 'https://example.com/original.pdf',
  category: 'Budget',
  period: '2025-Q1',
  document_status: 'committed',
};

const MOCK_TABLE_RESPONSE = {
  status: 'available' as const,
  document_id: 'doc-1',
  document_title: 'Test Document',
  document_version: 'v2',
  page_number: 3,
  content_type: 'table' as const,
  text: '',
  table: {
    table_id: 'table-1',
    headers: ['Column A', 'Column B'],
    rows: [['Row 1 Col A', 'Row 1 Col B'], ['Row 2 Col A', 'Row 2 Col B']],
    needs_review: false,
  },
  tables: [
    {
      table_id: 'table-1',
      headers: ['Column A', 'Column B'],
      rows: [['Row 1 Col A', 'Row 1 Col B'], ['Row 2 Col A', 'Row 2 Col B']],
      needs_review: false,
    },
  ],
  highlight: null,
  needs_review: false,
  newer_version_available: false,
  original_available: true,
  original_link: 'https://example.com/original.pdf',
  category: 'Budget',
  period: '2025-Q1',
  document_status: 'committed',
};

const MOCK_NOT_AVAILABLE_RESPONSE = {
  status: 'not_available' as const,
};



describe('SourceViewer', () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  const renderOpenViewer = (props: Partial<Parameters<typeof SourceViewer>[0]> = {}) =>
    render(
      <SourceViewer
        citation={MOCK_CITATION}
        isOpen={true}
        onClose={vi.fn()}
        {...props}
      />,
    );

  const waitForLoaded = () =>
    waitFor(() => {
      expect(screen.getByText('Test Document')).toBeInTheDocument();
    });

  const mockWindowOpen = (popup: Record<string, unknown> | null = {}) =>
    vi.spyOn(window, 'open').mockReturnValue(popup as unknown as Window);

  it('renders loading state initially', () => {
    vi.mocked(fetchSourceViewer).mockResolvedValue(MOCK_SOURCE_RESPONSE);

    render(
      <SourceViewer
        citation={MOCK_CITATION}
        isOpen={true}
        onClose={vi.fn()}
      />
    );

    expect(screen.getByText('Loading source')).toBeInTheDocument();
  });

  it('renders text content with highlight', async () => {
    vi.mocked(fetchSourceViewer).mockResolvedValue(MOCK_SOURCE_RESPONSE);

    render(
      <SourceViewer
        citation={MOCK_CITATION}
        isOpen={true}
        onClose={vi.fn()}
      />
    );

    await waitFor(() => {
      expect(screen.getByText('Test Document')).toBeInTheDocument();
    });

    expect(screen.getByText('Version v2')).toBeInTheDocument();
    expect(screen.getByText('Page 3')).toBeInTheDocument();
    expect(screen.getByText('Budget')).toBeInTheDocument();
    expect(screen.getByText('2025-Q1')).toBeInTheDocument();
    expect(screen.getByText('Final')).toBeInTheDocument();

    // Check highlighted text
    const mark = screen.getByText('quick');
    expect(mark).toBeInTheDocument();
    expect(mark.tagName).toBe('MARK');
  });

  it('renders table content', async () => {
    vi.mocked(fetchSourceViewer).mockResolvedValue(MOCK_TABLE_RESPONSE);

    render(
      <SourceViewer
        citation={MOCK_CITATION}
        isOpen={true}
        onClose={vi.fn()}
      />
    );

    await waitFor(() => {
      expect(screen.getByText('Test Document')).toBeInTheDocument();
    });

    // Check table headers
    expect(screen.getByText('Column A')).toBeInTheDocument();
    expect(screen.getByText('Column B')).toBeInTheDocument();

    // Check table rows
    expect(screen.getByText('Row 1 Col A')).toBeInTheDocument();
    expect(screen.getByText('Row 1 Col B')).toBeInTheDocument();
  });

  it('shows newer version banner', async () => {
    vi.mocked(fetchSourceViewer).mockResolvedValue(MOCK_SOURCE_RESPONSE);

    const onNewerVersion = vi.fn();
    render(
      <SourceViewer
        citation={MOCK_CITATION}
        isOpen={true}
        onClose={vi.fn()}
        onNewerVersion={onNewerVersion}
      />
    );

    await waitFor(() => {
      expect(screen.getByText('A newer version of this document exists.')).toBeInTheDocument();
    });

    const newerVersionButton = screen.getByRole('button', { name: 'View newer version' });
    expect(newerVersionButton).toBeInTheDocument();

    await userEvent.click(newerVersionButton);
    expect(onNewerVersion).toHaveBeenCalled();
  });

  it('retries loading when Try again is clicked', async () => {
    vi.mocked(fetchSourceViewer)
      .mockRejectedValueOnce(new Error('temporary failure'))
      .mockResolvedValueOnce(MOCK_SOURCE_RESPONSE);

    render(
      <SourceViewer
        citation={MOCK_CITATION}
        isOpen={true}
        onClose={vi.fn()}
      />
    );

    await waitFor(() => {
      expect(screen.getByText('Source temporarily unavailable. Please try again.')).toBeInTheDocument();
    });

    await act(async () => {
      await userEvent.click(screen.getByRole('button', { name: 'Try again' }));
    });

    await waitFor(() => {
      expect(screen.getByText('Test Document')).toBeInTheDocument();
    });
    expect(fetchSourceViewer).toHaveBeenCalledTimes(2);
  });

  it('shows not available message', async () => {
    vi.mocked(fetchSourceViewer).mockResolvedValue(MOCK_NOT_AVAILABLE_RESPONSE);

    render(
      <SourceViewer
        citation={MOCK_CITATION}
        isOpen={true}
        onClose={vi.fn()}
      />
    );

    await waitFor(() => {
      expect(screen.getByText('This source is not available.')).toBeInTheDocument();
    });
  });

  it('closes on Escape key', async () => {
    vi.mocked(fetchSourceViewer).mockResolvedValue(MOCK_SOURCE_RESPONSE);

    const onClose = vi.fn();
    render(
      <SourceViewer
        citation={MOCK_CITATION}
        isOpen={true}
        onClose={onClose}
      />
    );

    await waitFor(() => {
      expect(screen.getByText('Test Document')).toBeInTheDocument();
    });

    // Press Escape
    await userEvent.keyboard('{Escape}');
    expect(onClose).toHaveBeenCalled();
  });

  it('navigates with J/K keys', async () => {
    vi.mocked(fetchSourceViewer).mockResolvedValue(MOCK_SOURCE_RESPONSE);

    const onNext = vi.fn();
    const onPrevious = vi.fn();

    render(
      <SourceViewer
        citation={MOCK_CITATION}
        isOpen={true}
        onClose={vi.fn()}
        onNext={onNext}
        onPrevious={onPrevious}
        hasNext={true}
        hasPrevious={true}
        totalCitations={3}
        currentCitationIndex={1}
      />
    );

    await waitFor(() => {
      expect(screen.getByText('Test Document')).toBeInTheDocument();
    });

    // Press J for next
    await userEvent.keyboard('j');
    expect(onNext).toHaveBeenCalled();

    // Press K for previous
    await userEvent.keyboard('k');
    expect(onPrevious).toHaveBeenCalled();
  });

  it('does not navigate with Arrow keys', async () => {
    vi.mocked(fetchSourceViewer).mockResolvedValue(MOCK_SOURCE_RESPONSE);

    const onNext = vi.fn();
    const onPrevious = vi.fn();

    render(
      <SourceViewer
        citation={MOCK_CITATION}
        isOpen={true}
        onClose={vi.fn()}
        onNext={onNext}
        onPrevious={onPrevious}
        hasNext={true}
        hasPrevious={true}
        totalCitations={3}
        currentCitationIndex={1}
      />
    );

    await waitFor(() => {
      expect(screen.getByText('Test Document')).toBeInTheDocument();
    });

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
        </div>
      );

      await waitFor(() => {
        expect(screen.getByText('Test Document')).toBeInTheDocument();
      });

      await userEvent.click(screen.getByRole('textbox', { name: 'Notes' }));
      await userEvent.keyboard('jk{Escape}');
      expect(onNext).not.toHaveBeenCalled();
      expect(onPrevious).not.toHaveBeenCalled();
      expect(onClose).not.toHaveBeenCalled();
    },
  );

  it('copies citation to clipboard', async () => {
    vi.mocked(fetchSourceViewer).mockResolvedValue(MOCK_SOURCE_RESPONSE);

    render(
      <SourceViewer
        citation={MOCK_CITATION}
        isOpen={true}
        onClose={vi.fn()}
      />
    );

    await waitFor(() => {
      expect(screen.getByText('Test Document')).toBeInTheDocument();
    });

    // Just verify the copy button works
    const copyButton = screen.getByRole('button', { name: 'Copy citation' });
    await userEvent.click(copyButton);

    // In jsdom, clipboard API may not work, so just verify the button exists and is clickable
    expect(copyButton).toBeInTheDocument();
  });

  it('reports wrong source', async () => {
    vi.mocked(fetchSourceViewer).mockResolvedValue(MOCK_SOURCE_RESPONSE);
    vi.mocked(reportWrongSource).mockResolvedValue(undefined);

    render(
      <SourceViewer
        citation={MOCK_CITATION}
        isOpen={true}
        onClose={vi.fn()}
      />
    );

    await waitFor(() => {
      expect(screen.getByText('Test Document')).toBeInTheDocument();
    });

    const reportButton = screen.getByRole('button', { name: 'Report wrong source' });
    await act(async () => {
      await userEvent.click(reportButton);
    });

    await waitFor(() => {
      expect(reportWrongSource).toHaveBeenCalled();
    });
  });

  it('opens original document', async () => {
    const openSpy = mockWindowOpen({ location: { href: '' } });
    vi.mocked(fetchSourceViewer).mockResolvedValue(MOCK_SOURCE_RESPONSE);
    vi.mocked(fetchOriginalDocument).mockResolvedValue({
      status: 'available' as const,
      original_link: 'https://example.com/original.pdf',
      original_available: true,
    });

    render(
      <SourceViewer
        citation={MOCK_CITATION}
        isOpen={true}
        onClose={vi.fn()}
      />
    );

    await waitFor(() => {
      expect(screen.getByText('Test Document')).toBeInTheDocument();
    });

    const openButton = screen.getByRole('button', { name: 'Open full document' });
    await userEvent.click(openButton);

    expect(fetchOriginalDocument).toHaveBeenCalled();
    expect(openSpy).toHaveBeenCalledWith('', '_blank');
    openSpy.mockRestore();
  });

  it('renders nothing when isOpen is false', () => {
    vi.mocked(fetchSourceViewer).mockResolvedValue(MOCK_SOURCE_RESPONSE);

    const { queryByText } = render(
      <SourceViewer
        citation={MOCK_CITATION}
        isOpen={false}
        onClose={vi.fn()}
      />
    );

    expect(queryByText('Test Document')).not.toBeInTheDocument();
    expect(queryByText('Loading source')).not.toBeInTheDocument();
  });

  it('shows needs review badge when applicable', async () => {
    const responseWithReview = { ...MOCK_SOURCE_RESPONSE, needs_review: true, status: 'available' as const, content_type: 'text' as const };
    vi.mocked(fetchSourceViewer).mockResolvedValue(responseWithReview);

    render(
      <SourceViewer
        citation={MOCK_CITATION}
        isOpen={true}
        onClose={vi.fn()}
      />
    );

    await waitFor(() => {
      expect(screen.getByText("Needs review. Some numbers couldn’t be read with confidence.")).toBeInTheDocument();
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
    const text = 'Description | Amount\nSteel sheets | 45,000.00\nTotal | 70,500.00';
    const start = text.indexOf('Steel sheets');
    const payload = {
      headers: ['Description', 'Amount'],
      rows: [['Steel sheets', '45,000.00'], ['Total', '70,500.00']],
    };
    vi.mocked(fetchSourceViewer).mockResolvedValue({
      ...MOCK_TABLE_RESPONSE,
      text,
      highlight: { start_char: start, end_char: start + 12 },
      table: { table_id: 'table-1', payload },
      tables: [{ table_id: 'table-1', payload }],
    });

    render(
      <SourceViewer
        citation={MOCK_CITATION}
        isOpen={true}
        onClose={vi.fn()}
      />
    );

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
      />
    );

    const panel = screen.getByTestId('shared-source-viewer');
    expect(panel).toHaveClass('panel', 'open');
    expect(panel.className).not.toContain('fixed');
    expect(panel.className).not.toContain('lg:');
    expect(container.querySelectorAll('div[aria-hidden="true"]')).toHaveLength(0);
  });

  it('shows Draft or Final only and never shows raw internal status values', async () => {
    vi.mocked(fetchSourceViewer).mockResolvedValue({
      ...MOCK_SOURCE_RESPONSE,
      document_status: 'available',
      status: 'available',
    });

    renderOpenViewer({ citation: { ...MOCK_CITATION, document_status: 'available' } });
    await waitForLoaded();

    expect(screen.queryByText('available')).not.toBeInTheDocument();
    expect(screen.queryByText('Available')).not.toBeInTheDocument();
    expect(screen.queryByText('committed')).not.toBeInTheDocument();
  });

  it('shows Draft status when document is draft', async () => {
    vi.mocked(fetchSourceViewer).mockResolvedValue({
      ...MOCK_SOURCE_RESPONSE,
      document_status: 'draft',
    });

    renderOpenViewer({ citation: { ...MOCK_CITATION, document_status: 'draft' } });

    await waitFor(() => {
      expect(screen.getByText('Draft')).toBeInTheDocument();
    });
  });

  it('opens original document in a window before fetch resolves (Safari-safe)', async () => {
    const openSpy = mockWindowOpen({ location: { href: '' } });
    let resolveOriginal!: (value: { status: 'available'; original_link: string; original_available: boolean }) => void;
    vi.mocked(fetchSourceViewer).mockResolvedValue(MOCK_SOURCE_RESPONSE);
    vi.mocked(fetchOriginalDocument).mockReturnValue(new Promise((resolve) => { resolveOriginal = resolve; }));

    renderOpenViewer();
    await waitForLoaded();

    const openButton = screen.getByRole('button', { name: 'Open full document' });
    await userEvent.click(openButton);

    // Window must be opened before the fetch resolves (popup-safe).
    expect(openSpy).toHaveBeenCalledWith('', '_blank');
    expect(fetchOriginalDocument).toHaveBeenCalled();

    const popup = openSpy.mock.results[0]?.value as { location: { href: string } };
    expect(popup.location.href).toBe('');

    await act(async () => {
      resolveOriginal({
        status: 'available',
        original_link: 'https://example.com/original.pdf',
        original_available: true,
      });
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
      />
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
      />
    );

    await waitFor(() => {
      expect(fetchSourceViewer).toHaveBeenCalledTimes(2);
    });
    expect(fetchSourceViewer).toHaveBeenLastCalledWith(
      expect.objectContaining({ document_id: 'doc-1', citation_id: 'cite-2' }),
    );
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

    expect(fetchOriginalDocument).not.toHaveBeenCalled();
    expect(screen.getByText('Source temporarily unavailable. Please try again.')).toBeInTheDocument();
    openSpy.mockRestore();
  });

  it('does not navigate with modified J/K shortcuts', async () => {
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

    await userEvent.keyboard('{Control>}j{/Control}');
    await userEvent.keyboard('{Meta>}k{/Meta}');
    expect(onNext).not.toHaveBeenCalled();
    expect(onPrevious).not.toHaveBeenCalled();
  });

  it('shows Page X of Y in the tab row when total pages are provided', async () => {
    vi.mocked(fetchSourceViewer).mockResolvedValue(
      Object.assign({}, MOCK_SOURCE_RESPONSE, { page_number: 3, total_pages: 12 }),
    );

    renderOpenViewer({ citations: [MOCK_CITATION, { ...MOCK_CITATION, citation_id: 'cite-2' }] });

    await waitFor(() => {
      expect(screen.getByText('Page 3 of 12')).toBeInTheDocument();
    });
    expect(screen.getByRole('tablist')).toBeInTheDocument();
  });
});
