import { Shell } from '@/components/Shell';
import { requireCurrentUser } from '@/lib/auth/server-session';

export const dynamic = 'force-dynamic';

export default async function AuthenticatedLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  const user = await requireCurrentUser();
  return <Shell user={user}>{children}</Shell>;
}
