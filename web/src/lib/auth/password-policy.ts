/**
 * Client-side mirror of the Cognito user-pool password policy.
 *
 * The user pool is created without an explicit policy (`infra/cdk/stacks/auth.py`),
 * so Cognito's default applies: at least 8 characters with an uppercase letter,
 * a lowercase letter, a number and a symbol. Checking before the request
 * saves a round trip; Cognito stays the authority and its
 * `InvalidPasswordException` is still mapped to `password_policy_violation`.
 */

/** Minimum length required by the Cognito default password policy. */
export const MIN_PASSWORD_LENGTH = 8;

/** Which password-policy rule a value fails, if any. */
export type PasswordPolicyViolation =
  | 'too_short'
  | 'missing_uppercase'
  | 'missing_lowercase'
  | 'missing_number'
  | 'missing_symbol';

/** Return the first policy violation for a password, or null when it is acceptable. */
export function passwordPolicyViolation(password: string): PasswordPolicyViolation | null {
  if (password.length < MIN_PASSWORD_LENGTH) {
    return 'too_short';
  }
  if (!/[A-Z]/.test(password)) {
    return 'missing_uppercase';
  }
  if (!/[a-z]/.test(password)) {
    return 'missing_lowercase';
  }
  if (!/[0-9]/.test(password)) {
    return 'missing_number';
  }
  if (!/[^A-Za-z0-9]/.test(password)) {
    return 'missing_symbol';
  }
  return null;
}
