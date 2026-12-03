import { beforeEach, describe, expect, it, vi } from 'vitest';

import {
  confirmPhotoUpload,
  fetchProfile,
  issuePhotoUpload,
  removePhoto,
  requestEmailChange,
  updateProfileName,
  uploadPhoto,
  verifyEmailChange,
} from './api';

const client = vi.hoisted(() => ({
  DELETE: vi.fn(),
  GET: vi.fn(),
  PATCH: vi.fn(),
  POST: vi.fn(),
  PUT: vi.fn(),
}));

vi.mock('@/lib/api/client', () => ({
  API_BASE_PATH: '/api/backend',
  api: client,
}));

const PROFILE = {
  contract_version: 1,
  name: 'Priya Nair',
  email: 'admin@testcompany.com',
  company_name: 'Test Company',
  role: 'corporate_finance_planners',
  role_name: 'Corporate Finance Planners',
  photo_url: null,
  email_pending: false,
};

const UPLOAD = {
  upload_url: 'https://uploads.test/avatar',
  key: 'company/avatars/user',
  max_bytes: 2_097_152,
  content_types: ['image/png', 'image/jpeg'],
};

function response(status: number) {
  return { status };
}

describe('profile API client adapter', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    client.GET.mockResolvedValue({ data: PROFILE, response: response(200) });
    client.PATCH.mockResolvedValue({ data: PROFILE, response: response(200) });
    client.POST.mockResolvedValue({ data: PROFILE, response: response(200) });
    client.PUT.mockResolvedValue({ data: UPLOAD, response: response(200) });
    client.DELETE.mockResolvedValue({ data: PROFILE, response: response(200) });
  });

  it('reads the self-scoped profile through the generated client', async () => {
    await expect(fetchProfile()).resolves.toEqual(PROFILE);

    expect(client.GET).toHaveBeenCalledWith('/profile');
  });

  it('sends only the edited name to PATCH', async () => {
    await expect(updateProfileName('  Priya Sharma  ')).resolves.toEqual(PROFILE);

    expect(client.PATCH).toHaveBeenCalledWith('/profile', { body: { name: 'Priya Sharma' } });
  });

  it('uses the request and verify paths for an email change', async () => {
    await expect(requestEmailChange('new@example.com')).resolves.toEqual(PROFILE);
    await expect(verifyEmailChange('123456')).resolves.toEqual(PROFILE);

    expect(client.POST).toHaveBeenNthCalledWith(1, '/profile/email-change', {
      body: { email: 'new@example.com' },
    });
    expect(client.POST).toHaveBeenNthCalledWith(2, '/profile/email-verify', {
      body: { code: '123456' },
    });
  });

  it('issues an upload target and removes the photo through the generated client', async () => {
    await expect(
      issuePhotoUpload({ content_type: 'image/png', size_bytes: 100 }),
    ).resolves.toEqual(UPLOAD);
    await expect(
      confirmPhotoUpload({
        content_type: 'image/png',
        size_bytes: 100,
        key: UPLOAD.key,
      }),
    ).resolves.toEqual(UPLOAD);
    await expect(removePhoto()).resolves.toEqual(PROFILE);

    expect(client.PUT).toHaveBeenNthCalledWith(1, '/profile/photo', {
      body: { content_type: 'image/png', size_bytes: 100 },
    });
    expect(client.PUT).toHaveBeenNthCalledWith(2, '/profile/photo', {
      body: { content_type: 'image/png', size_bytes: 100, key: UPLOAD.key },
    });
    expect(client.DELETE).toHaveBeenCalledWith('/profile/photo');
  });

  it('uploads bytes directly to the presigned storage target', async () => {
    const upload = vi.fn().mockResolvedValue({ ok: true });
    vi.stubGlobal('fetch', upload);
    const file = new File(['photo'], 'avatar.png', { type: 'image/png' });

    await uploadPhoto(UPLOAD, file);

    expect(upload).toHaveBeenCalledWith(UPLOAD.upload_url, {
      method: 'PUT',
      body: file,
      headers: { 'Content-Type': 'image/png' },
    });
    vi.unstubAllGlobals();
  });

  it('maps failures to approved copy without echoing provider details', async () => {
    client.POST.mockResolvedValueOnce({
      data: undefined,
      error: { detail: 'provider said new@example.com is secret' },
      response: response(409),
    });

    const failure = await requestEmailChange('new@example.com').catch(
      (caught: unknown) => caught as Error,
    );

    if (!(failure instanceof Error)) throw new Error('Expected a rejected promise.');
    expect(failure.message).toBe('That email address is already in use.');
    expect(failure.message).not.toContain('secret');
  });

  it('maps validation failures to the message for the attempted operation', async () => {
    client.POST.mockResolvedValueOnce({
      data: undefined,
      error: { detail: 'raw detail' },
      response: response(400),
    });
    client.PATCH.mockResolvedValueOnce({
      data: undefined,
      error: { detail: 'raw detail' },
      response: response(400),
    });

    await expect(verifyEmailChange('123')).rejects.toThrow('Enter the 6-digit code.');
    await expect(updateProfileName('')).rejects.toThrow('Enter your name.');
  });
});
