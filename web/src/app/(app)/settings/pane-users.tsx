'use client';

import { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react';

import type { components } from '@/generated/api';
import type { CurrentUser } from '@/lib/auth/current-user';
import { api } from '@/lib/api/client';
import { messages, roleDisplayName } from '@/lib/messages';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Select } from '@/components/ui/select';
import { devMockUsers } from '@/lib/dev-mock-dashboard';

export interface PaneUsersProps {
  user: CurrentUser;
  permissions: readonly string[];
}

type UserRow = components['schemas']['UserListItem'];
type UserList = components['schemas']['UserListResponse'];
type UpdateBody = components['schemas']['UpdateUserRequest'];

type DialogState =
  | { kind: 'invite' }
  | { kind: 'edit'; row: UserRow }
  | { kind: 'reset-mfa'; row: UserRow }
  | { kind: 'deactivate'; row: UserRow }
  | { kind: 'reactivate'; row: UserRow }
  | { kind: 'delete'; row: UserRow };

const ROLE_ORDER = [
  'executive_leadership',
  'corporate_finance_planners',
  'audit_compliance',
  'company_admin',
];

function shortName(email: string): string {
  return email.split('@')[0] ?? email;
}

function lastActive(value: string | null | undefined): string {
  if (!value) return messages.settings.users.neverActive;
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) return messages.settings.users.neverActive;
  return new Intl.DateTimeFormat(undefined, {
    day: 'numeric',
    month: 'short',
    year: 'numeric',
    timeZone: 'UTC',
  }).format(parsed);
}

function mfaLabel(status: string): string {
  if (status === 'enabled') return messages.settings.users.mfaEnabled;
  if (status === 'required_not_setup') {
    return messages.settings.users.mfaRequiredNotSetUp;
  }
  return messages.settings.users.mfaNotSetUp;
}

/** MFA badge tone — prototype `mfaB()`: on → ok, required → warn, otherwise
    the plain badge (the API only reports `required_not_setup` when the policy
    is on and the role is privileged, so no policy check is needed here). */
function mfaTone(status: string): string {
  if (status === 'enabled') return 'badge ok';
  if (status === 'required_not_setup') return 'badge warn';
  return 'badge';
}

function statusLabel(status: string): string {
  const value = status.toLowerCase();
  if (value === 'active') return messages.settings.users.statusActive;
  if (value === 'invited') return messages.settings.users.statusInvited;
  if (value === 'inactive') return messages.settings.users.statusInactive;
  return status;
}

function errorDetail(error: unknown): string {
  if (typeof error !== 'object' || error === null || !('detail' in error)) return '';
  const detail = (error as { detail?: unknown }).detail;
  return typeof detail === 'string' ? detail : '';
}

export function PaneUsers({ user, permissions }: PaneUsersProps) {
  void user;
  void permissions;
  const [users, setUsers] = useState<UserRow[]>([]);
  const [seatLimit, setSeatLimit] = useState<number | null>(null);
  const [seatUsage, setSeatUsage] = useState<number | null>(null);
  const [roleLimits, setRoleLimits] = useState<Record<string, number>>({});
  const [roleChangeSeconds, setRoleChangeSeconds] = useState(60);
  const [loading, setLoading] = useState(true);
  const [menuFor, setMenuFor] = useState<string | null>(null);
  const [menuPos, setMenuPos] = useState<{
    top: number;
    left: number;
    triggerTop: number;
  } | null>(null);
  const menuRef = useRef<HTMLDivElement | null>(null);

  // The prototype always paints the popup 4px under its trigger, even when
  // that lands below the fold — its lower-row popups are unreachable at every
  // width. A fixed popup below the viewport can't be scrolled into view, so
  // once the menu has rendered we measure it and flip it above the trigger
  // (or clamp it to the viewport) whenever the prototype's own placement
  // would overflow. Placement parity is asserted only where the prototype's
  // rule stays on-screen (see settings-panes-parity.spec.ts).
  useLayoutEffect(() => {
    if (!menuFor || !menuPos || !menuRef.current) return;
    const menu = menuRef.current;
    const height = menu.offsetHeight;
    if (menuPos.top + height <= window.innerHeight) return;
    const above = menuPos.triggerTop - 4 - height;
    const top =
      above >= 8 ? above : Math.max(8, window.innerHeight - height);
    if (top !== menuPos.top) setMenuPos({ ...menuPos, top });
  }, [menuFor, menuPos]);
  const [dialog, setDialog] = useState<DialogState | null>(null);
  const [dialogEmail, setDialogEmail] = useState('');
  const [dialogRole, setDialogRole] = useState('');
  const [dialogError, setDialogError] = useState<string | null>(null);
  const [toast, setToast] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  const load = useCallback(async () => {
    const result = await api.GET('/users');
    let list: UserList | null = result.data ?? null;
    if (!list) {
      const seeded = devMockUsers();
      if (seeded) {
        list = {
          contract_version: 1,
          items: seeded.users,
          role_limits: seeded.role_limits,
          seat_limit: seeded.seat_limit,
          seat_usage: seeded.users.length,
          role_change_propagation_seconds: seeded.role_change_propagation_seconds,
        };
      }
    }
    if (list) {
      setUsers(list.items);
      setSeatLimit(list.seat_limit);
      setSeatUsage(list.seat_usage);
      setRoleLimits(list.role_limits);
      setRoleChangeSeconds(list.role_change_propagation_seconds ?? 60);
      setActionError(null);
    } else {
      setUsers([]);
      setSeatUsage(null);
      setActionError(messages.results.temporarilyUnavailable);
    }
  }, []);

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect
    void load().finally(() => setLoading(false));
  }, [load]);

  // The row menu closes the way prototype `menu()` closes: any click that is
  // not the trigger or the popup, and Escape — Esc closes overlays per
  // UI_STANDARDS §11. Scroll-close is deliberately not copied: at 640px the
  // table collapses to cards, so a popup on a lower row opens below the fold
  // and closing on scroll would make it unusable (you must scroll to reach
  // it). The popup is `position: fixed` and rendered outside the table's
  // overflow, so nothing but the viewport can clip it. Clicks inside the
  // popup itself must be exempt: React attaches its listeners at the
  // document, so `stopPropagation` in the popup's onClick cannot keep a
  // sibling document listener from seeing the click — and the menu has to
  // stay open (with its items disabled) while a row request is in flight.
  useEffect(() => {
    if (!menuFor) return;
    const close = (event: MouseEvent) => {
      const target = event.target as HTMLElement | null;
      if (!target) return;
      if (menuRef.current?.contains(target)) return;
      if (target.closest('[aria-haspopup="menu"]')) return;
      setMenuFor(null);
    };
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setMenuFor(null);
    };
    document.addEventListener('click', close);
    document.addEventListener('keydown', onKeyDown);
    return () => {
      document.removeEventListener('click', close);
      document.removeEventListener('keydown', onKeyDown);
    };
  }, [menuFor]);

  const runAction = useCallback(async (action: () => Promise<void>) => {
    setSaving(true);
    setToast(null);
    setActionError(null);
    try {
      await action();
    } catch {
      setActionError(messages.results.temporarilyUnavailable);
    } finally {
      setSaving(false);
      setMenuFor(null);
    }
  }, []);

  const closeDialog = useCallback(() => {
    setDialog(null);
    setDialogError(null);
    setDialogEmail('');
    setDialogRole('');
  }, []);

  const openInvite = useCallback(() => {
    setDialogEmail('');
    setDialogRole('');
    setDialogError(null);
    setDialog({ kind: 'invite' });
    setMenuFor(null);
  }, []);

  const openRowAction = useCallback((kind: DialogState['kind'], row: UserRow) => {
    setDialogEmail(row.email);
    setDialogRole(row.role);
    setDialogError(null);
    setDialog({ kind, row });
    setMenuFor(null);
  }, []);

  const submitInvite = useCallback(() => {
    const email = dialogEmail.trim();
    const role = dialogRole;
    if (!email || !role) return;
    void runAction(async () => {
      const result = await api.POST('/users', { body: { email, role } });
      if (result.response.ok && result.data) {
        await load();
        setToast(messages.settings.users.inviteSent(email));
        closeDialog();
        return;
      }
      const detail = errorDetail(result.error);
      if (detail.startsWith('Maximum seat limit')) {
        setDialogError(messages.settings.users.maxReached);
      } else if (detail.startsWith('Role limit')) {
        setDialogError(
          messages.settings.users.roleFull(roleDisplayName(null, role)),
        );
      } else {
        setDialogError(messages.results.temporarilyUnavailable);
      }
    });
  }, [closeDialog, dialogEmail, dialogRole, load, runAction]);

  const submitEdit = useCallback(
    (row: UserRow) => {
      const email = dialogEmail.trim();
      const role = dialogRole;
      const emailChanged = email !== row.email;
      const roleChanged = role !== row.role;
      if (!emailChanged && !roleChanged) {
        setToast(messages.settings.users.noChanges);
        closeDialog();
        return;
      }
      const body: UpdateBody = {};
      if (emailChanged) body.email = email;
      if (roleChanged) body.role = role;
      void runAction(async () => {
        const result = await api.PATCH('/users/{user_id}', {
          params: { path: { user_id: row.user_id } },
          body,
        });
        if (result.response.ok && result.data) {
          await load();
          setToast(
            roleChanged
              ? messages.settings.users.roleChangeTakesEffect(roleChangeSeconds)
              : messages.settings.users.emailUpdatedUsers,
          );
          closeDialog();
          return;
        }
        setDialogError(messages.results.temporarilyUnavailable);
      });
    },
    [closeDialog, dialogEmail, dialogRole, load, roleChangeSeconds, runAction],
  );

  const submitResetMfa = useCallback(
    (row: UserRow) => {
      void runAction(async () => {
        const result = await api.POST('/users/{user_id}/reset-mfa', {
          params: { path: { user_id: row.user_id } },
        });
        if (result.response.ok) {
          await load();
          setToast(messages.settings.users.mfaReset(shortName(row.email)));
          closeDialog();
          return;
        }
        setDialogError(messages.results.temporarilyUnavailable);
      });
    },
    [closeDialog, load, runAction],
  );

  const resendInvite = useCallback(
    (row: UserRow) => {
      void runAction(async () => {
        const result = await api.POST('/users/{user_id}/resend-invite', {
          params: { path: { user_id: row.user_id } },
        });
        if (result.response.ok) {
          await load();
          setToast(messages.settings.users.inviteResent(row.email));
          return;
        }
        setActionError(messages.results.temporarilyUnavailable);
      });
    },
    [load, runAction],
  );

  const deactivate = useCallback(
    (row: UserRow) => {
      void runAction(async () => {
        const result = await api.DELETE('/users/{user_id}', {
          params: { path: { user_id: row.user_id } },
        });
        if (result.response.ok) {
          await load();
          setToast(messages.settings.users.userDeactivated);
          closeDialog();
          return;
        }
        setDialogError(messages.results.temporarilyUnavailable);
      });
    },
    [closeDialog, load, runAction],
  );

  const reactivate = useCallback(
    (row: UserRow) => {
      void runAction(async () => {
        const result = await api.PATCH('/users/{user_id}', {
          params: { path: { user_id: row.user_id } },
          body: { status: 'active' },
        });
        if (result.response.ok && result.data) {
          await load();
          setToast(messages.settings.users.userReactivated);
          closeDialog();
          return;
        }
        setDialogError(messages.results.temporarilyUnavailable);
      });
    },
    [closeDialog, load, runAction],
  );

  const permanentlyDelete = useCallback(
    (row: UserRow) => {
      void runAction(async () => {
        const result = await api.DELETE('/users/{user_id}/permanent', {
          params: { path: { user_id: row.user_id } },
        });
        if (result.response.ok) {
          await load();
          setToast(messages.settings.users.userDeleted);
          closeDialog();
          return;
        }
        setDialogError(
          errorDetail(result.error) || messages.results.temporarilyUnavailable,
        );
      });
    },
    [closeDialog, load, runAction],
  );

  const currentUserId = users.find((u) => u.is_current_user)?.user_id ?? '';
  // The API owns the seat count: the list it returns and the limit it enforces
  // must agree, so never re-derive usage from the rows this pane happens to hold.
  const usage = seatUsage ?? users.length;
  const seatFull = seatLimit !== null && usage >= seatLimit;
  const roleCount = (role: string) => users.filter((u) => u.role === role).length;

  if (loading) {
    return (
      <div className="flex flex-col gap-4">
        <p className="text-sm text-muted">{messages.settings.users.title}</p>
        <div className="h-24 rounded-md bg-subtle" />
      </div>
    );
  }

  return (
    <>
      <div className="ph">
        <div>
          <h2>{messages.settings.users.title}</h2>
          <p className="d">
            {usage}
            {seatLimit !== null ? ` of ${seatLimit} users` : ' users'}
            {seatFull && <span>{messages.settings.users.maxReached}</span>}
          </p>
        </div>
        <Button variant="primary" onClick={openInvite} disabled={seatFull || saving}>
          {messages.settings.users.invite}
        </Button>
      </div>

      <div className="seats">
        {ROLE_ORDER.map((role) => (
          <div key={role} className="seat">
            {roleDisplayName(null, role)}
            <b className="num">
              {roleCount(role)} of {roleLimits[role] ?? 0}
            </b>
          </div>
        ))}
      </div>

      <div className="card" style={{ padding: 'var(--s4)' }}>
        <div className="pol">
          <div>
            {/* prototype/settings.html paints this title at 600, not the
                user-agent bold that a bare <b> inherits. */}
            <b style={{ fontWeight: 600 }}>{messages.settings.users.mfaRequire}</b>
            <p className="d">{messages.settings.users.mfaDescription}</p>
          </div>
          <button
            className="sw"
            role="switch"
            aria-checked="true"
            aria-label={messages.settings.users.mfaToggle}
          />
        </div>
      </div>

      {actionError && !dialog && (
        <div role="alert" className="text-sm text-negative">
          {actionError}
        </div>
      )}

      <div className="tw cards">
        <table>
          <thead>
            <tr>
              <th scope="col">{messages.settings.users.tableUser}</th>
              <th scope="col">{messages.settings.users.tableRole}</th>
              <th scope="col">{messages.settings.users.tableMfa}</th>
              <th scope="col">{messages.settings.users.tableStatus}</th>
              <th scope="col">{messages.settings.users.tableLastActive}</th>
              <th scope="col">
                <span className="sr-only">{messages.settings.users.actions}</span>
              </th>
            </tr>
          </thead>
          <tbody>
            {users.length === 0 ? (
              <tr>
                <td colSpan={6} className="text-muted text-center">
                  {actionError ?? messages.results.temporarilyUnavailable}
                </td>
              </tr>
            ) : (
              users.map((row) => {
                const isSelf = row.user_id === currentUserId;
                const status = statusLabel(row.status);
                const displayName = row.name || shortName(row.email);
                return (
                  <tr key={row.user_id}>
                    <td className="u k-t">
                      <b>
                        {displayName}
                        {isSelf && ' '}
                        {isSelf && <span className="badge">{messages.settings.users.you}</span>}
                      </b>
                      <span>{row.email}</span>
                    </td>
                    <td data-l={messages.settings.users.tableRole}>
                      {roleDisplayName(row.role_name, row.role)}
                    </td>
                    <td data-l={messages.settings.users.tableMfa}>
                      <span className={mfaTone(row.mfa_status)}>{mfaLabel(row.mfa_status)}</span>
                    </td>
                    <td data-l={messages.settings.users.tableStatus}>
                      <span
                        className={`badge ${
                          row.status.toLowerCase() === 'active' ? 'ok' : 'info'
                        }`}
                      >
                        {status}
                      </span>
                    </td>
                    <td
                      className="whitespace-nowrap"
                      data-l={messages.settings.users.tableLastActive}
                    >
                      {lastActive(row.last_active)}
                    </td>
                    <td className="k-x">
                      <div className="relative">
                        <button
                          className="ib"
                          aria-haspopup="menu"
                          aria-expanded={menuFor === row.user_id}
                          aria-label={messages.settings.users.actions}
                          onClick={(event) => {
                            event.stopPropagation();
                            const opening = menuFor !== row.user_id;
                            if (opening) {
                              const rect = event.currentTarget.getBoundingClientRect();
                              // prototype `menu()`: 4px under the trigger and
                              // right-aligned 190px in (floor 8px), so a row
                              // near the viewport edge never pushes it out.
                              // `triggerTop` lets the layout effect above flip
                              // the popup when that placement falls below the
                              // fold (the prototype never repositions, which
                              // leaves its lower-row popups unreachable).
                              setMenuPos({
                                top: rect.bottom + 4,
                                left: Math.max(8, rect.right - 190),
                                triggerTop: rect.top,
                              });
                            }
                            setMenuFor(opening ? row.user_id : null);
                          }}
                        >
                          <svg className="i" width="16" height="16" viewBox="0 0 24 24">
                            <circle cx="5" cy="12" r="1" />
                            <circle cx="12" cy="12" r="1" />
                            <circle cx="19" cy="12" r="1" />
                          </svg>
                        </button>
                        {menuFor === row.user_id && menuPos && (
                          <div
                            ref={menuRef}
                            role="menu"
                            style={{ top: menuPos.top, left: menuPos.left }}
                            className="menu text-sm"
                            onClick={(event) => event.stopPropagation()}
                          >
                            <button
                              type="button"
                              role="menuitem"
                              disabled={saving}
                              className="block w-full rounded px-3 py-2 text-left hover:bg-subtle disabled:opacity-50"
                              onClick={() => openRowAction('edit', row)}
                            >
                              {messages.settings.users.editUser}
                            </button>
                            <button
                              type="button"
                              role="menuitem"
                              disabled={saving || row.mfa_status !== 'enabled'}
                              className="block w-full rounded px-3 py-2 text-left hover:bg-subtle disabled:opacity-50"
                              onClick={() => openRowAction('reset-mfa', row)}
                            >
                              {messages.settings.users.resetMfa}
                            </button>
                            {row.status.toLowerCase() === 'invited' && (
                              <button
                                type="button"
                                role="menuitem"
                                disabled={saving}
                                className="block w-full rounded px-3 py-2 text-left hover:bg-subtle disabled:opacity-50"
                                onClick={() => resendInvite(row)}
                              >
                                {messages.settings.users.resendInvite}
                              </button>
                            )}
                            {!isSelf && (
                              <button
                                type="button"
                                role="menuitem"
                                disabled={saving}
                                className="block w-full rounded px-3 py-2 text-left hover:bg-subtle disabled:opacity-50"
                                onClick={() =>
                                  openRowAction(
                                    row.status.toLowerCase() === 'inactive'
                                      ? 'reactivate'
                                      : 'deactivate',
                                    row,
                                  )
                                }
                              >
                                {row.status.toLowerCase() === 'inactive'
                                  ? messages.settings.users.reactivate
                                  : messages.settings.users.deactivate}
                              </button>
                            )}
                            {!isSelf && row.status.toLowerCase() === 'inactive' && (
                              <button
                                type="button"
                                role="menuitem"
                                disabled={saving}
                                className="block w-full rounded px-3 py-2 text-left text-negative hover:bg-subtle disabled:opacity-50"
                                onClick={() => openRowAction('delete', row)}
                              >
                                {messages.settings.users.deleteUser}
                              </button>
                            )}
                          </div>
                        )}
                      </div>
                    </td>
                  </tr>
                );
              })
            )}
          </tbody>
        </table>
      </div>

      <p className="hint">{messages.settings.users.roleChanges(roleChangeSeconds)}</p>

      {dialog && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center"
          role="dialog"
          aria-modal="true"
        >
          <div className="fixed inset-0 bg-inverse/35" onClick={closeDialog} />
          <div className="relative bg-surface border border-border-subtle rounded-lg p-6 w-full max-w-md shadow-popover">
            <h2 className="text-lg font-semibold">
              {dialog.kind === 'invite'
                ? messages.settings.users.confirmInviteTitle
                : dialog.kind === 'edit'
                  ? messages.settings.users.confirmEditTitle
                  : dialog.kind === 'reset-mfa'
                    ? messages.settings.users.resetMfaTitle
                    : dialog.kind === 'deactivate'
                      ? messages.settings.users.deactivateTitle
                      : dialog.kind === 'reactivate'
                        ? messages.settings.users.reactivateTitle
                        : messages.settings.users.deleteTitle}
            </h2>

            {(dialog.kind === 'invite' || dialog.kind === 'edit') && (
              <div className="mt-4 space-y-4">
                <div className="field">
                  <label>
                    {dialog.kind === 'invite'
                      ? messages.settings.users.inviteEmailLabel
                      : messages.settings.users.editEmailLabel}
                  </label>
                  <Input
                    type="email"
                    value={dialogEmail}
                    onChange={(event) => setDialogEmail(event.target.value)}
                    placeholder={messages.settings.users.emailPlaceholder}
                    disabled={saving}
                  />
                </div>
                <div className="field">
                  <label>
                    {dialog.kind === 'invite'
                      ? messages.settings.users.inviteRoleLabel
                      : messages.settings.users.editRoleLabel}
                  </label>
                  <Select
                    value={dialogRole}
                    onValueChange={setDialogRole}
                    disabled={saving || (dialog.kind === 'edit' && dialog.row.user_id === currentUserId)}
                  >
                    {ROLE_ORDER.map((role) => (
                      <option key={role} value={role}>
                        {roleDisplayName(null, role)}
                      </option>
                    ))}
                  </Select>
                  {dialog.kind === 'edit' && dialog.row.user_id === currentUserId && (
                    <span className="hint">{messages.settings.users.cannotChangeOwnRole}</span>
                  )}
                </div>
              </div>
            )}

            {dialog.kind === 'reset-mfa' && (
              <p className="mt-4">
                {messages.settings.users.resetMfaBody.replace(
                  '{name}',
                  shortName(dialog.row.email),
                )}
              </p>
            )}
            {dialog.kind === 'deactivate' && (
              <p className="mt-4">
                {messages.settings.users.deactivateBody(
                  shortName(dialog.row.email),
                  roleChangeSeconds,
                )}
              </p>
            )}
            {dialog.kind === 'reactivate' && (
              <p className="mt-4">
                {messages.settings.users.reactivateBody.replace(
                  '{name}',
                  shortName(dialog.row.email),
                )}
              </p>
            )}
            {dialog.kind === 'delete' && (
              <p className="mt-4">
                {messages.settings.users.deleteBody.replace(
                  '{name}',
                  shortName(dialog.row.email),
                )}
              </p>
            )}

            {dialogError && (
              <p role="alert" className="mt-4 text-sm text-negative">
                {dialogError}
              </p>
            )}

            <div className="actions mt-6">
              <Button variant="secondary" onClick={closeDialog} disabled={saving}>
                {messages.settings.profile.cancel}
              </Button>
              <Button
                variant={
                  dialog.kind === 'deactivate' || dialog.kind === 'delete'
                    ? 'destructive'
                    : 'primary'
                }
                disabled={saving}
                onClick={() => {
                  if (dialog.kind === 'invite') submitInvite();
                  else if (dialog.kind === 'edit') submitEdit(dialog.row);
                  else if (dialog.kind === 'reset-mfa') submitResetMfa(dialog.row);
                  else if (dialog.kind === 'deactivate') deactivate(dialog.row);
                  else if (dialog.kind === 'reactivate') reactivate(dialog.row);
                  else permanentlyDelete(dialog.row);
                }}
              >
                {dialog.kind === 'invite'
                  ? messages.settings.users.confirmInviteOk
                  : dialog.kind === 'edit'
                    ? messages.settings.users.confirmEditOk
                    : dialog.kind === 'reset-mfa'
                      ? messages.settings.users.resetMfaOk
                      : dialog.kind === 'deactivate'
                        ? messages.settings.users.deactivateOk
                        : dialog.kind === 'reactivate'
                          ? messages.settings.users.reactivateOk
                          : messages.settings.users.deleteOk}
              </Button>
            </div>
          </div>
        </div>
      )}

      {toast && (
        <div role="status" aria-live="polite" className="saved on">
          <svg className="i" width="16" height="16" viewBox="0 0 24 24">
            <path d="m5 12 5 5 9-10" />
          </svg>
          {toast}
        </div>
      )}
    </>
  );
}
