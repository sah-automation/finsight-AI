'use client';

import { useCallback, useEffect, useRef, useState } from 'react';

import { API_BASE_PATH } from '@/lib/api/client';
import { canReceiveNotification } from '@/lib/auth/permissions';
import { messages } from '@/lib/messages';
import { Switch } from '@/components/ui/switch';
import { CheckIcon } from '@/components/shell/icons';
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
  const [items, setItems] = useState<NotificationPref[]>([]);
  const [loading, setLoading] = useState(true);
  const [saved, setSaved] = useState(false);
  const savedTimer = useRef<ReturnType<typeof setTimeout> | null>(null);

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

  // The prototype's saved(): one timer, reset on each toggle, so the
  // indicator stays up for a full 2s after the last change.
  useEffect(
    () => () => {
      if (savedTimer.current) clearTimeout(savedTimer.current);
    },
    [],
  );

  const showSaved = useCallback(() => {
    setSaved(true);
    if (savedTimer.current) clearTimeout(savedTimer.current);
    savedTimer.current = setTimeout(() => setSaved(false), 2000);
  }, []);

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
        showSaved();
      } catch {
        // Toggle is optimistic; server call is best-effort for this pane.
      }
    },
    [showSaved],
  );

  // Upload- and dashboard-related events are meaningless to roles that cannot
  // act on them, so their toggles are not rendered (configuration is kept).
  const visibleItems = items.filter((item) =>
    canReceiveNotification(permissions, item.event_type),
  );

  return (
    <>
      {/* Prototype settings.html: the notifications card's first child is
          `.nh` — the title row with the Saved indicator flush right — so the
          header belongs to this pane, not to the generic card header. The
          indicator element always exists (opacity 0 at rest) like #nsaved;
          its content only exists while shown, as in the prototype. */}
      <div className="nh">
        <div>
          <h2>{messages.settings.notifications.title}</h2>
          <p className="d">{messages.settings.notifications.description}</p>
        </div>
        <span
          role="status"
          aria-live="polite"
          className={saved ? 'saved on' : 'saved'}
        >
          {saved && (
            <>
              <CheckIcon className="i" />
              {messages.settings.notifications.saved}
            </>
          )}
        </span>
      </div>

      {loading ? (
        <div className="h-24 rounded-md bg-subtle" data-state="loading" />
      ) : (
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
              {visibleItems.map((item) => {
                const label = EVENT_LABELS[item.event_type] ?? item.event_type;
                const desc = EVENT_DESCRIPTIONS[item.event_type] ?? '';
                // The prototype labels each switch "<event> by email".
                const channel =
                  messages.settings.notifications.email.toLowerCase();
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
                        aria-label={`${label} by ${channel}`}
                      />
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
      {/* ADR-0014: no Push column, therefore no push permission hint —
          the prototype's third card child is deliberately not rendered. */}
    </>
  );
}
