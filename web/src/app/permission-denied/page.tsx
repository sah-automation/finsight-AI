import type { Metadata } from 'next';
import Link from 'next/link';

import { requireCurrentUser } from '@/lib/auth/server-session';
import { messages } from '@/lib/messages';

import { LockIcon } from '@/components/shell/icons';
import { GoBackButton } from './go-back-button';

export const metadata: Metadata = { title: messages.permission.denied };

/** Maps backend role_id to prototype role key for deny() parity. */
function protoRole(roleId: string): 'admin' | 'audit' | 'fin' | 'exec' {
  switch (roleId) {
    case 'company_admin':
      return 'admin';
    case 'audit_compliance':
      return 'audit';
    case 'corporate_finance_planners':
      return 'fin';
    case 'executive_leadership':
      return 'exec';
    default:
      return 'fin';
  }
}

/** Prototype role display names — must match shell.js P[role].r exactly. */
function protoRoleName(role: 'admin' | 'audit' | 'fin' | 'exec'): string {
  switch (role) {
    case 'admin':
      return 'Company Admin';
    case 'audit':
      return 'Audit & Compliance';
    case 'fin':
      return 'Corporate Finance & Planners';
    case 'exec':
      return 'Executive Leadership';
  }
}

/** Home label and path per shell.js deny() — must match prototype exactly. */
function homeFor(role: 'admin' | 'audit' | 'fin' | 'exec'): { label: string; href: string } {
  switch (role) {
    case 'admin':
      return { label: 'Go to Settings', href: '/settings#profile' };
    case 'exec':
      return { label: 'Go to Dashboard', href: '/dashboard' };
    default: // fin, audit
      return { label: 'Go to Ask', href: '/ask' };
  }
}

export default async function PermissionDeniedPage() {
  const user = await requireCurrentUser();
  const roleKey = protoRole(user.role_id);
  const role = protoRoleName(roleKey); // Use prototype role name for deny() parity
  const { label: homeLabel, href: homeHref } = homeFor(roleKey);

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
            href={homeHref}
            className="inline-flex min-h-11 items-center justify-center gap-2 rounded-md bg-inverse px-4 text-sm font-medium text-inverse-text transition-colors duration-150 hover:opacity-90 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus"
          >
            {homeLabel}
          </Link>
          <GoBackButton />
        </div>
      </section>
    </div>
  );
}
