'use client';

import Link from 'next/link';
import { usePathname } from 'next/navigation';

import {
  ChartIcon,
  ChatIcon,
  DashboardIcon,
  DocIcon,
  type ShellIcon,
  UploadIcon,
} from '@/components/shell/icons';
import { navigationFor, type NavigationId } from '@/lib/auth/permissions';
import { cn } from '@/lib/cn';
import { messages } from '@/lib/messages';

const icons: Record<NavigationId, ShellIcon> = {
  ask: ChatIcon,
  dashboard: DashboardIcon,
  charts: ChartIcon,
  documents: DocIcon,
  upload: UploadIcon,
  settings: ChatIcon,
};

export interface NavLinksProps {
  permissions: readonly string[];
  collapsed?: boolean;
  onNavigate?: () => void;
}

export function NavLinks({ permissions, collapsed = false, onNavigate }: NavLinksProps) {
  const pathname = usePathname();
  const items = navigationFor(permissions).filter((item) => item.id !== 'settings');

  if (items.length === 0) {
    return <p className="px-2 text-sm text-muted">{messages.permission.denied}</p>;
  }

  return (
    <nav aria-label={messages.navigation.primaryLabel}>
      <ul className="flex flex-col gap-0.5">
        {items.map((item) => {
          const Icon = icons[item.id];
          const active = pathname === item.href || pathname.startsWith(`${item.href}/`);
          return (
            <li key={item.id}>
              <Link
                href={item.href}
                aria-current={active ? 'page' : undefined}
                title={collapsed ? messages.navigation[item.id] : undefined}
                onClick={onNavigate}
                className={cn(
                  'flex h-11 items-center gap-2 rounded-md px-3 text-sm transition-colors duration-150 sm:h-9',
                  collapsed && 'justify-center px-0',
                  active
                    ? 'bg-subtle font-medium text-primary'
                    : 'text-secondary hover:bg-subtle hover:text-primary',
                )}
              >
                <Icon className="size-4 shrink-0" />
                {!collapsed ? <span>{messages.navigation[item.id]}</span> : null}
              </Link>
            </li>
          );
        })}
      </ul>
    </nav>
  );
}
