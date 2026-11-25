import type { Metadata } from 'next';

import { capabilitiesFor } from '@/lib/auth/permissions';
import { requireCurrentUser, requirePageAccess } from '@/lib/auth/server-session';
import { messages } from '@/lib/messages';

import { AskScreen } from './ask-screen';

export const metadata: Metadata = { title: messages.navigation.ask };

export default async function AskPage() {
  const user = await requireCurrentUser();
  const permissions = capabilitiesFor(user);
  requirePageAccess(user, capabilitiesFor(user).includes('read'));

  return <AskScreen user={user} permissions={permissions} />;
}
