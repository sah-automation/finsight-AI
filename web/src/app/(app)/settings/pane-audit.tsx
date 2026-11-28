'use client';

import { useCallback, useEffect, useState } from 'react';

import { API_BASE_PATH } from '@/lib/api/client';
import { messages } from '@/lib/messages';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Select } from '@/components/ui/select';
import { devMockAudit } from '@/lib/dev-mock-dashboard';

export interface PaneAuditProps {
  permissions: readonly string[];
}

interface AuditEntry {
  actor: string;
  action: string;
  resource: string;
  detail: string;
  timestamp: string;
}

export function PaneAudit({ permissions }: PaneAuditProps) {
  void permissions;
  const [entries, setEntries] = useState<AuditEntry[]>([]);
  const [query, setQuery] = useState('');
  const [actionFilter, setActionFilter] = useState('');
  const [shown, setShown] = useState(8);
  const [actionOptions, setActionOptions] = useState<string[]>([]);

  const load = useCallback(async () => {
    try {
      const response = await fetch(`${API_BASE_PATH}/audit-logs`, {
        method: 'GET',
        credentials: 'same-origin',
        headers: { Accept: 'application/json' },
      });
      if (!response.ok) throw new Error('failed');
      const body = (await response.json()) as {
        contract_version: number;
        items: AuditEntry[];
        next_cursor: string | null;
      };
      setEntries(body.items);
      setActionOptions(
        Array.from(new Set(body.items.map((e) => e.action))).sort(),
      );
    } catch {
      const seeded = devMockAudit();
      if (seeded) {
        setEntries(seeded);
        setActionOptions(
          Array.from(new Set(seeded.map((e) => e.action))).sort(),
        );
      }
    }
  }, []);

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect
    void load();
  }, [load]);

  const filtered = entries.filter(
    (e) =>
      (!actionFilter || e.action === actionFilter) &&
      (!query ||
        (e.actor + e.resource + e.detail).toLowerCase().includes(query.toLowerCase())),
  );

  return (
    <>
      <div className="ph">
        <div>
          <h2>{messages.settings.audit.title}</h2>
          <p className="d">{messages.settings.audit.description}</p>
        </div>
        <span className="lock">
          <svg className="i" width="16" height="16" viewBox="0 0 24 24">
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
        <Input
          id="audit-search"
          placeholder={messages.settings.audit.search}
          value={query}
          onChange={(e) => {
            setQuery(e.target.value);
            setShown(8);
          }}
        />
        <label className="sr-only" htmlFor="audit-action">
          {messages.settings.audit.action}
        </label>
        <Select
          id="audit-action"
          value={actionFilter}
          onValueChange={(v) => {
            setActionFilter(v);
            setShown(8);
          }}
        >
          <option value="">{messages.settings.audit.action}</option>
          {actionOptions.map((a) => (
            <option key={a} value={a}>
              {a}
            </option>
          ))}
        </Select>
      </div>

      <div className="tw">
        <table>
          <thead>
            <tr>
              <th scope="col">{messages.settings.audit.tableActor}</th>
              <th scope="col">{messages.settings.audit.tableAction}</th>
              <th scope="col">{messages.settings.audit.tableResource}</th>
              <th scope="col">{messages.settings.audit.tableDetail}</th>
              <th scope="col">{messages.settings.audit.tableTimestamp}</th>
            </tr>
          </thead>
          <tbody>
            {filtered.slice(0, shown).length === 0 ? (
              <tr>
                <td colSpan={5} className="text-muted text-center">
                  {messages.settings.audit.noEntries}
                </td>
              </tr>
            ) : (
              filtered.slice(0, shown).map((e) => (
                <tr key={e.timestamp + e.actor + e.action}>
                  <td>{e.actor}</td>
                  <td>
                    <span className="act">{e.action}</span>
                  </td>
                  <td>{e.resource}</td>
                  <td>{e.detail}</td>
                  <td className="whitespace-nowrap">{e.timestamp}</td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>

      <div className="actions" style={{ justifyContent: 'center' }}>
        <Button
          variant="secondary"
          onClick={() => setShown((s) => s + 8)}
          disabled={filtered.length <= shown}
        >
          {messages.settings.audit.showMore}
        </Button>
      </div>
    </>
  );
}
