import { act, renderHook, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

const api = vi.hoisted(() => ({
  confirmPhotoUpload: vi.fn(async () => undefined),
  fetchProfile: vi.fn(),
  issuePhotoUpload: vi.fn(),
  removePhoto: vi.fn(async () => undefined),
  requestEmailChange: vi.fn(),
  updateProfileCompany: vi.fn(),
  updateProfileName: vi.fn(),
  uploadPhoto: vi.fn(async () => undefined),
  verifyEmailChange: vi.fn(),
}));

vi.mock('@/lib/profile/api', () => api);

import { useProfileEditor } from './use-profile-editor';

const USER = {
  company_id: 'company-1',
  company_name: 'Acme',
  user_id: 'user-1',
  role: 'company_admin',
} as never;

const PROFILE = {
  contract_version: 1,
  name: '',
  email: 'old@example.com',
  company_name: 'Acme',
  role: 'company_admin',
  role_name: 'Company Admin',
  photo_url: null,
  email_pending: false,
};

describe('useProfileEditor', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    api.fetchProfile.mockResolvedValue(PROFILE);
    api.requestEmailChange.mockImplementation(async () => ({
      ...PROFILE,
      email_pending: true,
    }));
    api.updateProfileName.mockImplementation(async (name: string) => ({ ...PROFILE, name }));
    api.updateProfileCompany.mockImplementation(async (companyName: string) => {
      const updated = { ...PROFILE, company_name: companyName };
      api.fetchProfile.mockResolvedValue(updated);
      return updated;
    });
    api.issuePhotoUpload.mockResolvedValue({
      upload_url: 'https://uploads.test/avatar',
      key: 'company-1/avatars/user-1',
      max_bytes: 2 * 1024 * 1024,
      content_types: ['image/png', 'image/jpeg'],
    });
  });

  it('lets a nameless user request an email change', async () => {
    const { result } = renderHook(() => useProfileEditor(USER));
    await waitFor(() => expect(result.current.loading).toBe(false));

    act(() => result.current.setEmail('new@example.com'));
    await act(async () => {
      await result.current.handleSave();
    });

    expect(result.current.badName).toBe(false);
    expect(api.updateProfileName).not.toHaveBeenCalled();
    expect(api.requestEmailChange).toHaveBeenCalledWith('new@example.com');
    expect(result.current.showCode).toBe(true);
  });

  it('saves a renamed company and refreshes the baseline', async () => {
    const { result } = renderHook(() => useProfileEditor(USER));
    await waitFor(() => expect(result.current.loading).toBe(false));

    act(() => result.current.setCompanyName('Renamed Co'));
    await act(async () => {
      await result.current.handleSave();
    });

    expect(api.updateProfileCompany).toHaveBeenCalledWith('Renamed Co');
    expect(api.updateProfileName).not.toHaveBeenCalled();
    expect(result.current.companyName).toBe('Renamed Co');
    expect(result.current.isDirty).toBe(false);
  });

  it('rejects an empty company name before saving', async () => {
    const { result } = renderHook(() => useProfileEditor(USER));
    await waitFor(() => expect(result.current.loading).toBe(false));

    act(() => result.current.setCompanyName('   '));
    await act(async () => {
      await result.current.handleSave();
    });

    expect(result.current.badCompany).toBe(true);
    expect(api.updateProfileCompany).not.toHaveBeenCalled();
  });

  it('clears a staged photo after a code request', async () => {    const { result } = renderHook(() => useProfileEditor(USER));
    await waitFor(() => expect(result.current.loading).toBe(false));

    const file = new File(['photo'], 'avatar.png', { type: 'image/png' });
    act(() => {
      result.current.handleAvatarChange({ target: { files: [file], value: '' } } as never);
    });
    await waitFor(() => expect(result.current.isDirty).toBe(true));
    act(() => result.current.setEmail('new@example.com'));

    await act(async () => {
      await result.current.handleSave();
    });

    expect(api.confirmPhotoUpload).toHaveBeenCalled();
    expect(result.current.avatar).toBeNull();
  });
});
