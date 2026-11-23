import type { Metadata } from 'next';

import { canUpload, capabilitiesFor } from '@/lib/auth/permissions';
import { requireCurrentUser, requirePageAccess } from '@/lib/auth/server-session';
import { messages } from '@/lib/messages';
import UploadForm from './upload-form';

export const metadata: Metadata = { title: messages.navigation.upload };

export default async function UploadPage() {
  const user = await requireCurrentUser();
  const permissions = capabilitiesFor(user);
  requirePageAccess(user, canUpload(permissions));

  return <UploadForm user={user} permissions={permissions} />;
}
