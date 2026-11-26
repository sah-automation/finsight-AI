'use client';

import { useCallback, useEffect, useState } from 'react';

import { API_BASE_PATH } from '@/lib/api/client';
import { messages } from '@/lib/messages';
import { Switch } from '@/components/ui/switch';
import { devMockNotifications } from '@/lib/dev-mock-dashboard';

export interface PaneNotificationsProps {
  permissions: readonly string[];
}

interface NotificationPref {
  event_type: string;
  email_enabled: boolean;
  push_enabled: boolean;
}

// Email-only notification events (Push and Mentions removed per ADR-0014).
const EVENT_LABELS: Record<string, string> = {
  ingestion_complete: 'Ingestion complete',
  job_failed: 'Job failed',
  dashboard_stale: 'Dashboard stale',
  weekly_digest: 'Weekly digest',
};

const EVENT_DESCRIPTIONS: Record<string, string> = {
  ingestion_complete: 'A document has finished processing.',
  job_failed: 'A document could not be processed.',
  dashboard_stale: 'Figures may change after a document update.',
  weekly_digest: 'A summary every Monday.',
};

export function PaneNotifications({
  permissions,
}: PaneNotificationsProps) {
  void permissions;
  const [items, setItems] = useState<NotificationPref[]>([]);
  const [loading, setLoading] = useState(true);
  const [saved, setSaved] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const response = await fetch(`${API_BASE_PATH}/notifications`, {
        method: 'GET',
        credentials: 'same-origin',
        headers: { Accept: 'application/json' },
      });
      if (response.status === 401) {
        // Handled by shell/auth redirect
        return;
      }
      if (!response.ok) {
        throw new Error('failed');
      }
      const body = (await response.json()) as {
        contract_version: number;
        items: NotificationPref[];
      };
      setItems(body.items);
    } catch {
      const seeded = devMockNotifications();
      if (seeded) setItems(seeded);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect
    void load();
  }, [load]);

  const handleToggle = useCallback(
    async (eventType: string, emailEnabled: boolean) => {
      try {
        const response = await fetch(`${API_BASE_PATH}/notifications`, {
          method: 'PUT',
          credentials: 'same-origin',
          headers: {
            'Content-Type': 'application/json',
            Accept: 'application/json',
          },
          body: JSON.stringify({
            event_type: eventType,
            email_enabled: emailEnabled,
            push_enabled: null,
          }),
        });
        if (!response.ok) {
          throw new Error('failed');
        }
        setItems((prev) =>
          prev.map((item) =>
            item.event_type === eventType
              ? { ...item, email_enabled: emailEnabled }
              : item,
          ),
        );
        setSaved(true);
        setTimeout(() => setSaved(false), 2000);
      } catch {
        // Toggle is optimistic; server call is best-effort for this pane.
      }
    },
    [],
  );

  if (loading) {
    return (
      <div className="flex flex-col gap-4">
        <p className="text-sm text-muted">{messages.settings.notifications.title}</p>
        <div className="h-24 rounded-md bg-subtle" />
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <div className="tw">
        <table>
          <thead>
            <tr>
              <th scope="col">{messages.settings.notifications.event}</th>
              <th scope="col" className="c">
                {messages.settings.notifications.email}
              </th>
            </tr>
          </thead>
          <tbody>
            {items.map((item) => {
              const label = EVENT_LABELS[item.event_type] ?? item.event_type;
              const desc = EVENT_DESCRIPTIONS[item.event_type] ?? '';
              return (
                <tr key={item.event_type}>
                  <td className="ev">
                    <b>{label}</b>
                    <span>{desc}</span>
                  </td>
                  <td className="c">
                    <Switch
                      checked={item.email_enabled}
                      onCheckedChange={(checked) =>
                        void handleToggle(item.event_type, checked)
                      }
                      aria-label={label}
                    />
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>

      <p className="hint">
        {messages.settings.notifications.pushHint}
      </p>

      {saved && (
        <div role="status" aria-live="polite" className="saved on">
          <svg className="i" width="16" height="16">
            <path d="m5 12 5 5 9-10" />
          </svg>
          {messages.settings.notifications.saved}
        </div>
      )}
    </div>
  );
}
