/**
 * Redirect helpers shared by the sign-in forms and the sign-in page.
 *
 * Only same-origin paths are followed: a protocol-relative or absolute URL
 * from an API response would send the browser off-site.
 */

export function isSafeRedirect(value: unknown): value is string {
  return typeof value === 'string' && /^\/(?!\/)/.test(value);
}
