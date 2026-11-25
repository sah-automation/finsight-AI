import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { describe, expect, it, vi, beforeEach } from 'vitest';

import DocumentsLibrary from './documents-library';

vi.mock('next/navigation', () => ({
  useRouter: () => ({
    push: pushMock,
    replace: vi.fn(),
    refresh: vi.fn(),
  }),
  usePathname: () => '/documents',
}));

const USER = {
  company_id: 'company-1',
  company_name: 'Acme',
  company_display_name: 'Acme',
  user_id: 'user-1',
  role: 'audit_compliance',
  role_id: 'audit_compliance',
  role_name: 'Audit & Compliance',
  permissions: ['read'],
  permission_actions: ['read'],
  actions: ['read'],
  role_actions: [],
  category_permissions: {},
};

const { pushMock } = vi.hoisted(() => ({ pushMock: vi.fn() }));

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

describe('DocumentsLibrary', () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it('shows loading then empty state', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn().mockImplementation(() => jsonResponse({ documents: [] })),
    );
    render(<DocumentsLibrary user={USER as never} permissions={['read']} />);
    expect(screen.getByText('Loading documents')).toBeInTheDocument();
    await waitFor(() => expect(screen.getByText('No documents yet')).toBeInTheDocument());
  });

  it('renders documents and details', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn().mockImplementation(() =>
        jsonResponse({
          documents: [
            {
              id: 'doc-1',
              filename: 'Budget.xlsx',
              category: 'Budget',
              period: '2025-FY',
              status: 'committed',
              state: 'ready',
              page_count: 4,
              updated_at: '2026-01-01T00:00:00Z',
              uploaded_by: 'alice',
            },
          ],
        }),
      ),
    );
    render(<DocumentsLibrary user={USER as never} permissions={['read', 'delete']} />);
    await waitFor(() => expect(screen.getByText('Budget.xlsx')).toBeInTheDocument());
    expect(screen.getByText('Ready', { selector: 'span' })).toBeInTheDocument();
    expect(screen.getByText('v1')).toBeInTheDocument();
    expect(screen.getByText('1 document')).toBeInTheDocument();
  });

  it('shows error state on failed fetch', async () => {
    vi.stubGlobal('fetch', vi.fn().mockImplementation(() => jsonResponse({}, 500)));
    render(<DocumentsLibrary user={USER as never} permissions={['read']} />);
    await waitFor(() =>
      expect(screen.getByText('Documents are temporarily unavailable. Please try again.')).toBeInTheDocument(),
    );
  });

  it('audit users do not see delete controls', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn().mockImplementation(() =>
        jsonResponse({
          documents: [
            {
              id: 'doc-1',
              filename: 'Budget.xlsx',
              category: 'Budget',
              period: '2025-FY',
              status: 'committed',
              state: 'ready',
            },
          ],
        }),
      ),
    );
    render(<DocumentsLibrary user={USER as never} permissions={['read']} />);
    await waitFor(() => expect(screen.getByText('Budget.xlsx')).toBeInTheDocument());
    expect(screen.queryByRole('button', { name: 'Delete' })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Upload document' })).not.toBeInTheDocument();
  });
});

const BIN_DOCUMENT = {
  id: 'bin-1',
  filename: 'Old forecast.xlsx',
  category: 'Budget',
  period: 'Q2 2026',
  status: 'Final',
  version: 1,
  state: 'ready',
  deleted_at: '2026-11-01T00:00:00Z',
  deleted_by: 'Meera Shah',
  since: 2,
  updated_at: '2026-06-01T00:00:00Z',
};

const MANY_DOCUMENTS = Array.from({ length: 9 }, (_, index) => ({
  id: `doc-${index + 1}`,
  filename: `File ${index + 1}.xlsx`,
  category: 'Budget',
  period: '2025-FY',
  status: 'Final',
  state: 'ready',
  updated_at: '2026-01-01T00:00:00Z',
  uploaded_by: 'alice',
}));

/** Routes the detail `GET` away from the list `POST` the screen issues. */
function listFetch(rows: unknown[], detail?: unknown) {
  return vi.fn().mockImplementation((input: RequestInfo | URL) => {
    const url = String(input);
    if (detail && url.includes('/documents/doc-1')) {
      return jsonResponse(detail);
    }
    return jsonResponse({ documents: rows });
  });
}

describe('DocumentsLibrary segmented views', () => {
  beforeEach(() => vi.clearAllMocks());

  it('paginates the API list with a pager', async () => {
    vi.stubGlobal('fetch', listFetch(MANY_DOCUMENTS));
    render(<DocumentsLibrary user={USER as never} permissions={['read']} />);
    await waitFor(() => expect(screen.getByText('File 1.xlsx')).toBeInTheDocument());

    expect(screen.getByText('9 documents')).toBeInTheDocument();
    // §7.4: filters are search, category, status, ingestion and the phone-only
    // sort — never a Period filter.
    expect(screen.queryByRole('combobox', { name: 'Period' })).not.toBeInTheDocument();
    const pager = screen.getByLabelText('Pagination');
    expect(pager).toBeInTheDocument();
    expect(screen.getByText('Page 1 of 2')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Previous' })).toBeDisabled();

    fireEvent.click(screen.getByRole('button', { name: 'Next' }));
    expect(screen.getByText('Page 2 of 2')).toBeInTheDocument();
    expect(screen.getByText('File 9.xlsx')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Next' })).toBeDisabled();
  });

  it('offers Clear filters when a search hides every row', async () => {
    vi.stubGlobal('fetch', listFetch(MANY_DOCUMENTS));
    render(<DocumentsLibrary user={USER as never} permissions={['read']} />);
    await waitFor(() => expect(screen.getByText('File 1.xlsx')).toBeInTheDocument());

    fireEvent.change(screen.getByLabelText('Search by name'), {
      target: { value: 'nothing-matches' },
    });
    expect(screen.getByText('No documents match')).toBeInTheDocument();
    expect(
      screen.getByText('Try a different search or clear the filters.'),
    ).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: 'Clear filters' }));
    expect(screen.getByText('File 1.xlsx')).toBeInTheDocument();
  });

  it('opens the detail drawer with details and versions', async () => {
    const detail = { ...MANY_DOCUMENTS[0], page_count: 4 };
    vi.stubGlobal('fetch', listFetch(MANY_DOCUMENTS, detail));
    render(
      <DocumentsLibrary
        user={USER as never}
        permissions={['read', 'upload', 'delete']}
      />,
    );
    await waitFor(() => expect(screen.getByText('File 1.xlsx')).toBeInTheDocument());
    fireEvent.click(screen.getByText('File 1.xlsx'));

    expect(
      await screen.findByRole('heading', { name: 'File 1.xlsx' }),
    ).toBeInTheDocument();
    expect(screen.getByText('Details')).toBeInTheDocument();
    expect(screen.getByText('Pages')).toBeInTheDocument();
    expect(screen.getByText('Versions')).toBeInTheDocument();
    expect(
      screen.getByText('Versions appear when processing finishes.'),
    ).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Update document' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Delete' })).toBeInTheDocument();
  });

  it('switches to the recycle bin and keeps the bin count in the switch', async () => {
    vi.stubGlobal('fetch', listFetch([BIN_DOCUMENT]));
    render(
      <DocumentsLibrary
        user={USER as never}
        permissions={['read', 'upload', 'delete', 'document_purge']}
      />,
    );

    const library = await screen.findByRole('button', { name: 'Library' });
    const bin = await screen.findByRole('button', { name: 'Recycle bin (1)' });
    expect(library).toHaveAttribute('aria-pressed', 'true');
    expect(bin).toHaveAttribute('aria-pressed', 'false');

    fireEvent.click(bin);
    await screen.findByText('Old forecast.xlsx');

    expect(library).toHaveAttribute('aria-pressed', 'false');
    expect(bin).toHaveAttribute('aria-pressed', 'true');
    expect(screen.getByText('1 deleted document')).toBeInTheDocument();
    expect(
      screen.getByText('Deleted documents are kept for 30 days, then removed for good.'),
    ).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Restore' })).toBeInTheDocument();
    expect(
      screen.getByRole('button', { name: 'Delete permanently' }),
    ).toBeInTheDocument();
    expect(screen.getByText('2 days ago')).toBeInTheDocument();
    expect(screen.getByText('28 days')).toBeInTheDocument();
    expect(screen.queryByLabelText('Status')).not.toBeInTheDocument();
    expect(screen.queryByLabelText('Ingestion state')).not.toBeInTheDocument();
    expect(screen.queryByLabelText('Sort by')).not.toBeInTheDocument();
    expect(screen.queryByLabelText('Search by name')).toBeInTheDocument();
  });

  it('hides restore and purge behind their permissions', async () => {
    vi.stubGlobal('fetch', listFetch([BIN_DOCUMENT]));
    render(<DocumentsLibrary user={USER as never} permissions={['read']} />);
    fireEvent.click(await screen.findByRole('button', { name: 'Recycle bin (1)' }));
    await screen.findByText('Old forecast.xlsx');

    expect(screen.getByText('View only')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Restore' })).not.toBeInTheDocument();
    expect(
      screen.queryByRole('button', { name: 'Delete permanently' }),
    ).not.toBeInTheDocument();
  });

  it('keeps Delete permanently away from uploaders without document_purge', async () => {
    vi.stubGlobal('fetch', listFetch([BIN_DOCUMENT]));
    render(
      <DocumentsLibrary user={USER as never} permissions={['read', 'upload', 'delete']} />,
    );
    fireEvent.click(await screen.findByRole('button', { name: 'Recycle bin (1)' }));
    await screen.findByText('Old forecast.xlsx');

    expect(screen.getByRole('button', { name: 'Restore' })).toBeInTheDocument();
    expect(
      screen.queryByRole('button', { name: 'Delete permanently' }),
    ).not.toBeInTheDocument();
  });

  it('restores immediately with a toast (only Delete permanently asks first)', async () => {
    const fetchMock = vi.fn().mockImplementation(() => jsonResponse({ documents: [BIN_DOCUMENT] }));
    vi.stubGlobal('fetch', fetchMock);
    render(
      <DocumentsLibrary
        user={USER as never}
        permissions={['read', 'upload', 'delete', 'document_purge']}
      />,
    );
    fireEvent.click(await screen.findByRole('button', { name: 'Recycle bin (1)' }));
    fireEvent.click(await screen.findByRole('button', { name: 'Restore' }));

    // §7.4: restore never asks first — the API call fires at once and the
    // toast confirms it ("Document restored to the library.").
    const restoreCall = fetchMock.mock.calls.find(
      ([, init]) =>
        String((init as RequestInit | undefined)?.body ?? '').includes('"action":"restore"'),
    );
    expect(restoreCall).toBeDefined();
    expect(
      await screen.findByText('Document restored to the library.'),
    ).toBeInTheDocument();
  });

  it('asks before Delete permanently, then toasts', async () => {
    const fetchMock = vi.fn().mockImplementation(() => jsonResponse({ documents: [BIN_DOCUMENT] }));
    vi.stubGlobal('fetch', fetchMock);
    render(
      <DocumentsLibrary
        user={USER as never}
        permissions={['read', 'upload', 'delete', 'document_purge']}
      />,
    );
    fireEvent.click(await screen.findByRole('button', { name: 'Recycle bin (1)' }));
    fireEvent.click(await screen.findByRole('button', { name: 'Delete permanently' }));

    // Drawn confirmation: "Delete permanently? This removes the document and
    // all its versions for good. This can't be undone."
    const dialog = screen.getByText('Delete permanently?').closest('dialog');
    expect(dialog).not.toBeNull();
    expect(dialog).toHaveAttribute('open');

    // The row action and the dialog confirm share the label; take the one
    // inside the drawn dialog.
    fireEvent.click(
      within(dialog as HTMLElement).getByRole('button', { name: 'Delete permanently' }),
    );

    expect(await screen.findByText('Document deleted permanently.')).toBeInTheDocument();
    expect(
      fetchMock.mock.calls.some(
        ([, init]) =>
          String((init as RequestInit | undefined)?.body ?? '').includes('"action":"purge"'),
      ),
    ).toBe(true);
    expect(document.querySelector('dialog[open]')).toBeNull();
  });

  it('soft-deletes from the drawer after confirmation', async () => {
    const detail = { ...MANY_DOCUMENTS[0], page_count: 4 };
    const fetchMock = vi.fn().mockImplementation((input: RequestInfo | URL) => {
      const url = String(input);
      if (url.includes('/documents/doc-1')) {
        return jsonResponse(detail);
      }
      return jsonResponse({ documents: MANY_DOCUMENTS });
    });
    vi.stubGlobal('fetch', fetchMock);
    render(
      <DocumentsLibrary user={USER as never} permissions={['read', 'upload', 'delete']} />,
    );
    fireEvent.click(await screen.findByText('File 1.xlsx'));
    fireEvent.click(await screen.findByRole('button', { name: 'Delete' }));

    const dialog = screen.getByText('Delete this document?').closest('dialog');
    expect(dialog).toHaveAttribute('open');
    fireEvent.click(
      within(dialog as HTMLElement).getByRole('button', { name: 'Delete document' }),
    );

    // Soft delete: the document moves to the recycle bin.
    expect(await screen.findByText('Moved to the recycle bin.')).toBeInTheDocument();
    expect(
      fetchMock.mock.calls.some(
        ([, init]) =>
          String((init as RequestInit | undefined)?.body ?? '').includes('"action":"delete"'),
      ),
    ).toBe(true);
  });

  // §7.4: the drawer footer's Update document "goes to Upload with Update
  // chosen", so it hands the flow `?type=update` instead of a bare /upload.
  it('hands Update document to the upload flow with Update chosen', async () => {
    const detail = { ...MANY_DOCUMENTS[0], page_count: 4 };
    vi.stubGlobal('fetch', listFetch(MANY_DOCUMENTS, detail));
    render(
      <DocumentsLibrary user={USER as never} permissions={['read', 'upload', 'delete']} />,
    );
    fireEvent.click(await screen.findByText('File 1.xlsx'));
    fireEvent.click(await screen.findByRole('button', { name: 'Update document' }));

    expect(pushMock).toHaveBeenCalledWith('/upload?type=update');
  });
});
