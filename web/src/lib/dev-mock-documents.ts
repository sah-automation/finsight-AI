/**
 * Dev-only seeded Documents library for the snapshot environment.
 *
 * The prototype draws a populated library and recycle bin
 * (`prototype/documents.html` seeds `D` with ten rows). The real screen reads
 * both from the documents API, which is not running when Playwright captures
 * `snapshots/`, so this module replays the prototype's own rows and returns
 * `null` outside development. A live backend always wins: the seed is only
 * consulted when the request fails, and it is never shipped to production.
 */
import type { DocumentRecord } from '@/app/(app)/documents/documents-library';

const SEEDED: DocumentRecord[] = [
  {
    id: 'doc-1',
    filename: 'Supplier contract, Apex Freight',
    category: 'Contract',
    period: 'Jul 2026',
    status: 'Final',
    version: 1,
    state: 'Processing',
    uploaded_by: 'Ravi Menon',
    updated_at: '2026-11-25T09:00:00Z',
    page_count: 14,
    isNew: true,
  },
  {
    id: 'doc-2',
    filename: 'Q3 Management Report',
    category: 'Board report',
    period: 'Q3 2026',
    status: 'Final',
    version: 2,
    state: 'Ready',
    uploaded_by: 'Asha Kapoor',
    updated_at: '2026-10-12T09:00:00Z',
    page_count: 48,
    may_be_affected: true,
    affected_reason: 'Q3 Cost Breakdown was uploaded for the same period. Check that figures still agree.',
    versions: [
      { id: 'v2', label: 'Version 2', status: 'Final', created_at: '2026-10-12T09:00:00Z' },
      { id: 'v1', label: 'Version 1', status: 'Draft', created_at: '2026-10-02T09:00:00Z' },
    ],
  },
  {
    id: 'doc-3',
    filename: 'Q3 Cost Breakdown',
    category: 'Financial statement',
    period: 'Q3 2026',
    status: 'Final',
    version: 1,
    state: 'Ready',
    uploaded_by: 'Ravi Menon',
    updated_at: '2026-10-10T09:00:00Z',
    page_count: 21,
    versions: [
      { id: 'v1', label: 'Version 1', status: 'Final', created_at: '2026-10-10T09:00:00Z' },
    ],
  },
  {
    id: 'doc-4',
    filename: 'Bank statement, September',
    category: 'Bank statement',
    period: 'Sep 2026',
    status: 'Final',
    version: 1,
    state: 'Needs review',
    uploaded_by: 'Asha Kapoor',
    updated_at: '2026-10-09T09:00:00Z',
    page_count: 6,
    note: 'Needs review. Some numbers couldn’t be read with confidence.',
    versions: [
      { id: 'v1', label: 'Version 1', status: 'Final', created_at: '2026-10-09T09:00:00Z' },
    ],
  },
  {
    id: 'doc-5',
    filename: 'Budget Q4 2026',
    category: 'Budget',
    period: 'Q4 2026',
    status: 'Draft',
    version: 3,
    state: 'Ready',
    uploaded_by: 'Meera Shah',
    updated_at: '2026-10-08T09:00:00Z',
    page_count: 9,
    versions: [
      { id: 'v3', label: 'Version 3', status: 'Draft', created_at: '2026-10-08T09:00:00Z' },
      { id: 'v2', label: 'Version 2', status: 'Draft', created_at: '2026-10-01T09:00:00Z' },
      { id: 'v1', label: 'Version 1', status: 'Draft', created_at: '2026-09-24T09:00:00Z' },
    ],
  },
  {
    id: 'doc-6',
    filename: 'Invoice INV-2291',
    category: 'Invoice',
    period: 'Sep 2026',
    status: 'Final',
    version: 1,
    state: 'Failed',
    uploaded_by: 'Asha Kapoor',
    updated_at: '2026-10-06T09:00:00Z',
    page_count: 2,
    note: 'Processing failed. Please upload the document again.',
    versions: [
      { id: 'v1', label: 'Version 1', status: 'Final', created_at: '2026-10-06T09:00:00Z' },
    ],
  },
  {
    id: 'doc-7',
    filename: 'Invoice INV-2310',
    category: 'Invoice',
    period: 'Oct 2026',
    status: 'Final',
    version: 1,
    state: 'Received',
    uploaded_by: 'Meera Shah',
    updated_at: '2026-10-05T09:00:00Z',
    page_count: 1,
    versions: [
      { id: 'v1', label: 'Version 1', status: 'Final', created_at: '2026-10-05T09:00:00Z' },
    ],
  },
  {
    id: 'doc-8',
    filename: 'Q2 Management Report',
    category: 'Board report',
    period: 'Q2 2026',
    status: 'Final',
    version: 1,
    state: 'Ready',
    uploaded_by: 'Asha Kapoor',
    updated_at: '2026-07-14T09:00:00Z',
    page_count: 44,
    versions: [
      { id: 'v1', label: 'Version 1', status: 'Final', created_at: '2026-07-14T09:00:00Z' },
    ],
  },
  {
    id: 'doc-9',
    filename: 'Old forecast.xlsx',
    category: 'Budget',
    period: 'Q2 2026',
    status: 'Final',
    version: 1,
    state: 'Ready',
    uploaded_by: 'Meera Shah',
    updated_at: '2026-06-01T09:00:00Z',
    page_count: 5,
    deleted_at: '2026-11-23T09:00:00Z',
    deleted_by: 'Meera Shah',
    since: 2,
  },
  {
    id: 'doc-10',
    filename: 'Invoice INV-2188',
    category: 'Invoice',
    period: 'Aug 2026',
    status: 'Final',
    version: 1,
    state: 'Ready',
    uploaded_by: 'Asha Kapoor',
    updated_at: '2026-08-20T09:00:00Z',
    page_count: 2,
    deleted_at: '2026-11-11T09:00:00Z',
    deleted_by: 'Asha Kapoor',
    since: 14,
  },
];

/** The prototype's seeded rows in development, `null` everywhere else. */
export function devMockDocuments(): DocumentRecord[] | null {
  if (typeof process === 'undefined' || process.env.NODE_ENV !== 'development') {
    return null;
  }
  return SEEDED;
}
