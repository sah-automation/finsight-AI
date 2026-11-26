'use client';

import { useCallback, useEffect, useRef, useState } from 'react';

import type { CurrentUser } from '@/lib/auth/current-user';
import { cn } from '@/lib/cn';
import { messages } from '@/lib/messages';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';

type CurrentUserWithMeta = CurrentUser & { name?: string; email?: string };

const EMAIL_RE = /^[^@\s]+@[^@\s]+\.[^@\s]+$/;

export interface PaneProfileProps {
  user: CurrentUser;
  permissions: readonly string[];
}

export function PaneProfile({
  user,
  permissions,
}: PaneProfileProps) {
  void permissions;
  const meta = user as unknown as CurrentUserWithMeta;
  const [name, setName] = useState(meta.name ?? '');
  const [email, setEmail] = useState(meta.email ?? '');
  const [dirtyAvatar, setDirtyAvatar] = useState<string | null | undefined>(
    undefined,
  );
  const [showCode, setShowCode] = useState(false);
  const [code, setCode] = useState('');
  const [saving, setSaving] = useState(false);
  const [badName, setBadName] = useState(false);
  const [badEmail, setBadEmail] = useState(false);
  const [toast, setToast] = useState<string | null>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);

  const initials = useCallback(
    (n: string) => n.split(' ').map((x) => x[0]).slice(0, 2).join('').toUpperCase(),
    [],
  );

  const isDirty =
    name !== (meta.name ?? '') ||
    email !== (meta.email ?? '') ||
    dirtyAvatar !== undefined;

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect
    setName(meta.name ?? '');
    setEmail(meta.email ?? '');
    setDirtyAvatar(undefined);
    setShowCode(false);
    setCode('');
    setBadName(false);
    setBadEmail(false);
  }, [user, meta.name, meta.email]);

  const handleAvatarChange = useCallback(
    (e: React.ChangeEvent<HTMLInputElement>) => {
      const file = e.target.files?.[0];
      if (!file) return;
      if (
        !['image/png', 'image/jpeg'].includes(file.type) ||
        file.size > 2 * 1024 * 1024
      ) {
        return;
      }
      const reader = new FileReader();
      reader.onload = () => {
        setDirtyAvatar(reader.result as string);
      };
      reader.readAsDataURL(file);
    },
    [],
  );

  const handleRemoveAvatar = useCallback(() => {
    setDirtyAvatar(null);
  }, []);

  const handleSave = useCallback(() => {
    const n = name.trim();
    const e = email.trim();
    setBadName(!n);
    setBadEmail(!EMAIL_RE.test(e));
    if (!n || !EMAIL_RE.test(e)) return;

    setSaving(true);
    setTimeout(() => {
      setSaving(false);
      if (e !== (meta.email ?? '')) {
        setShowCode(true);
        setToast(messages.settings.profile.weSentCode(e));
      } else {
        setToast(messages.settings.profile.profileSaved);
      }
    }, 400);
  }, [name, email, meta.email]);

  const handleVerifyCode = useCallback(() => {
    const ok = /^\d{6}$/.test(code);
    if (!ok) return;
    setToast(messages.settings.profile.emailUpdated);
    setShowCode(false);
    setCode('');
  }, [code]);

  return (
    <div className="space-y-6">
      <div className="flex items-center gap-4">
        <span className="avbig">
          {dirtyAvatar ? (
            // The avatar is a local object URL from the file picker, which
            // next/image cannot optimise, so a plain img is correct here.
            // eslint-disable-next-line @next/next/no-img-element
            <img alt="" src={dirtyAvatar} />
          ) : (
            initials((name ?? '') || (meta.name ?? ''))
          )}
        </span>
        <div className="flex gap-0.5 flex-wrap">
          <Button
            variant="secondary"
            onClick={() => fileInputRef.current?.click()}
          >
            {messages.settings.profile.changePhoto}
          </Button>
          <Button
            variant="secondary"
            onClick={handleRemoveAvatar}
            disabled={dirtyAvatar === null || dirtyAvatar === undefined}
          >
            {messages.settings.profile.remove}
          </Button>
          <input
            ref={fileInputRef}
            type="file"
            accept="image/png,image/jpeg"
            className="sr-only"
            onChange={handleAvatarChange}
          />
        </div>
      </div>

      <p className="hint">{messages.settings.profile.hint}</p>

      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        <div className="field">
          <label htmlFor="profile-name">{messages.settings.profile.fullName}</label>
          <Input
            id="profile-name"
            value={name}
            onChange={(e) => setName(e.target.value)}
            className={cn(badName && 'border-negative')}
          />
          {badName && <span className="err">{messages.settings.profile.enterName}</span>}
        </div>
        <div className="field">
          <label htmlFor="profile-email">{messages.settings.profile.email}</label>
          <Input
            id="profile-email"
            type="email"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            className={cn(badEmail && 'border-negative')}
          />
          <span className="hint">
            Changing it sends a verification code to the new address.
          </span>
          {badEmail && (
            <span className="err">{messages.settings.profile.enterValidEmail}</span>
          )}
        </div>
        <div className="field">
          <label>{messages.settings.profile.company}</label>
          <Input
            value={user.company_name}
            readOnly
            aria-readonly="true"
          />
        </div>
        <div className="field">
          <label>{messages.settings.profile.role}</label>
          <Input
            value={user.role_name ?? user.role}
            readOnly
            aria-readonly="true"
          />
        </div>
      </div>

      <p className="lock">
        <svg className="i" width="16" height="16">
          <rect x="5" y="11" width="14" height="10" rx="2" />
          <path d="M8 11V7a4 4 0 0 1 8 0v4" />
        </svg>
        {messages.settings.profile.lockLine}
      </p>

      <div
        className={cn('code', showCode ? 'on' : '')}
        data-show={showCode ? 'on' : undefined}
      >
        <div className="field flex-1 max-w-[220px]">
          <label htmlFor="profile-code">
            {messages.settings.profile.verificationCode}
          </label>
          <Input
            id="profile-code"
            inputMode="numeric"
            maxLength={6}
            placeholder="6 digits"
            value={code}
            onChange={(e) => {
              setCode(e.target.value);
            }}
          />
          <span id="profile-code-error" className="err">
            {messages.settings.profile.enterCode}
          </span>
        </div>
        <Button
          variant="primary"
          onClick={handleVerifyCode}
          disabled={saving}
        >
          {messages.settings.profile.verifyEmail}
        </Button>
      </div>

      <div className="actions">
        <Button variant="secondary" onClick={() => {
          setName(meta.name ?? '');
          setEmail(meta.email ?? '');
          setDirtyAvatar(undefined);
          setShowCode(false);
        }}>
          {messages.settings.profile.cancel}
        </Button>
        <Button
          variant="primary"
          onClick={handleSave}
          disabled={!isDirty || saving}
        >
          {saving ? 'Saving...' : messages.settings.profile.saveChanges}
        </Button>
      </div>

      {toast && (
        <div role="status" aria-live="polite" className="saved on">
          <svg className="i" width="16" height="16">
            <path d="m5 12 5 5 9-10" />
          </svg>
          {toast}
        </div>
      )}
    </div>
  );
}
