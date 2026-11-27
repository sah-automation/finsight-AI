'use client';

import { useCallback, useEffect, useMemo, useRef, useState } from 'react';

import type { components } from '@/generated/api';
import type { CurrentUser } from '@/lib/auth/current-user';
import { API_BASE_PATH } from '@/lib/api/client';
import { cn } from '@/lib/cn';
import { messages } from '@/lib/messages';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';

type Profile = components['schemas']['ProfileResponse'];
type PhotoUpload = components['schemas']['PhotoUploadResponse'];

const EMAIL_RE = /^[^@\s]+@[^@\s]+\.[^@\s]+$/;
const CODE_RE = /^\d{6}$/;
const MAX_NAME_LENGTH = 100;
const MAX_PHOTO_BYTES = 2 * 1024 * 1024;
const CONTENT_TYPES = ['image/png', 'image/jpeg'];

const SERVICE_ERROR = 'Profile service is unavailable.';

export interface PaneProfileProps {
  user: CurrentUser;
  permissions: readonly string[];
}

interface StagedPhoto {
  file: File;
  preview: string;
}

/** Reads a plain backend detail without ever echoing a raw provider error. */
async function failure(response: Response): Promise<string> {
  try {
    const body = (await response.json()) as { detail?: unknown };
    if (typeof body.detail === 'string' && body.detail) return body.detail;
  } catch {
    // Keep the plain fallback below when the error body is not JSON.
  }
  return SERVICE_ERROR;
}

export function PaneProfile({ user, permissions }: PaneProfileProps) {
  void permissions;
  const [profile, setProfile] = useState<Profile | null>(null);
  const [loading, setLoading] = useState(true);
  const [name, setName] = useState(user.name ?? '');
  const [email, setEmail] = useState(user.email ?? '');
  const [photoUrl, setPhotoUrl] = useState<string | null>(user.photo ?? null);
  const [stagedPhoto, setStagedPhoto] = useState<StagedPhoto | null | undefined>(undefined);
  const [showCode, setShowCode] = useState(false);
  const [code, setCode] = useState('');
  const [saving, setSaving] = useState(false);
  const [badName, setBadName] = useState(false);
  const [badEmail, setBadEmail] = useState(false);
  const [badCode, setBadCode] = useState(false);
  const [badPhoto, setBadPhoto] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [toast, setToast] = useState<string | null>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);

  const load = useCallback(async (): Promise<Profile> => {
    const response = await fetch(`${API_BASE_PATH}/profile`, {
      method: 'GET',
      credentials: 'same-origin',
      headers: { Accept: 'application/json' },
      cache: 'no-store',
    });
    if (!response.ok) throw new Error(await failure(response));
    const body = (await response.json()) as Profile;
    setProfile(body);
    return body;
  }, []);

  useEffect(() => {
    let active = true;
    const initialise = async () => {
      try {
        const body = await load();
        if (!active) return;
        setName(body.name);
        setEmail(body.email);
        setPhotoUrl(body.photo_url ?? null);
      } catch (caught) {
        if (active) setError(caught instanceof Error ? caught.message : SERVICE_ERROR);
      } finally {
        if (active) setLoading(false);
      }
    };
    void initialise();
    return () => {
      active = false;
    };
  }, [load]);

  const baseline = useMemo(
    () =>
      profile ?? {
        name: user.name ?? '',
        email: user.email ?? '',
        photo_url: user.photo ?? null,
      },
    [profile, user.email, user.name, user.photo],
  );
  const isDirty =
    name !== baseline.name || email !== baseline.email || stagedPhoto !== undefined;

  const initials = useCallback(
    (n: string) => n.split(' ').map((x) => x[0]).slice(0, 2).join('').toUpperCase(),
    [],
  );

  const revert = useCallback(() => {
    setName(baseline.name);
    setEmail(baseline.email);
    setStagedPhoto(undefined);
    setShowCode(false);
    setCode('');
    setBadName(false);
    setBadEmail(false);
    setBadCode(false);
    setBadPhoto(false);
    setError(null);
    setToast(null);
  }, [baseline]);

  const handleAvatarChange = useCallback(
    (event: React.ChangeEvent<HTMLInputElement>) => {
      const file = event.target.files?.[0];
      event.target.value = '';
      if (!file) return;
      if (
        !CONTENT_TYPES.includes(file.type) ||
        file.size <= 0 ||
        file.size > MAX_PHOTO_BYTES
      ) {
        setBadPhoto(true);
        setStagedPhoto(undefined);
        return;
      }
      setBadPhoto(false);
      const reader = new FileReader();
      reader.onload = () => {
        setStagedPhoto({ file, preview: String(reader.result) });
      };
      reader.readAsDataURL(file);
    },
    [],
  );

  const handleRemoveAvatar = useCallback(() => {
    setBadPhoto(false);
    setStagedPhoto(null);
  }, []);

  const commitPhoto = useCallback(async () => {
    if (stagedPhoto === undefined) return;
    if (stagedPhoto === null) {
      const response = await fetch(`${API_BASE_PATH}/profile/photo`, {
        method: 'DELETE',
        credentials: 'same-origin',
        headers: { Accept: 'application/json' },
      });
      if (!response.ok) throw new Error(await failure(response));
      setPhotoUrl(null);
      return;
    }
    const response = await fetch(`${API_BASE_PATH}/profile/photo`, {
      method: 'PUT',
      credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
      body: JSON.stringify({
        content_type: stagedPhoto.file.type,
        size_bytes: stagedPhoto.file.size,
      }),
    });
    if (!response.ok) throw new Error(await failure(response));
    const target = (await response.json()) as PhotoUpload;
    const uploaded = await fetch(target.upload_url, {
      method: 'PUT',
      body: stagedPhoto.file,
      headers: { 'Content-Type': stagedPhoto.file.type },
    });
    if (!uploaded.ok) throw new Error(SERVICE_ERROR);
    const refreshed = await load();
    setPhotoUrl(refreshed.photo_url ?? null);
  }, [load, stagedPhoto]);

  const handleSave = useCallback(async () => {
    const trimmedName = name.trim();
    const trimmedEmail = email.trim();
    const invalidName = !trimmedName || trimmedName.length > MAX_NAME_LENGTH;
    const invalidEmail = !EMAIL_RE.test(trimmedEmail);
    setBadName(invalidName);
    setBadEmail(invalidEmail);
    if (invalidName || invalidEmail) return;

    setSaving(true);
    setError(null);
    setToast(null);
    try {
      if (trimmedName !== baseline.name) {
        const response = await fetch(`${API_BASE_PATH}/profile`, {
          method: 'PATCH',
          credentials: 'same-origin',
          headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
          body: JSON.stringify({ name: trimmedName }),
        });
        if (!response.ok) throw new Error(await failure(response));
      }
      await commitPhoto();
      if (trimmedEmail !== baseline.email) {
        const response = await fetch(`${API_BASE_PATH}/profile/email-change`, {
          method: 'POST',
          credentials: 'same-origin',
          headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
          body: JSON.stringify({ email: trimmedEmail }),
        });
        if (!response.ok) throw new Error(await failure(response));
        setShowCode(true);
        setCode('');
        setBadCode(false);
        setToast(messages.settings.profile.weSentCode(trimmedEmail));
        return;
      }
      const refreshed = await load();
      setName(refreshed.name);
      setStagedPhoto(undefined);
      setToast(messages.settings.profile.profileSaved);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : SERVICE_ERROR);
    } finally {
      setSaving(false);
    }
  }, [baseline, commitPhoto, email, load, name]);

  const handleVerifyCode = useCallback(async () => {
    const trimmed = code.trim();
    setBadCode(!CODE_RE.test(trimmed));
    if (!CODE_RE.test(trimmed)) return;
    setSaving(true);
    setError(null);
    setToast(null);
    try {
      const response = await fetch(`${API_BASE_PATH}/profile/email-verify`, {
        method: 'POST',
        credentials: 'same-origin',
        headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
        body: JSON.stringify({ code: trimmed }),
      });
      if (!response.ok) throw new Error(await failure(response));
      const refreshed = await load();
      setName(refreshed.name);
      setEmail(refreshed.email);
      setShowCode(false);
      setCode('');
      setToast(messages.settings.profile.emailUpdated);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : SERVICE_ERROR);
      setBadCode(true);
    } finally {
      setSaving(false);
    }
  }, [code, load]);

  const avatar = stagedPhoto ? stagedPhoto.preview : photoUrl;
  const hasPhoto = stagedPhoto !== null && (stagedPhoto?.preview ?? photoUrl) !== null;

  return (
    <div className="space-y-6">
      <div className="flex items-center gap-4">
        <span className="avbig">
          {avatar ? (
            // A data URL from the file picker or a short-lived object URL;
            // next/image cannot optimise either, so a plain img is correct.
            // eslint-disable-next-line @next/next/no-img-element
            <img alt="" src={avatar} />
          ) : (
            initials((name ?? '') || (profile?.name ?? user.name ?? ''))
          )}
        </span>
        <div className="flex gap-0.5 flex-wrap">
          <Button
            variant="secondary"
            onClick={() => fileInputRef.current?.click()}
            disabled={loading || saving}
          >
            {messages.settings.profile.changePhoto}
          </Button>
          <Button
            variant="secondary"
            onClick={handleRemoveAvatar}
            disabled={!hasPhoto || saving}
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

      <p className={cn('hint', badPhoto && 'text-negative')}>
        {badPhoto ? messages.settings.profile.badHint : messages.settings.profile.hint}
      </p>

      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        <div className={cn('field', badName && 'bad')}>
          <label htmlFor="profile-name">{messages.settings.profile.fullName}</label>
          <Input
            id="profile-name"
            value={name}
            onChange={(e) => setName(e.target.value)}
            aria-invalid={badName}
            className={cn(badName && 'border-negative')}
          />
          {badName && <span className="err">{messages.settings.profile.enterName}</span>}
        </div>
        <div className={cn('field', badEmail && 'bad')}>
          <label htmlFor="profile-email">{messages.settings.profile.email}</label>
          <Input
            id="profile-email"
            type="email"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            aria-invalid={badEmail}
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
            value={profile?.company_name ?? user.company_name}
            readOnly
            aria-readonly="true"
          />
        </div>
        <div className="field">
          <label>{messages.settings.profile.role}</label>
          <Input
            value={profile?.role_name ?? user.role_name ?? user.role}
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
        <div className={cn('field flex-1 max-w-[220px]', badCode && 'bad')}>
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
              setBadCode(false);
            }}
            aria-invalid={badCode}
            className={cn(badCode && 'border-negative')}
          />
          <span id="profile-code-error" className="err">
            {messages.settings.profile.enterCode}
          </span>
        </div>
        <Button
          variant="primary"
          onClick={() => void handleVerifyCode()}
          disabled={saving}
        >
          {messages.settings.profile.verifyEmail}
        </Button>
      </div>

      <div className="actions">
        <Button variant="secondary" onClick={revert} disabled={saving}>
          {messages.settings.profile.cancel}
        </Button>
        <Button
          variant="primary"
          onClick={() => void handleSave()}
          disabled={!isDirty || saving || loading}
        >
          {saving ? 'Saving...' : messages.settings.profile.saveChanges}
        </Button>
      </div>

      {error && (
        <div role="alert" className="err">
          {error}
        </div>
      )}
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
