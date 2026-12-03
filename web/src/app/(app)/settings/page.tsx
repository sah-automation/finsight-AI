import type { Metadata } from 'next';

import { canAccessSettings, capabilitiesFor } from '@/lib/auth/permissions';
import { requireCurrentUser, requirePageAccess } from '@/lib/auth/server-session';
import { messages } from '@/lib/messages';

import { SettingsScreen } from './settings-client';

export const metadata: Metadata = { title: messages.navigation.settings };

export default async function SettingsPage() {
  const user = await requireCurrentUser();
  const permissions = capabilitiesFor(user);
  requirePageAccess(user, canAccessSettings(permissions));

  return <SettingsScreen user={user} permissions={permissions} />;
}
