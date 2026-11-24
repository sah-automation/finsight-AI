import type { Metadata } from 'next';

import { EmptyState } from '@/components/ui/empty-state';
import { PageHeader } from '@/components/ui/page-header';
import { canAccessSettings, capabilitiesFor } from '@/lib/auth/permissions';
import { requireCurrentUser, requirePageAccess } from '@/lib/auth/server-session';
import { messages } from '@/lib/messages';

export const metadata: Metadata = { title: messages.navigation.settings };

export default async function SettingsPage() {
  const user = await requireCurrentUser();
  requirePageAccess(user, canAccessSettings(capabilitiesFor(user)));

  return (
    <div className="space-y-6 px-4 pb-6 sm:px-6 shell:px-8 shell:py-8">
      <PageHeader title={messages.navigation.settings} />
      <EmptyState title={messages.settings.empty} />
    </div>
  );
}
