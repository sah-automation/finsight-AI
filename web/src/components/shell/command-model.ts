import {
  navigationFor,
  settingsSectionsFor,
  type NavigationId,
  type SettingsSectionId,
} from '@/lib/auth/permissions';
import { messages } from '@/lib/messages';

export type CommandGroupId = 'goTo' | 'settings' | 'help' | 'account';
export type CommandAction =
  | { kind: 'route'; href: string }
  | { kind: 'shortcuts' }
  | { kind: 'signOut' };

export interface ShellCommand {
  id: string;
  label: string;
  group: CommandGroupId;
  action: CommandAction;
}

const pageOrder: readonly NavigationId[] = [
  'dashboard',
  'ask',
  'charts',
  'documents',
  'upload',
];

const pageLabels: Record<NavigationId, string> = {
  ask: messages.navigation.ask,
  dashboard: messages.navigation.dashboard,
  charts: messages.navigation.charts,
  documents: messages.navigation.documents,
  upload: messages.navigation.upload,
  settings: messages.navigation.settings,
};

const settingsLabels: Record<SettingsSectionId, string> = {
  profile: messages.shell.settingsSections.profile,
  notifications: messages.shell.settingsSections.notifications,
  users: messages.shell.settingsSections.users,
  audit: messages.shell.settingsSections.audit,
  cost: messages.shell.settingsSections.cost,
};

function pageCommand(
  id: NavigationId,
  href: string,
  label: string,
): ShellCommand {
  return {
    id: `go-to-${id}`,
    label,
    group: 'goTo',
    action: { kind: 'route', href },
  };
}

/** Builds the command list from API capabilities, never from a role name. */
export function commandsFor(permissions: readonly string[]): ShellCommand[] {
  const availablePages = navigationFor(permissions).filter(
    (item) => item.id !== 'settings',
  );
  const pages = pageOrder.flatMap((id) => {
    const item = availablePages.find((candidate) => candidate.id === id);
    if (!item) return [];
    const label = id === 'upload' ? messages.documents.upload : pageLabels[id];
    return [pageCommand(id, item.href, label)];
  });
  const settings = settingsSectionsFor(permissions).map((section) => ({
    id: `settings-${section.id}`,
    label: settingsLabels[section.id],
    group: 'settings' as const,
    action: { kind: 'route' as const, href: section.href },
  }));

  return [
    ...pages,
    ...settings,
    {
      id: 'help-shortcuts',
      label: messages.shell.keyboardShortcuts,
      group: 'help',
      action: { kind: 'shortcuts' },
    },
    {
      id: 'account-sign-out',
      label: messages.userMenu.signOut,
      group: 'account',
      action: { kind: 'signOut' },
    },
  ];
}

export function commandGroupLabel(group: CommandGroupId): string {
  if (group === 'goTo') return messages.shell.goTo;
  if (group === 'settings') return messages.navigation.settings;
  if (group === 'help') return messages.shell.help;
  return messages.shell.account;
}
