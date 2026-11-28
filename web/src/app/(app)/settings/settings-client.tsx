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
              return (
                <section
                  key={id}
                  id={id}
                  className={`pane ${isActive ? 'on' : ''}`}
                >
                  <div className="settings-card">
                    {/* Every pane except Notifications uses the plain header
                        div below. Notifications draws its own `.nh` header
                        because the prototype puts the Saved indicator on the
                        header row (prototype/settings.html #notifications).
                        The global .ph class belongs to panel headers and must
                        not style the card (it adds padding, a rule and a 16px
                        h2). */}
                    {id !== 'notifications' && (
                      <div>
                        <h2>{PANE_TITLES[id]}</h2>
                        <p className="d">{PANE_DESCRIPTIONS[id]}</p>
                      </div>
                    )}
                    {id === 'profile' && (
                      <PaneProfile user={user} permissions={permissions} />
                    )}
                    {id === 'notifications' && (
                      <PaneNotifications permissions={permissions} />
                    )}
                    {id === 'users' && (
                      <PaneUsers user={user} permissions={permissions} />
                    )}
                    {id === 'audit' && (
                      <PaneAudit permissions={permissions as readonly string[]} />
                    )}
                    {id === 'cost' && (
                      <PaneCost permissions={permissions as readonly string[]} />
                    )}
                  </div>
                </section>
              );
            })}
          </div>
        </div>
      </div>
    </div>
  );
}
