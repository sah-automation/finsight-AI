import type { CurrentUser } from '@/lib/auth/current-user';
import { cn } from '@/lib/cn';
import { messages, roleDisplayName } from '@/lib/messages';

import { ChevronIcon } from './icons';

export interface UserMenuProps {
  user: CurrentUser;
  collapsed?: boolean;
}

export function UserMenu({ user, collapsed = false }: UserMenuProps) {
  const role = roleDisplayName(user.role_name ?? null, user.role_id);
  const devUser = user as { name?: string };
  const userName = devUser.name ?? user.company_name;
  const avatarInitials = devUser.name
    ? devUser.name.split(' ').map((part) => part[0]).join('').toUpperCase()
    : user.company_name.slice(0, 1).toUpperCase();

  return (
    <details className="group relative">
      <summary
        aria-label={messages.userMenu.label}
        className={cn(
          'flex min-h-11 cursor-pointer list-none items-center gap-3 rounded-md py-2 hover:bg-subtle [&::-webkit-details-marker]:hidden',
          collapsed && 'justify-center px-0',
        )}
      >
        <span
          aria-hidden="true"
          className="flex size-8 shrink-0 items-center justify-center rounded-full bg-subtle text-xs font-medium text-primary"
        >
          {avatarInitials}
        </span>
        {collapsed ? null : (
          <span className="min-w-0 flex-1">
            <span className="block truncate text-sm font-medium text-primary">
              {userName}
            </span>
            <span className="block truncate text-xs leading-4 text-muted">{role}</span>
          </span>
        )}
        {collapsed ? null : (
          <ChevronIcon className="size-4 shrink-0 rotate-90 text-muted transition-transform duration-150 group-open:-rotate-90" />
        )}
      </summary>

      <div className="absolute bottom-full left-0 z-20 mb-2 w-full min-w-56 rounded-xl border border-line bg-surface p-2 shadow-popover">
        <div className="px-2 py-2">
          <p className="text-xs text-muted">{messages.userMenu.signedInAs}</p>
          <p className="truncate text-sm font-medium text-primary">{userName}</p>
          <p className="truncate text-sm text-secondary">{role}</p>
        </div>
        <form action="/api/auth/sign-out" method="post" className="border-t border-line pt-2">
          <button
            type="submit"
            className="flex min-h-11 w-full items-center gap-3 rounded-md px-2 text-sm text-secondary hover:bg-subtle hover:text-primary"
          >
            {messages.userMenu.signOut}
          </button>
        </form>
      </div>
    </details>
  );
}
