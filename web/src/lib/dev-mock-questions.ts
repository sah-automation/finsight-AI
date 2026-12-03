/**
 * Dev-only seeded "Recent questions" for the app-shell sidebar slot.
 *
 * The prototype draws a "Recent questions" list in the sidebar slot
 * (`prototype/shell.js` writes it into `#fs-slot`). The real app sources this
 * from the threads API; in development (and the snapshot environment, where no
 * backend runs) that list is empty, so this module seeds a realistic list so
 * the screenshot matches the prototype. It returns `null` outside development
 * and is never shipped to production.
 */
export interface RecentQuestion {
  id: string;
  question: string;
}

const SEEDED: RecentQuestion[] = [
  { id: 'rq-1', question: 'Why did gross margin fall in Q3?' },
  { id: 'rq-2', question: 'Operating expenses by category, Q2' },
  { id: 'rq-3', question: 'Which invoices are overdue?' },
  { id: 'rq-4', question: 'Cash position at end of August' },
];

export function devMockRecentQuestions(): RecentQuestion[] | null {
  if (typeof process === 'undefined' || process.env.NODE_ENV !== 'development') {
    return null;
  }
  return SEEDED;
}
