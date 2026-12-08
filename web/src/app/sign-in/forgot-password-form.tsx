'use client';

import { useId, useState, type FormEvent } from 'react';

import { Button } from '@/components/ui/button';
import { InlineNotice } from '@/components/ui/inline-notice';
import { Input } from '@/components/ui/input';
import {
  confirmReset,
  forgotPasswordErrorMessage,
  requestResetCode,
} from '@/lib/auth/forgot-password-client';
import { passwordPolicyViolation } from '@/lib/auth/password-policy';
import { messages } from '@/lib/messages';

export type ForgotPasswordStep =
  | 'email'
  | 'code'
  | 'success';

export interface ForgotPasswordFormProps {
  step: ForgotPasswordStep;
  email: string;
  onEmailChange: (email: string) => void;
  onStepChange: (step: ForgotPasswordStep) => void;
  onSuccess: (redirectTo: string) => void;
  onBackToSignIn: () => void;
}

/** The inline forgot-password flow: email, then code plus new password. */
export function ForgotPasswordForm({
  step,
  email,
  onEmailChange,
  onStepChange,
  onSuccess,
  onBackToSignIn,
}: ForgotPasswordFormProps) {
  const errorId = useId();
  const [code, setCode] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  async function handleEmailSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    const trimmed = email.trim();
    if (!trimmed || !trimmed.includes('@')) {
      setError(messages.signIn.invalidRequest);
      return;
    }
    setSubmitting(true);
    try {
      const result = await requestResetCode(trimmed);
      if (result.kind === 'failed') {
        setError(forgotPasswordErrorMessage(result.code));
        return;
      }
      onStepChange('code');
    } finally {
      setSubmitting(false);
    }
  }

  function validateResetInput(): string | null {
    if (!code.trim() || !newPassword || !confirmPassword) {
      return messages.signIn.invalidRequest;
    }
    const violation = passwordPolicyViolation(newPassword);
    if (violation === 'too_short') return messages.signIn.newPasswordTooShort;
    if (violation) return messages.signIn.passwordPolicyRequirements;
    if (newPassword !== confirmPassword) return messages.signIn.newPasswordMismatch;
    return null;
  }

  async function handleCodeSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    const validationError = validateResetInput();
    if (validationError) {
      setError(validationError);
      return;
    }
    setSubmitting(true);
    try {
      const result = await confirmReset(email, code, newPassword);
      if (result.kind === 'failed') {
        setError(forgotPasswordErrorMessage(result.code));
        return;
      }
      setCode('');
      setNewPassword('');
      setConfirmPassword('');
      onStepChange('success');
      onSuccess(result.redirectTo);
    } finally {
      setSubmitting(false);
    }
  }

  async function handleRequestNewCode() {
    setError(null);
    setSubmitting(true);
    try {
      const result = await requestResetCode(email);
      if (result.kind === 'failed') {
        setError(forgotPasswordErrorMessage(result.code));
      }
    } finally {
      setSubmitting(false);
    }
  }

  if (step === 'success') {
    return (
      <div className="space-y-5">
        <InlineNotice tone="success" role="status">
          {messages.signIn.forgotPasswordSuccess}
        </InlineNotice>
        <Button type="button" className="w-full" onClick={onBackToSignIn}>
          {messages.signIn.forgotPasswordBackToSignIn}
        </Button>
      </div>
    );
  }

  if (step === 'email') {
    return (
      <form className="space-y-5" onSubmit={handleEmailSubmit} noValidate>
        <div className="space-y-1">
          <h2 className="text-base font-semibold text-primary">{messages.signIn.forgotPasswordTitle}</h2>
          <p className="text-sm text-secondary">{messages.signIn.forgotPasswordSubtitle}</p>
        </div>

        {error ? (
          <InlineNotice tone="error" role="alert">
            <span id={errorId}>{error}</span>
          </InlineNotice>
        ) : null}

        <div className="space-y-1.5">
          <label htmlFor="forgot-email" className="text-sm font-medium text-primary">
            {messages.signIn.forgotPasswordEmailLabel}
          </label>
          <Input
            id="forgot-email"
            name="forgotEmail"
            type="email"
            inputMode="email"
            autoComplete="username"
            autoCapitalize="none"
            spellCheck={false}
            placeholder={messages.signIn.emailPlaceholder}
            required
            aria-invalid={error ? true : undefined}
            aria-describedby={error ? errorId : undefined}
            disabled={submitting}
            value={email}
            onChange={(e) => onEmailChange(e.target.value)}
          />
        </div>

        <Button type="submit" className="w-full" disabled={submitting} aria-busy={submitting}>
          {submitting ? messages.signIn.forgotPasswordSending : messages.signIn.forgotPasswordSendCode}
        </Button>

        <button
          type="button"
          className="text-13 font-medium text-accent underline underline-offset-2 hover:text-primary"
          onClick={onBackToSignIn}
        >
          {messages.signIn.forgotPasswordBackToSignIn}
        </button>
      </form>
    );
  }

  return (
    <form className="space-y-5" onSubmit={handleCodeSubmit} noValidate>
      <div className="space-y-1">
        <h2 className="text-base font-semibold text-primary">{messages.signIn.forgotPasswordCodeTitle}</h2>
        <p className="text-sm text-secondary">{messages.signIn.forgotPasswordCodeSubtitle}</p>
      </div>

      <InlineNotice tone="info" role="status">
        {messages.signIn.forgotPasswordCheckEmail}
      </InlineNotice>

      {error ? (
        <InlineNotice tone="error" role="alert">
          <span id={errorId}>{error}</span>
        </InlineNotice>
      ) : null}

      <div className="space-y-1.5">
        <label htmlFor="forgot-code" className="text-sm font-medium text-primary">
          {messages.signIn.forgotPasswordCodeLabel}
        </label>
        <Input
          id="forgot-code"
          name="code"
          type="text"
          inputMode="numeric"
          autoComplete="one-time-code"
          placeholder={messages.signIn.forgotPasswordCodePlaceholder}
          required
          disabled={submitting}
          value={code}
          onChange={(e) => setCode(e.target.value)}
        />
      </div>

      <div className="space-y-1.5">
        <label htmlFor="forgot-new-password" className="text-sm font-medium text-primary">
          {messages.signIn.forgotPasswordNewPasswordLabel}
        </label>
        <Input
          id="forgot-new-password"
          name="newPassword"
          type="password"
          autoComplete="new-password"
          required
          disabled={submitting}
          value={newPassword}
          onChange={(e) => setNewPassword(e.target.value)}
        />
      </div>

      <div className="space-y-1.5">
        <label htmlFor="forgot-confirm-password" className="text-sm font-medium text-primary">
          {messages.signIn.forgotPasswordConfirmPasswordLabel}
        </label>
        <Input
          id="forgot-confirm-password"
          name="confirmNewPassword"
          type="password"
          autoComplete="new-password"
          required
          disabled={submitting}
          value={confirmPassword}
          onChange={(e) => setConfirmPassword(e.target.value)}
        />
      </div>

      <div className="flex flex-col gap-3">
        <Button type="submit" className="w-full" disabled={submitting} aria-busy={submitting}>
          {submitting ? messages.signIn.forgotPasswordResetting : messages.signIn.forgotPasswordReset}
        </Button>
        <Button
          type="button"
          variant="secondary"
          className="w-full"
          disabled={submitting}
          onClick={handleRequestNewCode}
        >
          {messages.signIn.forgotPasswordRequestNewCode}
        </Button>
      </div>

      <button
        type="button"
        className="text-13 font-medium text-accent underline underline-offset-2 hover:text-primary"
        onClick={onBackToSignIn}
      >
        {messages.signIn.forgotPasswordBackToSignIn}
      </button>
    </form>
  );
}
