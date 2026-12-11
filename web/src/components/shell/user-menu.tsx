import { useRef } from 'react';

import type { CurrentUser } from '@/lib/auth/current-user';
import { cn } from '@/lib/cn';
import { messages, roleDisplayName } from '@/lib/messages';
import { profileInitials } from '@/lib/profile/initials';

import { ChevronIcon, CloseIcon } from './icons';

export interface UserMenuProps {
  user: CurrentUser;
  collapsed?: boolean;
}

export function UserMenu({ user, collapsed = false }: UserMenuProps) {
  const role = roleDisplayName(user.role_name ?? null, user.role_id);
  const userName = user.name ?? user.company_name;
  const avatarInitials = profileInitials(user.name, user.company_name);

  const detailsRef = useRef<HTMLDetailsElement>(null);
  const summaryRef = useRef<HTMLElement>(null);

  const closePopup = () => {
    detailsRef.current?.removeAttribute('open');
    summaryRef.current?.focus();
  };

  return (
    <details ref={detailsRef} className="group relative" data-testid="user-menu">
      <summary
        ref={summaryRef}
        // No aria-label: the accessible name is computed from the visible
        // name + role text, so there can be no label/content mismatch
        // (axe label-content-name-mismatch, UI_STANDARDS §14).
        className={cn(
          'flex min-h-11 cursor-pointer list-none items-center gap-3 rounded-md py-2 hover:bg-subtle [&::-webkit-details-marker]:hidden',
          collapsed && 'justify-center px-0',
        )}
      >
        <span
          aria-hidden="true"
          className="flex size-8 shrink-0 items-center justify-center overflow-hidden rounded-full bg-subtle text-xs font-medium text-primary"
        >
          {user.photo ? (
            // Presigned URL from the current-user API. Decorative: the visible
            // name beside it already provides the accessible name.
            <img src={user.photo} alt="" className="size-full object-cover" />
          ) : (
            avatarInitials
          )}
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

      <div
        className={cn(
          'absolute bottom-full z-20 mb-2 rounded-xl border border-line bg-surface p-2 shadow-popover',
          // Flush with the sidebar's edges (the summary sits inside the
          // sidebar's own padding), or fly out from the collapsed rail.
          collapsed ? 'left-0 w-56' : '-left-4 w-[calc(100%+2rem)]',
        )}
      >
        <div className="flex items-start justify-between gap-2 px-2 py-2">
          <div className="min-w-0">
            <p className="text-xs text-muted">{messages.userMenu.signedInAs}</p>
            <p className="truncate text-sm font-medium text-primary">{userName}</p>
            <p className="truncate text-sm text-secondary">{role}</p>
          </div>
          <button
            type="button"
            aria-label={messages.actions.close}
            onClick={closePopup}
            className="flex size-8 shrink-0 items-center justify-center rounded-md text-secondary hover:bg-subtle hover:text-primary"
          >
            <CloseIcon className="size-4" />
          </button>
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
