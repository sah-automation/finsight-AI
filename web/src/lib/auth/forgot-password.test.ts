import { describe, expect, it } from 'vitest';

import {
  mapForgotPasswordError,
  parseConfirmForgotPasswordPayload,
  parseForgotPasswordPayload,
} from '@/lib/auth/forgot-password';
import { ForgotPasswordError } from '@/lib/auth/types';

describe('forgot-password request handling', () => {
  it('accepts a trimmed email address', () => {
    expect(parseForgotPasswordPayload({ email: ' user@example.com ' })).toEqual({
      email: 'user@example.com',
    });
  });

  it('rejects missing, malformed or oversized addresses', () => {
    expect(parseForgotPasswordPayload(null)).toBeNull();
    expect(parseForgotPasswordPayload({ email: '' })).toBeNull();
    expect(parseForgotPasswordPayload({ email: 'not-an-email' })).toBeNull();
    expect(parseForgotPasswordPayload({ email: `${'a'.repeat(320)}@example.com` })).toBeNull();
  });

  it('parses confirm payloads with a trimmed username and code', () => {
    expect(
      parseConfirmForgotPasswordPayload({
        username: ' user@example.com ',
        code: ' 123456 ',
        newPassword: 'NewPass123!',  // pragma: allowlist secret
      }),
    ).toEqual({
      username: 'user@example.com',
      code: '123456',
      newPassword: 'NewPass123!',  // pragma: allowlist secret
    });
  });

  it('rejects confirm payloads that are missing a field or malformed', () => {
    expect(parseConfirmForgotPasswordPayload({ username: 'bad', code: '123456', newPassword: 'x' })).toBeNull();
    expect(parseConfirmForgotPasswordPayload({ username: 'user@example.com', code: '', newPassword: 'x' })).toBeNull();
    expect(parseConfirmForgotPasswordPayload({ username: 'user@example.com', code: '123456', newPassword: '' })).toBeNull();
  });

  it('maps provider failures to approved codes and safe statuses', () => {
    expect(mapForgotPasswordError(new ForgotPasswordError('invalid_code'))).toEqual({
      code: 'invalid_code',
      status: 400,
    });
    expect(mapForgotPasswordError(new ForgotPasswordError('expired_code'))).toEqual({
      code: 'expired_code',
      status: 400,
    });
    expect(mapForgotPasswordError(new ForgotPasswordError('password_policy_violation'))).toEqual({
      code: 'password_policy_violation',
      status: 400,
    });
    expect(mapForgotPasswordError(new ForgotPasswordError('temporarily_unavailable'))).toEqual({
      code: 'temporarily_unavailable',
      status: 503,
    });
    expect(mapForgotPasswordError(new Error('raw provider text'))).toEqual({
      code: 'temporarily_unavailable',
      status: 503,
    });
  });
});
