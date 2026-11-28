'use client';

import { useCallback, useEffect, useMemo, useState } from 'react';

import type { CurrentUser } from '@/lib/auth/current-user';
import { settingsSectionsFor } from '@/lib/auth/permissions';
import { messages } from '@/lib/messages';

import { PaneProfile } from './pane-profile';
import { PaneNotifications } from './pane-notifications';
import { PaneUsers } from './pane-users';
import { PaneAudit } from './pane-audit';
import { PaneCost } from './pane-cost';

type PaneId = 'profile' | 'notifications' | 'users' | 'audit' | 'cost';

const PANE_ORDER: PaneId[] = [
  'profile',
  'notifications',
  'users',
  'audit',
  'cost',
];

const PANE_TITLES: Record<PaneId, string> = {
  profile: messages.settings.profile.title,
  notifications: messages.settings.notifications.title,
  users: messages.settings.users.title,
  audit: messages.settings.audit.title,
  cost: messages.settings.cost.title,
};

const PANE_DESCRIPTIONS: Record<PaneId, string> = {
  profile: messages.settings.profile.description,
  notifications: messages.settings.notifications.description,
  users: messages.settings.users.description,
  audit: messages.settings.audit.description,
  cost: messages.settings.cost.description,
};

export interface SettingsScreenProps {
  user: CurrentUser;
  permissions: readonly string[];
}

/**
 * Settings screen with hash-based section routing.
 *
 * Desktop: sections chosen from the sidebar Settings group (.subs).
 * 900px and down: sticky tab bar (.sub) at the top of the page.
 * Unknown or forbidden hash falls back to Profile.
 */
export function SettingsScreen({
  user,
  permissions,
}: SettingsScreenProps) {
  const sections = settingsSectionsFor(permissions);
  const permittedIds = useMemo(
    () => new Set(sections.map((s) => s.id as PaneId)),
    [sections],
  );
  const [active, setActive] = useState<PaneId>('profile');

  // Resolve the active pane from the hash on mount and on hashchange.
  const resolveHash = useCallback((): PaneId => {
    const hash =
      typeof location !== 'undefined' ? location.hash.slice(1) : '';
    return PANE_ORDER.includes(hash as PaneId) && permittedIds.has(hash as PaneId)
      ? (hash as PaneId)
      : 'profile';
  }, [permittedIds]);

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect
    setActive(resolveHash());
    const onHashChange = () => setActive(resolveHash());
    addEventListener('hashchange', onHashChange);
    return () => removeEventListener('hashchange', onHashChange);
  }, [resolveHash]);

  const navigateTo = useCallback((id: PaneId) => {
    if (!permittedIds.has(id)) return;
    location.hash = `#${id}`;
    setActive(id);
  }, [permittedIds]);

  const renderPane = useCallback(
    (id: PaneId) => {
      if (id === 'profile') {
        return <PaneProfile user={user} permissions={permissions} />;
      }
      if (id === 'notifications') {
        return <PaneNotifications permissions={permissions} />;
      }
      if (id === 'users') {
        return <PaneUsers user={user} permissions={permissions} />;
      }
      if (id === 'audit') {
        return <PaneAudit permissions={permissions as readonly string[]} />;
      }
      return <PaneCost permissions={permissions as readonly string[]} />;
    },
    [user, permissions],
  );

  return (
    // Prototype settings.html: section.main > header.bar > div.body >
    // div.wrap > (nav.sub + panes). The bar is full width; the body carries
    // the page padding; the wrap fixes the 840px centred column.
    <div className="main">
      <header className="bar">
        <h1 className="text-lg font-semibold tracking-tight text-primary">
          {messages.navigation.settings}
        </h1>
      </header>

      <div className="body">
        <div className="wrap">
          {/* Mobile sticky tab bar (900px and down) */}
          <nav className="sub" aria-label="Settings sections">
            {sections.map((section) => {
              const id = section.id as PaneId;
              const isActive = active === id;
              return (
                <a
                  key={id}
                  href={`#${id}`}
                  aria-current={isActive ? 'page' : undefined}
                  onClick={(e) => {
                    e.preventDefault();
                    navigateTo(id);
                  }}
                  className={isActive ? 'sub-a-active' : ''}
                >
                  {PANE_TITLES[id]}
                </a>
              );
            })}
          </nav>

          <div>
            {sections.map((section) => {
              const id = section.id as PaneId;
              const isActive = active === id;
              // Profile and Notifications keep the `.settings-card` wrapper
              // (prototype wraps them in `.card`). Users, Audit log and Cost
              // view render their own `.ph` header row directly inside `.pane`
              // to match prototype/settings.html exactly — no wrapper, no
              // duplicate header.
              const cardWrapped = id === 'profile' || id === 'notifications';
              return (
                <section
                  key={id}
                  id={id}
                  className={`pane ${isActive ? 'on' : ''}`}
                >
                  {cardWrapped ? (
                    <div className="settings-card">
                      {id !== 'notifications' && (
                        <div>
                          <h2>{PANE_TITLES[id]}</h2>
                          <p className="d">{PANE_DESCRIPTIONS[id]}</p>
                        </div>
                      )}
                      {renderPane(id)}
                    </div>
                  ) : (
                    <>{renderPane(id)}</>
                  )}
                </section>
              );
            })}
          </div>
        </div>
      </div>
    </div>
  );
}
