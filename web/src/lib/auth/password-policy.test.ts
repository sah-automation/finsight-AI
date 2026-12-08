import { describe, expect, it } from 'vitest';

import { passwordPolicyViolation } from '@/lib/auth/password-policy';

describe('passwordPolicyViolation', () => {
  it('accepts a password that meets the Cognito default policy', () => {
    expect(passwordPolicyViolation('NewPass123!')).toBeNull();
  });

  it('rejects a password that is too short', () => {
    expect(passwordPolicyViolation('New1!')).toBe('too_short');
  });

  it('rejects a password without an uppercase letter', () => {
    expect(passwordPolicyViolation('newpass123!')).toBe('missing_uppercase');
  });

  it('rejects a password without a lowercase letter', () => {
    expect(passwordPolicyViolation('NEWPASS123!')).toBe('missing_lowercase');
  });

  it('rejects a password without a number', () => {
    expect(passwordPolicyViolation('NewPassword!')).toBe('missing_number');
  });

  it('rejects a password without a symbol', () => {
    expect(passwordPolicyViolation('NewPass123')).toBe('missing_symbol');
  });
});
