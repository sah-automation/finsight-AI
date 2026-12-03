import type { Metadata } from 'next';

import { capabilitiesFor } from '@/lib/auth/permissions';
import { requireCurrentUser, requirePageAccess } from '@/lib/auth/server-session';
import { messages } from '@/lib/messages';

import { ChartsScreen } from './charts-client';

export const metadata: Metadata = { title: messages.navigation.charts };

export default async function ChartsPage() {
  const user = await requireCurrentUser();
  const permissions = capabilitiesFor(user);
  requirePageAccess(user, permissions.includes('kpi_view'));

  return <ChartsScreen user={user} permissions={permissions} />;
}
