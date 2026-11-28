/** Fallback shown when neither the profile nor the account has a name. */
export const PROFILE_AVATAR_FALLBACK = '?';

/** Derive at most two initials, always returning a non-empty avatar label. */
export function profileInitials(...candidates: Array<string | null | undefined>): string {
  const source = candidates.find((candidate) => Boolean(candidate?.trim()))?.trim();
  if (!source) {
    return PROFILE_AVATAR_FALLBACK;
  }
  const initials = source
    .split(/\s+/)
    .map((part) => part.match(/[\p{L}\p{N}]/u)?.[0] ?? '')
    .filter(Boolean)
    .slice(0, 2)
    .join('')
    .toUpperCase();
  return initials || PROFILE_AVATAR_FALLBACK;
}
