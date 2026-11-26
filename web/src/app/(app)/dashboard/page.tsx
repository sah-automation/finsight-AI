import type { Metadata } from 'next';

import { capabilitiesFor } from '@/lib/auth/permissions';
import { requireCurrentUser, requirePageAccess } from '@/lib/auth/server-session';
import { messages } from '@/lib/messages';

import { DashboardScreen } from './dashboard-client';

export const metadata: Metadata = { title: messages.navigation.dashboard };

export default async function DashboardPage() {
  const user = await requireCurrentUser();
  const permissions = capabilitiesFor(user);
  requirePageAccess(user, permissions.includes('dashboard_view'));

  return <DashboardScreen user={user} permissions={permissions} />;
}
