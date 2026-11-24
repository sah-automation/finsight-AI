import type { Metadata } from 'next';
import Link from 'next/link';

import { capabilitiesFor, landingPath } from '@/lib/auth/permissions';
import { requireCurrentUser } from '@/lib/auth/server-session';
import { messages, roleDisplayName } from '@/lib/messages';

import { LockIcon } from '@/components/shell/icons';
import { GoBackButton } from './go-back-button';

export const metadata: Metadata = { title: messages.permission.denied };

export default async function PermissionDeniedPage() {
  const user = await requireCurrentUser();
  const capabilities = capabilitiesFor(user);
  const homePath = landingPath(capabilities);
  const homePage =
    homePath === '/settings' ? messages.navigation.settings : messages.navigation.ask;
  const role = roleDisplayName(user.role_name ?? null, user.role_id);

  return (
    <div className="flex min-h-screen items-center justify-center">
      <section
        className="flex max-w-[380px] flex-col items-center gap-3 px-4 py-12 text-center"
      >
        <span
          aria-hidden="true"
          className="flex size-10 items-center justify-center rounded-full bg-subtle text-secondary"
        >
          <LockIcon className="size-5" strokeWidth={1.5} />
        </span>
        <h1 className="text-[24px] leading-[30px] font-semibold tracking-tight text-primary">
          {messages.permission.denied}
        </h1>
        <p className="text-sm text-secondary">
          {messages.permission.body.replace('{role}', role)}
        </p>
        <div className="drow flex flex-wrap justify-center gap-2">
          <Link
            href={homePath}
            className="inline-flex min-h-11 items-center justify-center gap-2 rounded-md bg-inverse px-4 text-sm font-medium text-inverse-text transition-colors duration-150 hover:opacity-90 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus"
          >
            {messages.permission.goToHome.replace('{page}', homePage)}
          </Link>
          <GoBackButton />
        </div>
      </section>
    </div>
  );
}
