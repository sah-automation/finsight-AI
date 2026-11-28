import { describe, expect, it } from 'vitest';

import { PROFILE_AVATAR_FALLBACK, profileInitials } from './initials';

describe('profileInitials', () => {
  it('uses the first available name', () => {
    expect(profileInitials('', '  Alice Example ', 'Company')).toBe('AE');
  });

  it('falls back when every candidate is blank', () => {
    expect(profileInitials('', null, undefined, '   ')).toBe(PROFILE_AVATAR_FALLBACK);
  });

  it('falls back when a name has no word characters', () => {
    expect(profileInitials('---')).toBe(PROFILE_AVATAR_FALLBACK);
  });
});
