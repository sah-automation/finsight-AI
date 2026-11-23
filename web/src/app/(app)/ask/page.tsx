import type { Metadata } from 'next';

import { canAsk, capabilitiesFor } from '@/lib/auth/permissions';
import { requireCurrentUser, requirePageAccess } from '@/lib/auth/server-session';
import { messages } from '@/lib/messages';
import AskScreen from './ask-screen';

export const metadata: Metadata = { title: messages.navigation.ask };

export default async function AskPage() {
  const user = await requireCurrentUser();
  const permissions = capabilitiesFor(user);
  requirePageAccess(user, canAsk(permissions));

  return <AskScreen user={user} permissions={permissions} />;
}
