import { render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { SourceViewer } from '@/components/ui/source-viewer';
import { fetchSourceViewer } from '@/lib/api/events';
import { v1Response, v1Table, tableRefBlock } from '../support/source-viewer';

import { expectNoSeriousViolations } from './harness';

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
    fetchSourceViewer: vi.fn(),
    fetchOriginalDocument: vi.fn(),
    reportWrongSource: vi.fn(),
  };
});

const CITATION = {
  document_id: 'doc-1',
  citation_id: 'cite-1',
  document_title: 'Test Document',
  document_version: 'v2',
  category: 'Budget',
  period: '2025-Q1',
  document_status: 'final',
};

/** `vitest-axe` over the source viewer's open states (spec §5.5). */
describe('source viewer accessibility (vitest-axe)', () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it('open viewer with notices, close button and table has no serious violations', async () => {
    vi.mocked(fetchSourceViewer).mockResolvedValue(
      v1Response({
        needs_review: true,
        newer_version_available: true,
        newer_version_id: 'v3',
        blocks: [tableRefBlock('table-1', 0, 0)],
        tables: [v1Table()],
      }),
    );

    const { container } = render(
      <SourceViewer
        citation={CITATION}
        isOpen={true}
        onClose={vi.fn()}
        onNewerVersion={vi.fn()}
        citations={[CITATION, { ...CITATION, citation_id: 'cite-2' }]}
      />,
    );

    await waitFor(() => {
      expect(screen.getByText("Needs review. Some numbers couldn\u2019t be read with confidence.")).toBeInTheDocument();
    });

    expect(screen.getByRole('button', { name: 'Close' })).toHaveClass('shrink-0');
    await expectNoSeriousViolations(container);
  });
});
