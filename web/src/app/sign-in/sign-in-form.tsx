'use client';

import { useRouter } from 'next/navigation';
import { useId, useState, type FormEvent } from 'react';

import { Button } from '@/components/ui/button';
import { InlineNotice } from '@/components/ui/inline-notice';
import { Input } from '@/components/ui/input';
import { isSafeRedirect } from '@/lib/auth/redirect';
import {
  isSignInErrorCode,
  messages,
  signInMessage,
  type SignInErrorCode,
} from '@/lib/messages';

import {
  ForgotPasswordForm,
  type ForgotPasswordStep,
} from './forgot-password-form';
import { NewPasswordForm } from './new-password-form';

interface SignInResponse {
  redirectTo?: unknown;
  error?: unknown;
  passwordResetRequired?: unknown;
  username?: unknown;
  session?: unknown;
}

interface SignInFormProps {
  invitationCode?: string;
}

export function SignInForm({ invitationCode }: SignInFormProps) {
  const router = useRouter();
  const errorId = useId();

  const [submitting, setSubmitting] = useState(false);
  const [errorCode, setErrorCode] = useState<SignInErrorCode | null>(null);

  // New-password challenge (forced reset after sign-in)
  const [challengeUsername, setChallengeUsername] = useState<string | null>(null);
  const [challengeSession, setChallengeSession] = useState<string | null>(null);

  // Forgot-password flow
  const [forgotStep, setForgotStep] = useState<ForgotPasswordStep | null>(null);
  const [forgotEmail, setForgotEmail] = useState('');

  const errorMessage = signInMessage(errorCode);
  const unavailable = errorCode === 'temporarily_unavailable';
  const noticeTone = errorCode === 'invalid_credentials' || unavailable ? 'warning' : 'error';

  function goTo(redirectTo: string): void {
    router.replace(redirectTo);
    router.refresh();
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setErrorCode(null);

    const form = new FormData(event.currentTarget);
    const email = String(form.get('email') ?? '').trim();
    const password = String(form.get('password') ?? '');
    if (!email || !password) {
      setErrorCode('invalid_request');
      return;
    }

    setSubmitting(true);
    try {
      const response = await fetch('/api/auth/sign-in', {
        method: 'POST',
        credentials: 'same-origin',
        cache: 'no-store',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ email, password, invitation_code: invitationCode }),
      });
      const body = (await response.json().catch(() => null)) as SignInResponse | null;
      const redirectTo = body?.redirectTo;

      if (response.ok && isSafeRedirect(redirectTo)) {
        goTo(redirectTo);
        return;
      }

      if (response.ok && body?.passwordResetRequired === true && typeof body.username === 'string') {
        setChallengeUsername(body.username);
        setChallengeSession(typeof body.session === 'string' ? body.session : null);
        return;
      }

      setErrorCode(isSignInErrorCode(body?.error) ? body.error : 'temporarily_unavailable');
    } catch {
      setErrorCode('temporarily_unavailable');
    } finally {
      setSubmitting(false);
    }
  }

  if (forgotStep) {
    return (
      <ForgotPasswordForm
        step={forgotStep}
        email={forgotEmail}
        onEmailChange={setForgotEmail}
        onStepChange={setForgotStep}
        onSuccess={(redirectTo) => {
          // The reset is done: follow the path the API asked for. The success
          // panel stays until the user returns to the sign-in form.
          goTo(redirectTo);
        }}
        onBackToSignIn={() => {
          setForgotStep(null);
          setForgotEmail('');
          setErrorCode(null);
        }}
      />
    );
  }

  if (challengeUsername) {
    return (
      <NewPasswordForm
        username={challengeUsername}
        session={challengeSession}
        invitationCode={invitationCode}
        onSuccess={goTo}
      />
    );
  }

  return (
    <form className="space-y-5" onSubmit={handleSubmit} noValidate>
      {errorMessage ? (
        <InlineNotice tone={noticeTone} role="alert">
          <span id={errorId}>{errorMessage}</span>
        </InlineNotice>
      ) : null}

      <div className="space-y-1.5">
        <label htmlFor="email" className="text-sm font-medium text-primary">
          {messages.signIn.emailLabel}
        </label>
        <Input
          id="email"
          name="email"
          type="email"
          inputMode="email"
          autoComplete="username"
          autoCapitalize="none"
          spellCheck={false}
          placeholder={messages.signIn.emailPlaceholder}
          required
          aria-invalid={errorCode && !unavailable ? true : undefined}
          aria-describedby={errorMessage ? errorId : undefined}
          disabled={submitting || unavailable}
        />
      </div>

      <div className="space-y-1.5">
        <div className="flex items-baseline justify-between gap-2">
          <label htmlFor="password" className="text-sm font-medium text-primary">
            {messages.signIn.passwordLabel}
          </label>
          <a
            href="#forgot-password"
            className="text-13 font-medium text-accent underline underline-offset-2 hover:text-primary"
            onClick={(event) => {
              // The link opens the inline reset flow instead of jumping away.
              event.preventDefault();
              setForgotStep('email');
              setErrorCode(null);
            }}
          >
            {messages.signIn.forgotPassword}
          </a>
        </div>
        <Input
          id="password"
          name="password"
          type="password"
          autoComplete="current-password"
          required
          aria-invalid={errorCode && !unavailable ? true : undefined}
          aria-describedby={errorMessage ? errorId : undefined}
          disabled={submitting || unavailable}
        />
      </div>

      {unavailable ? (
        <Button type="button" className="w-full" onClick={() => setErrorCode(null)}>
          {messages.signIn.tryAgain}
        </Button>
      ) : (
        <Button type="submit" className="w-full" disabled={submitting} aria-busy={submitting}>
          {submitting ? messages.signIn.submitting : messages.signIn.submit}
        </Button>
      )}
    </form>
  );
}
