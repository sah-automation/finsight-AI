'use client';

import { useCallback, useEffect, useMemo, useState } from 'react';

import type { CurrentUser } from '@/lib/auth/current-user';
import { messages } from '@/lib/messages';
import {
  confirmPhotoUpload,
  fetchProfile,
  issuePhotoUpload,
  removePhoto,
  requestEmailChange,
  updateProfileCompany,
  updateProfileName,
  uploadPhoto,
  verifyEmailChange,
  ProfileApiError,
  type PhotoUpload,
  type Profile,
} from '@/lib/profile/api';
import { profileInitials } from '@/lib/profile/initials';

const EMAIL_RE = /^[^@\s]+@[^@\s]+\.[^@\s]+$/;
const CODE_RE = /^\d{6}$/;
const MAX_NAME_LENGTH = 100;
const MAX_PHOTO_BYTES = 2 * 1024 * 1024;
const CONTENT_TYPES = ['image/png', 'image/jpeg'];

interface StagedPhoto {
  file: File;
  preview: string;
}

function failureMessage(caught: unknown): string {
  // ProfileApiError already carries approved copy (provider details never
  // leak). Anything else — a transport failure above all — must never render
  // a raw message in role="alert" (UI_STANDARDS "No raw errors, ever").
  if (caught instanceof ProfileApiError) return caught.message;
  return messages.settings.profile.serviceError;
}

/** Owns the Profile pane's remote state and edits; the pane only renders it. */
export function useProfileEditor(user: CurrentUser) {
  const [profile, setProfile] = useState<Profile | null>(null);
  const [loading, setLoading] = useState(true);
  const [name, setName] = useState(user.name ?? '');
  const [email, setEmail] = useState(user.email ?? '');
  const [companyName, setCompanyName] = useState(user.company_name ?? '');
  const [photoUrl, setPhotoUrl] = useState<string | null>(user.photo ?? null);
  const [stagedPhoto, setStagedPhoto] = useState<StagedPhoto | null | undefined>(undefined);
  const [showCode, setShowCode] = useState(false);
  const [code, setCode] = useState('');
  const [saving, setSaving] = useState(false);
  const [badName, setBadName] = useState(false);
  const [badEmail, setBadEmail] = useState(false);
  const [badCompany, setBadCompany] = useState(false);
  const [badCode, setBadCode] = useState(false);
  const [badPhoto, setBadPhoto] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [toast, setToast] = useState<string | null>(null);

  const load = useCallback(async (): Promise<Profile> => {
    const body = await fetchProfile();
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
        setCompanyName(body.company_name);
        setPhotoUrl(body.photo_url ?? null);
        // A code may be outstanding across a reload; show the code box so the
        // user can finish the email change they started (spec: email_pending
        // means "a code is outstanding").
        setShowCode(!!body.email_pending);
      } catch (caught) {
        if (active) setError(failureMessage(caught));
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
        company_name: user.company_name ?? '',
        photo_url: user.photo ?? null,
      },
    [profile, user.company_name, user.email, user.name, user.photo],
  );
  const isDirty =
    name !== baseline.name ||
    email !== baseline.email ||
    companyName !== baseline.company_name ||
    stagedPhoto !== undefined;

  const revert = useCallback(() => {
    setName(baseline.name);
    setEmail(baseline.email);
    setCompanyName(baseline.company_name);
    setStagedPhoto(undefined);
    setShowCode(false);
    setCode('');
    setBadName(false);
    setBadEmail(false);
    setBadCompany(false);
    setBadCode(false);
    setBadPhoto(false);
    setError(null);
    setToast(null);
  }, [baseline]);

  const handleAvatarChange = useCallback((event: React.ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0];
    event.target.value = '';
    if (!file) return;
    if (!CONTENT_TYPES.includes(file.type) || file.size <= 0 || file.size > MAX_PHOTO_BYTES) {
      setBadPhoto(true);
      setStagedPhoto(undefined);
      return;
    }
    setBadPhoto(false);
    const reader = new FileReader();
    reader.onload = () => setStagedPhoto({ file, preview: String(reader.result) });
    reader.readAsDataURL(file);
  }, []);

  const handleRemoveAvatar = useCallback(() => {
    setBadPhoto(false);
    setStagedPhoto(null);
  }, []);

  const commitPhoto = useCallback(async () => {
    if (stagedPhoto === undefined) return;
    if (stagedPhoto === null) {
      await removePhoto();
      setPhotoUrl(null);
      setStagedPhoto(undefined);
      return;
    }
    const request = {
      content_type: stagedPhoto.file.type,
      size_bytes: stagedPhoto.file.size,
    };
    const target: PhotoUpload = await issuePhotoUpload(request);
    await uploadPhoto(target, stagedPhoto.file);
    await confirmPhotoUpload({ ...request, key: target.key });
    const refreshed = await load();
    setPhotoUrl(refreshed.photo_url ?? null);
    setStagedPhoto(undefined);
  }, [load, stagedPhoto]);

  const handleSave = useCallback(async (): Promise<boolean> => {
    const trimmedName = name.trim();
    const trimmedEmail = email.trim();
    const trimmedCompany = companyName.trim();
    const nameChanged = trimmedName !== baseline.name;
    const companyChanged = trimmedCompany !== baseline.company_name;
    // A user with no name on record may still change their email.
    const invalidName = nameChanged && (!trimmedName || trimmedName.length > MAX_NAME_LENGTH);
    const invalidCompany =
      companyChanged && (!trimmedCompany || trimmedCompany.length > MAX_NAME_LENGTH);
    const invalidEmail = !EMAIL_RE.test(trimmedEmail);
    setBadName(invalidName);
    setBadCompany(invalidCompany);
    setBadEmail(invalidEmail);
    if (invalidName || invalidCompany || invalidEmail) return false;

    setSaving(true);
    setError(null);
    setToast(null);
    try {
      if (nameChanged) {
        const updated = await updateProfileName(trimmedName);
        setName(updated.name);
      }
      if (companyChanged) {
        const updated = await updateProfileCompany(trimmedCompany);
        setCompanyName(updated.company_name);
      }
      await commitPhoto();
      if (trimmedEmail !== baseline.email) {
        await requestEmailChange(trimmedEmail);
        setShowCode(true);
        setCode('');
        setBadCode(false);
        setToast(messages.settings.profile.weSentCode(trimmedEmail));
        // Refresh baseline so Save is disabled again until the user changes
        // something (the email stays pending verification until the code lands).
        await load();
        setEmail(trimmedEmail);
        return true;
      }
      const refreshed = await load();
      setName(refreshed.name);
      setCompanyName(refreshed.company_name);
      setStagedPhoto(undefined);
      setToast(messages.settings.profile.profileSaved);
      return true;
    } catch (caught) {
      setError(failureMessage(caught));
      return false;
    } finally {
      setSaving(false);
    }
  }, [baseline, commitPhoto, companyName, email, load, name]);

  const handleVerifyCode = useCallback(async () => {
    const trimmed = code.trim();
    setBadCode(!CODE_RE.test(trimmed));
    if (!CODE_RE.test(trimmed)) return;
    setSaving(true);
    setError(null);
    setToast(null);
    try {
      const updated = await verifyEmailChange(trimmed);
      setName(updated.name);
      setEmail(updated.email);
      setShowCode(false);
      setCode('');
      setToast(messages.settings.profile.emailUpdated);
      // Refresh baseline so Save is disabled again until the next change.
      await load();
    } catch (caught) {
      setError(failureMessage(caught));
      setBadCode(true);
    } finally {
      setSaving(false);
    }
  }, [code, load]);

  const avatar = stagedPhoto ? stagedPhoto.preview : photoUrl;
  const hasPhoto = stagedPhoto !== null && (stagedPhoto?.preview ?? photoUrl) !== null;
  const initials = profileInitials(name, profile?.name, user.name, user.company_name);

  return {
    avatar,
    badCode,
    badCompany,
    badEmail,
    badName,
    badPhoto,
    code,
    companyName,
    email,
    error,
    handleAvatarChange,
    handleRemoveAvatar,
    handleSave,
    handleVerifyCode,
    hasPhoto,
    initials,
    isDirty,
    loading,
    name,
    profile,
    revert,
    saving,
    setBadCode,
    setBadCompany,
    setCode,
    setCompanyName,
    setEmail,
    setName,
    setShowCode,
    showCode,
    stagedPhoto,
    toast,
  };
}
