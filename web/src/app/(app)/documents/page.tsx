import type { Metadata } from 'next';

import { canViewDocuments, capabilitiesFor } from '@/lib/auth/permissions';
import { requireCurrentUser, requirePageAccess } from '@/lib/auth/server-session';
import { messages } from '@/lib/messages';
import DocumentsLibrary from './documents-library';

export const metadata: Metadata = { title: messages.navigation.documents };

export default async function DocumentsPage() {
  const user = await requireCurrentUser();
  const permissions = capabilitiesFor(user);
  requirePageAccess(user, canViewDocuments(permissions));

  return <DocumentsLibrary user={user} permissions={permissions} />;
}
