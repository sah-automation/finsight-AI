import type { components } from '@/generated/api';
import { api } from '@/lib/api/client';
import { messages } from '@/lib/messages';

export type Profile = components['schemas']['ProfileResponse'];
export type PhotoUpload = components['schemas']['PhotoUploadResponse'];

type ProfileOperation =
  | 'issuePhotoUpload'
  | 'load'
  | 'removePhoto'
  | 'requestEmailChange'
  | 'saveCompany'
  | 'saveName'
  | 'verifyEmailChange';

export class ProfileApiError extends Error {
  readonly status: number;

  constructor(message: string, status: number) {
    super(message);
    this.name = 'ProfileApiError';
    this.status = status;
  }
}

const BAD_REQUEST_COPY: Record<ProfileOperation, string> = {
  issuePhotoUpload: messages.settings.profile.badHint,
  load: messages.settings.profile.serviceError,
  removePhoto: messages.settings.profile.serviceError,
  requestEmailChange: messages.settings.profile.enterValidEmail,
  saveCompany: messages.settings.profile.enterCompany,
  saveName: messages.settings.profile.enterName,
  verifyEmailChange: messages.settings.profile.enterCode,
};

/** Maps an HTTP failure to approved copy; provider details are never shown. */
export function profileErrorMessage(operation: ProfileOperation, status: number): string {
  if (status === 409 && operation === 'requestEmailChange') {
    return messages.settings.profile.emailConflict;
  }
  if (status === 400) return BAD_REQUEST_COPY[operation];
  return messages.settings.profile.serviceError;
}

function requireData<T>(
  operation: ProfileOperation,
  result: { data?: T; response: { status: number } },
): T {
  if (result.data !== undefined) return result.data;
  throw new ProfileApiError(profileErrorMessage(operation, result.response.status), result.response.status);
}

export async function fetchProfile(): Promise<Profile> {
  const result = await api.GET('/profile');
  return requireData('load', result);
}

export async function updateProfileName(name: string): Promise<Profile> {
  const result = await api.PATCH('/profile', { body: { name: name.trim() } });
  return requireData('saveName', result);
}

export async function updateProfileCompany(companyName: string): Promise<Profile> {
  const result = await api.PATCH('/profile', {
    body: { company_name: companyName.trim() },
  });
  return requireData('saveCompany', result);
}

export async function requestEmailChange(email: string): Promise<Profile> {
  const result = await api.POST('/profile/email-change', { body: { email: email.trim() } });
  return requireData('requestEmailChange', result);
}

export async function verifyEmailChange(code: string): Promise<Profile> {
  const result = await api.POST('/profile/email-verify', { body: { code: code.trim() } });
  return requireData('verifyEmailChange', result);
}

interface PhotoRequest {
  content_type: string;
  size_bytes: number;
  key?: string;
}

async function putPhotoUpload(request: PhotoRequest): Promise<PhotoUpload> {
  const result = await api.PUT('/profile/photo', { body: request });
  return requireData('issuePhotoUpload', result);
}

export async function issuePhotoUpload(request: {
  content_type: string;
  size_bytes: number;
}): Promise<PhotoUpload> {
  return putPhotoUpload(request);
}

export async function confirmPhotoUpload(request: PhotoRequest): Promise<PhotoUpload> {
  return putPhotoUpload(request);
}

export async function uploadPhoto(target: PhotoUpload, file: File): Promise<void> {
  const response = await fetch(target.upload_url, {
    method: 'PUT',
    body: file,
    headers: { 'Content-Type': file.type },
  });
  if (!response.ok) {
    throw new ProfileApiError(messages.settings.profile.serviceError, response.status);
  }
}

export async function removePhoto(): Promise<Profile> {
  const result = await api.DELETE('/profile/photo');
  return requireData('removePhoto', result);
}
