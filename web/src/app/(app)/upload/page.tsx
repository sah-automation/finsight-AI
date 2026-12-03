import type { Metadata } from 'next';

import { canUpload, capabilitiesFor } from '@/lib/auth/permissions';
import { requireCurrentUser, requirePageAccess } from '@/lib/auth/server-session';
import { messages } from '@/lib/messages';
import UploadForm from './upload-form';

export const metadata: Metadata = { title: messages.navigation.upload };

interface UploadPageProps {
  /** `?type=update` — the Documents drawer's "Update document" hand-off. */
  searchParams: Promise<{ type?: string | string[] }>;
}

export default async function UploadPage({ searchParams }: UploadPageProps) {
  const user = await requireCurrentUser();
  const permissions = capabilitiesFor(user);
  requirePageAccess(user, canUpload(permissions));
  const params = await searchParams;
  const type = Array.isArray(params.type) ? params.type[0] : params.type;

  return <UploadForm user={user} permissions={permissions} initialUploadType={type} />;
}
