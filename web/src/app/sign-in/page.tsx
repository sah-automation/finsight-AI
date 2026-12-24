import type { Metadata } from 'next';
import { redirect } from 'next/navigation';

import { InlineNotice } from '@/components/ui/inline-notice';
import { capabilitiesFor, landingPath } from '@/lib/auth/permissions';
import { getServerSession } from '@/lib/auth/server-session';
import { messages } from '@/lib/messages';

import { SessionExpiryCleanup } from './session-expiry-cleanup';
import { SignInForm } from './sign-in-form';

export const dynamic = 'force-dynamic';

export const metadata: Metadata = { title: messages.signIn.title };

interface SignInPageProps {
  searchParams: Promise<{ reason?: string | string[]; invitation_code?: string }>;
}

export default async function SignInPage({ searchParams }: SignInPageProps) {
  const state = await getServerSession();
  if (state.status === 'active') {
    redirect(landingPath(capabilitiesFor(state.user)));
  }

  const params = await searchParams;
  const expired = params.reason === 'expired';
  const invitationCode = params.invitation_code;

  return (
    <main className="grid min-h-screen place-items-center px-6 py-6 max-[480px]:px-4 max-[480px]:py-4">
      <div className="w-full max-w-signin">
        <div className="mb-6 flex items-center gap-2 text-lg font-semibold tracking-tight text-primary">
          <span
            aria-hidden="true"
            className="flex size-7 items-center justify-center rounded-md bg-inverse text-13 font-semibold text-inverse-text"
          >
            F
          </span>
          <span>{messages.productName}</span>
        </div>

        <div className="rounded-lg border border-line bg-surface p-8 max-[480px]:p-5">
          <h1 className="text-xl font-semibold tracking-tight text-primary">
            {messages.signIn.title}
          </h1>
          <p className="mt-1 text-sm text-secondary">{messages.signIn.subtitle}</p>

          <div className="mt-5 space-y-4">
            {expired ? (
              <InlineNotice tone="info" role="alert">
                {messages.session.ended}
              </InlineNotice>
            ) : null}

            {invitationCode ? (
              <InlineNotice tone="info" role="status">
                <p className="text-sm">
                  Signing in via an invitation. After signing in, your account will be activated as a
                  company admin.
                </p>
              </InlineNotice>
            ) : null}
          </div>

          <div className="mt-5">
            <SignInForm invitationCode={invitationCode} />
          </div>
        </div>

        <p className="mt-5 text-center text-xs leading-4 text-muted">
          {messages.signIn.workspaceNotice}
          <br />
          {messages.signIn.accessHelp}
        </p>
      </div>
      {expired ? <SessionExpiryCleanup /> : null}
    </main>
  );
}
