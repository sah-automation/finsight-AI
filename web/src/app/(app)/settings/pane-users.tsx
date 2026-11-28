'use client';

import { useCallback, useEffect, useState } from 'react';

import type { CurrentUser } from '@/lib/auth/current-user';
import { API_BASE_PATH } from '@/lib/api/client';
import { messages } from '@/lib/messages';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Select } from '@/components/ui/select';
import { devMockUsers } from '@/lib/dev-mock-dashboard';

export interface PaneUsersProps {
  user: CurrentUser;
  permissions: readonly string[];
}

interface UserRow {
  user_id: string;
  email: string;
  role: string;
  role_name: string;
  mfa_status: string;
  status: string;
  last_active?: string | null;
  is_current_user: boolean;
}

interface SeededUsers {
  users: UserRow[];
  seat_limit: number;
  role_limits: Record<string, number>;
}

const ROLE_ORDER = [
  'executive_leadership',
  'corporate_finance_planners',
  'audit_compliance',
  'system_admin',
];

const ROLE_DISPLAY: Record<string, string> = {
  system_admin: 'System Admin',
  executive_leadership: 'Executive Leadership',
  corporate_finance_planners: 'Corporate Finance & Planners',
  audit_compliance: 'Audit & Compliance',
};

export function PaneUsers({
  user,
  permissions,
}: PaneUsersProps) {
  void user;
  void permissions;
  const [users, setUsers] = useState<UserRow[]>([]);
  const [seatLimit, setSeatLimit] = useState<number | null>(null);
  const [roleLimits, setRoleLimits] = useState<Record<string, number>>({});
  const [loading, setLoading] = useState(true);
  const [inviteOpen, setInviteOpen] = useState(false);
  const [inviteEmail, setInviteEmail] = useState('');
  const [inviteRole, setInviteRole] = useState('');
  const [toast, setToast] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  const currentUserId = users.find((u) => u.is_current_user)?.user_id ?? '';

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const response = await fetch(`${API_BASE_PATH}/users`, {
        method: 'GET',
        credentials: 'same-origin',
        headers: { Accept: 'application/json' },
      });
      if (!response.ok) throw new Error('failed');
      const body = (await response.json()) as {
        contract_version: number;
        items: UserRow[];
        seat_limit: number;
        seat_usage: number;
        role_limits: Record<string, number>;
      };
      setUsers(body.items);
      setSeatLimit(body.seat_limit);
      setRoleLimits(body.role_limits);
    } catch {
      const seeded = devMockUsers() as SeededUsers | null;
      if (seeded) {
        setUsers(seeded.users);
        setSeatLimit(seeded.seat_limit);
        setRoleLimits(seeded.role_limits);
      }
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect
    void load();
  }, [load]);

  const roleCount = (role: string) => users.filter((u) => u.role === role).length;

  const handleInvite = async () => {
    if (!inviteEmail || !inviteRole) return;
    setSaving(true);
    try {
      // PATCH /users/{user_id} not yet implemented; optimistic add
      setUsers((prev) => [
        ...prev,
        {
          user_id: `inv-${Date.now()}`,
          email: inviteEmail,
          role: inviteRole,
          role_name: ROLE_DISPLAY[inviteRole] ?? inviteRole,
          mfa_status: 'not_set_up',
          status: 'Invited',
          last_active: 'Never',
          is_current_user: false,
        },
      ]);
      setToast(messages.settings.users.inviteSent(inviteEmail));
      setInviteOpen(false);
      setInviteEmail('');
      setInviteRole('');
    } catch {
      // Invite is optimistic; no server call yet, so nothing to roll back.
    } finally {
      setSaving(false);
    }
  };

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
            {users.length}
            {seatLimit !== null ? ` of ${seatLimit} users` : ' users'}
            {seatLimit !== null && users.length >= seatLimit && (
              <span className="hidden">{messages.settings.users.maxReached}</span>
            )}
          </p>
        </div>
        <Button
          variant="primary"
          onClick={() => setInviteOpen(true)}
          disabled={seatLimit !== null && users.length >= seatLimit}
        >
          {messages.settings.users.invite}
        </Button>
      </div>

      <div className="seats">
        {ROLE_ORDER.map((role) => {
          const count = roleCount(role);
          const limit = roleLimits[role] ?? 0;
          return (
            <div key={role} className="seat">
              {ROLE_DISPLAY[role]}
              <b className="num">{count} of {limit}</b>
            </div>
          );
        })}
      </div>

      <div className="card" style={{ padding: 'var(--s4)' }}>
        <div className="pol">
          <div>
            <b>
              {messages.settings.users.mfaRequire}
            </b>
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

      <div className="tw">
        <table>
          <thead>
            <tr>
              <th scope="col">{messages.settings.users.tableUser}</th>
              <th scope="col">{messages.settings.users.tableRole}</th>
              <th scope="col">{messages.settings.users.tableMfa}</th>
              <th scope="col">{messages.settings.users.tableStatus}</th>
              <th scope="col">{messages.settings.users.tableLastActive}</th>
              <th scope="col"><span className="sr-only">Actions</span></th>
            </tr>
          </thead>
          <tbody>
            {users.map((u) => {
              const isSelf = u.user_id === currentUserId;
              const mfaBadge =
                u.mfa_status === 'enabled'
                  ? messages.settings.users.mfaEnabled
                  : u.mfa_status === 'required_not_setup'
                    ? messages.settings.users.mfaRequiredNotSetUp
                    : messages.settings.users.mfaNotSetUp;
              const statusBadge =
                u.status === 'Active'
                  ? 'Active'
                  : u.status === 'Invited'
                    ? 'Invited'
                    : u.status;
              return (
                <tr key={u.user_id}>
                  <td className="u">
                    <b>
                      {u.email.split('@')[0]}
                      {isSelf && ' '}
                      {isSelf && (
                        <span className="badge ok">You</span>
                      )}
                    </b>
                    <span>{u.email}</span>
                  </td>
                  <td>{ROLE_DISPLAY[u.role] ?? u.role}</td>
                  <td>{mfaBadge}</td>
                  <td>
                    <span className={`badge ${statusBadge === 'Active' ? 'ok' : 'info'}`}>
                      {statusBadge}
                    </span>
                  </td>
                  <td>{u.last_active ?? 'Never'}</td>
                  <td>
                    <button
                      className="ib"
                      aria-haspopup="menu"
                      aria-label="Actions"
                      onClick={(e) => {
                        e.stopPropagation();
                      }}
                    >
                      <svg className="i" width="16" height="16">
                        <circle cx="5" cy="12" r="1" />
                        <circle cx="12" cy="12" r="1" />
                        <circle cx="19" cy="12" r="1" />
                      </svg>
                    </button>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>

      <p className="hint">{messages.settings.users.roleChanges}</p>

      {inviteOpen && (
        <DialogInvite
          email={inviteEmail}
          role={inviteRole}
          onEmailChange={setInviteEmail}
          onRoleChange={setInviteRole}
          onClose={() => setInviteOpen(false)}
          onInvite={handleInvite}
          saving={saving}
        />
      )}

      {toast && (
        <div role="status" aria-live="polite" className="saved on">
          <svg className="i" width="16" height="16">
            <path d="m5 12 5 5 9-10" />
          </svg>
          {toast}
        </div>
      )}
    </>
  );
}

function DialogInvite({
  email,
  role,
  onEmailChange,
  onRoleChange,
  onClose,
  onInvite,
  saving,
}: {
  email: string;
  role: string;
  onEmailChange: (v: string) => void;
  onRoleChange: (v: string) => void;
  onClose: () => void;
  onInvite: () => void;
  saving: boolean;
}) {
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center" role="dialog" aria-modal="true">
      <div className="fixed inset-0 bg-inverse/35" onClick={onClose} />
      <div className="relative bg-surface border border-border-subtle rounded-lg p-6 w-full max-w-md shadow-pop">
        <h2 className="text-lg font-semibold">{messages.settings.users.confirmInviteTitle}</h2>
        <div className="mt-4 space-y-4">
          <div className="field">
            <label>{messages.settings.users.inviteEmailLabel}</label>
            <Input
              value={email}
              onChange={(e) => onEmailChange(e.target.value)}
              placeholder="name@company.com"
            />
          </div>
          <div className="field">
            <label>{messages.settings.users.inviteRoleLabel}</label>
            <Select
              value={role}
              onValueChange={(v: string) => onRoleChange(v)}
            >
              {ROLE_ORDER.map((r) => (
                <option key={r} value={r}>
                  {ROLE_DISPLAY[r] ?? r}
                </option>
              ))}
            </Select>
          </div>
        </div>
        <div className="actions mt-6">
          <Button variant="secondary" onClick={onClose}>
            {messages.settings.profile.cancel}
          </Button>
          <Button
            variant="primary"
            onClick={onInvite}
            disabled={saving || !email || !role}
          >
            {messages.settings.users.inviteAction}
          </Button>
        </div>
      </div>
    </div>
  );
}
