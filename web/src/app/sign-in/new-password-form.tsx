'use client';

import { useId, useState, type FormEvent } from 'react';

import { Button } from '@/components/ui/button';
import { InlineNotice } from '@/components/ui/inline-notice';
import { Input } from '@/components/ui/input';
import { completePasswordReset } from '@/lib/auth/complete-password-reset-client';
import { passwordPolicyViolation } from '@/lib/auth/password-policy';
import { messages, signInMessage, type SignInErrorCode } from '@/lib/messages';

/** Props for the forced new-password form shown during sign-in. */
export interface NewPasswordFormProps {
  username: string;
  session: string | null;
  invitationCode?: string;
  onSuccess: (redirectTo: string) => void;
}

function validateNewPassword(newPassword: string, confirmPassword: string): string | null {
  if (!newPassword || !confirmPassword) {
    return messages.signIn.newPasswordRequired;
  }
  const violation = passwordPolicyViolation(newPassword);
  if (violation === 'too_short') {
    return messages.signIn.newPasswordTooShort;
  }
  if (violation) {
    return messages.signIn.passwordPolicyRequirements;
  }
  if (newPassword !== confirmPassword) {
    return messages.signIn.newPasswordMismatch;
  }
  return null;
}

/**
 * The forced password change shown after a sign-in that still needs a new
 * password. It completes the provider challenge and then signs the user in.
 */
export function NewPasswordForm({
  username,
  session,
  invitationCode,
  onSuccess,
}: NewPasswordFormProps) {
  const errorId = useId();
  const [submitting, setSubmitting] = useState(false);
  const [newPassword, setNewPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [newPasswordError, setNewPasswordError] = useState<string | null>(null);
  const [errorCode, setErrorCode] = useState<SignInErrorCode | null>(null);

  const errorMessage = signInMessage(errorCode);
  const unavailable = errorCode === 'temporarily_unavailable';
  const noticeTone = errorCode === 'invalid_credentials' || unavailable ? 'warning' : 'error';
  const challengeError = newPasswordError ?? errorMessage;

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setErrorCode(null);
    setNewPasswordError(null);

    const validationError = validateNewPassword(newPassword, confirmPassword);
    if (validationError) {
      setNewPasswordError(validationError);
      return;
    }

    setSubmitting(true);
    try {
      const result = await completePasswordReset({
        username,
        newPassword,
        session: session ?? undefined,
        invitationCode,
      });
      if (result.kind === 'signed_in') {
        onSuccess(result.redirectTo);
        return;
      }
      if (result.field === 'password') {
        setNewPasswordError(messages.signIn.newPasswordInvalid);
      } else {
        setErrorCode(result.code);
      }
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <form className="space-y-5" onSubmit={handleSubmit} noValidate>
      <div className="space-y-1">
        <h2 className="text-base font-semibold text-primary">{messages.signIn.newPasswordTitle}</h2>
        <p className="text-sm text-secondary">{messages.signIn.newPasswordSubtitle}</p>
      </div>

      {challengeError ? (
        <InlineNotice tone={newPasswordError ? 'error' : noticeTone} role="alert">
          <span id={errorId}>{challengeError}</span>
        </InlineNotice>
      ) : null}

      <div className="space-y-1.5">
        <label htmlFor="new-password" className="text-sm font-medium text-primary">
          {messages.signIn.newPasswordLabel}
        </label>
        <Input
          id="new-password"
          name="newPassword"
          type="password"
          autoComplete="new-password"
          required
          aria-invalid={challengeError ? true : undefined}
          aria-describedby={challengeError ? errorId : undefined}
          disabled={submitting || unavailable}
          value={newPassword}
          onChange={(e) => setNewPassword(e.target.value)}
        />
      </div>

      <div className="space-y-1.5">
        <label htmlFor="confirm-new-password" className="text-sm font-medium text-primary">
          {messages.signIn.confirmPasswordLabel}
        </label>
        <Input
          id="confirm-new-password"
          name="confirmNewPassword"
          type="password"
          autoComplete="new-password"
          required
          aria-invalid={challengeError ? true : undefined}
          aria-describedby={challengeError ? errorId : undefined}
          disabled={submitting || unavailable}
          value={confirmPassword}
          onChange={(e) => setConfirmPassword(e.target.value)}
        />
      </div>

      {unavailable ? (
        <Button type="button" className="w-full" onClick={() => setErrorCode(null)}>
          {messages.signIn.tryAgain}
        </Button>
      ) : (
        <Button type="submit" className="w-full" disabled={submitting} aria-busy={submitting}>
          {submitting ? messages.signIn.newPasswordSubmitting : messages.signIn.newPasswordSubmit}
        </Button>
      )}
    </form>
  );
}
