'use client';

import { useCallback, useEffect, useRef, useState } from 'react';

import type { components } from '@/generated/api';
import { api } from '@/lib/api/client';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Select } from '@/components/ui/select';
import { devMockAudit } from '@/lib/dev-mock-dashboard';
import { messages } from '@/lib/messages';

export interface PaneAuditProps {
  permissions: readonly string[];
}

type AuditEntry = components['schemas']['AuditLogEntryResponse'];
type AuditPage = components['schemas']['AuditLogPageResponse'];

interface AuditFilters {
  query: string;
  action: string;
}

const PAGE_SIZE = 8;

/** One bounded page, requested from the API rather than sliced in the browser. */
async function fetchAuditPage(
  filters: AuditFilters,
  cursor?: string,
): Promise<AuditPage> {
  const result = await api.GET('/audit-logs', {
    params: {
      query: {
        query: filters.query || undefined,
        action: filters.action ? [filters.action] : undefined,
        limit: PAGE_SIZE,
        cursor,
      },
    },
  });
  if (result.data) return result.data;

  // The snapshot environment has no backend. The development seed keeps the
  // approved pane reviewable; production shows the failure state instead.
  const seeded = devMockAudit();
  if (seeded) {
    return { contract_version: 1, items: seeded, next_cursor: null };
  }
  throw new Error('audit log unavailable');
}

async function fetchAuditActions(): Promise<string[]> {
  const result = await api.GET('/audit-logs/actions');
  if (result.data) return result.data.actions;
  const seeded = devMockAudit();
  return seeded ? Array.from(new Set(seeded.map((e) => e.action))).sort() : [];
}

function timestamp(value: string): string {
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) return value;
  // Prototype prints `18 Nov 2026, 10:42`: en-GB date, then the time, in UTC,
  // with a comma separating date and time. Construct explicitly so the comma
  // separator is guaranteed in every runtime, not just ones where en-GB
  // happens to emit one.
  const parts = new Intl.DateTimeFormat('en-GB', {
    day: 'numeric',
    month: 'short',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
    timeZone: 'UTC',
  }).formatToParts(parsed);
  const day = parts.find((p) => p.type === 'day')!.value;
  const month = parts.find((p) => p.type === 'month')!.value;
  const year = parts.find((p) => p.type === 'year')!.value;
  const hour = parts.find((p) => p.type === 'hour')!.value;
  const minute = parts.find((p) => p.type === 'minute')!.value;
  return `${day} ${month} ${year}, ${hour}:${minute}`;
}

export function PaneAudit({ permissions }: PaneAuditProps) {
  void permissions;
  const [query, setQuery] = useState('');
  const [action, setAction] = useState('');
  const [items, setItems] = useState<AuditEntry[]>([]);
  const [nextCursor, setNextCursor] = useState<string | null>(null);
  const [actionOptions, setActionOptions] = useState<string[]>([]);
  const [loading, setLoading] = useState(true);
  const [failure, setFailure] = useState<string | null>(null);
  const requestRef = useRef(0);

  useEffect(() => {
    const token = ++requestRef.current;
    void (async () => {
      try {
        const page = await fetchAuditPage({ query, action });
        if (token !== requestRef.current) return;
        setItems(page.items);
        setNextCursor(page.next_cursor);
        setFailure(null);
      } catch {
        if (token !== requestRef.current) return;
        setItems([]);
        setNextCursor(null);
        setFailure(messages.results.temporarilyUnavailable);
      } finally {
        if (token === requestRef.current) setLoading(false);
      }
    })();
  }, [query, action]);

  useEffect(() => {
    let active = true;
    void (async () => {
      try {
        const values = await fetchAuditActions();
        if (active) setActionOptions(values);
      } catch {
        if (active) setActionOptions([]);
      }
    })();
    return () => {
      active = false;
    };
  }, []);

  const loadMore = useCallback(async () => {
    if (!nextCursor || loading) return;
    const token = requestRef.current;
    setLoading(true);
    try {
      const page = await fetchAuditPage({ query, action }, nextCursor);
      if (token !== requestRef.current) return;
      setItems((current) => [...current, ...page.items]);
      setNextCursor(page.next_cursor);
    } catch {
      if (token === requestRef.current) {
        setFailure(messages.results.temporarilyUnavailable);
      }
    } finally {
      if (token === requestRef.current) setLoading(false);
    }
  }, [action, loading, nextCursor, query]);

  return (
    <>
      <div className="ph">
        <div>
          <h2>{messages.settings.audit.title}</h2>
          <p className="d">{messages.settings.audit.description}</p>
        </div>
        <span className="lock">
          <svg
            className="i"
            width="16"
            height="16"
            viewBox="0 0 24 24"
            aria-hidden="true"
            focusable="false"
          >
            <rect x="5" y="11" width="14" height="10" rx="2" />
            <path d="M8 11V7a4 4 0 0 1 8 0v4" />
          </svg>
          {messages.settings.audit.readOnly}
        </span>
      </div>

      <div className="fl">
        <label className="sr-only" htmlFor="audit-search">
          {messages.settings.audit.search}
        </label>
        {/* `input` is the prototype's own class: `.fl .input` sizes both
            controls (36px/260px wide on desktop, full width and 44px with
            16px text at 900px and down). Without it the shared component's
            `w-full` stacks the row. */}
        <Input
          id="audit-search"
          className="input"
          placeholder={messages.settings.audit.search}
          value={query}
          onChange={(e) => {
            setQuery(e.target.value);
            setLoading(true);
          }}
        />
        <label className="sr-only" htmlFor="audit-action">
          {messages.settings.audit.action}
        </label>
        <Select
          id="audit-action"
          className="input"
          value={action}
          onValueChange={(value) => {
            setAction(value);
            setLoading(true);
          }}
        >
          <option value="">{messages.settings.audit.actionAll}</option>
          {actionOptions.map((option) => (
            <option key={option} value={option}>
              {option}
            </option>
          ))}
        </Select>
      </div>

      {/* `.cards` + `data-l`/`k-t` mirror prototype cardify(): at 640px the
          5-column table collapses to labelled cards. */}
      <div className="tw cards">
        {/* `table-layout: fixed` pins column widths to the prototype's
            proportions instead of letting `auto` re-distribute them based on
            the dev-mock content (longer actor names and resource strings
            than the prototype's fixtures steal width from the Detail column).
            Prototype widths (of ~837px): Actor 95px/11%, Action 159px/19%,
            Resource 156px/19%, Detail 275px/33%, Timestamp 152px/18%. */}
        <table style={{ tableLayout: 'fixed' }}>
          <thead>
            <tr>
              <th scope="col" style={{ width: '11%' }}>
                {messages.settings.audit.tableActor}
              </th>
              <th scope="col" style={{ width: '19%' }}>
                {messages.settings.audit.tableAction}
              </th>
              <th scope="col" style={{ width: '19%' }}>
                {messages.settings.audit.tableResource}
              </th>
              <th scope="col" style={{ width: '33%' }}>
                {messages.settings.audit.tableDetail}
              </th>
              <th scope="col" style={{ width: '18%' }}>
                {messages.settings.audit.tableTimestamp}
              </th>
            </tr>
          </thead>
          <tbody>
            {items.length === 0 ? (
              <tr>
                <td colSpan={5} className="text-muted text-center">
                  {failure ?? messages.settings.audit.noEntries}
                </td>
              </tr>
            ) : (
              items.map((entry) => (
                <tr key={entry.id}>
                  <td className="k-t" style={{ overflowWrap: 'break-word' }}>
                    {entry.actor_display_name}
                  </td>
                  <td
                    data-l={messages.settings.audit.tableAction}
                    style={{ overflowWrap: 'break-word' }}
                  >
                    <span className="act">{entry.action}</span>
                  </td>
                  <td
                    data-l={messages.settings.audit.tableResource}
                    style={{ overflowWrap: 'break-word' }}
                  >
                    {entry.resource_display_text}
                  </td>
                  <td
                    data-l={messages.settings.audit.tableDetail}
                    style={{ overflowWrap: 'break-word' }}
                  >
                    {entry.detail_display_text}
                  </td>
                  <td
                    // Prototype: `<td style="white-space:nowrap">`. An inline
                    // style is required, not the `whitespace-nowrap` utility:
                    // at 640px and down the unlayered `.tw.cards td` rule
                    // outranks Tailwind's layered utility and would wrap the
                    // date back onto a second line.
                    style={{ whiteSpace: 'nowrap' }}
                    data-l={messages.settings.audit.tableTimestamp}
                  >
                    {timestamp(entry.created_at)}
                  </td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>

      <div className="actions" style={{ justifyContent: 'center' }}>
        {/* Prototype: `<button class="btn sm">` — 32px/13px on desktop,
            40px at 900px and down, which is Button's `sm` size. */}
        <Button
          variant="secondary"
          size="sm"
          onClick={() => void loadMore()}
          disabled={!nextCursor || loading}
        >
          {messages.settings.audit.showMore}
        </Button>
      </div>
    </>
  );
}
