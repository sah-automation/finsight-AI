/**
 * Permission-derived navigation and page access.
 *
 * Components and route guards call these helpers. They never branch on a role
 * name. The permission list always comes from the backend current-user
 * endpoint, which reads `config/permissions.yaml`.
 */

export type PermissionAction =
  | 'read'
  | 'upload'
  | 'update'
  | 'delete'
  | 'view_original'
  | 'approve'
  | 'manage_users'
  | 'manage_settings'
  | 'view_audit_log'
  | 'view_cost'
  | 'dashboard_view'
  | 'dashboard_edit_layout'
  | 'chart_export'
  | 'kpi_view'
  | 'kpi_export'
  | 'document_purge'
  | 'view_documents';

export type NavigationId =
  | 'ask'
  | 'dashboard'
  | 'charts'
  | 'documents'
  | 'upload'
  | 'settings';

export type SettingsSectionId =
  | 'profile'
  | 'notifications'
  | 'users'
  | 'audit'
  | 'cost';

export interface NavigationItem {
  id: NavigationId;
  href: string;
  requiredAction: PermissionAction | readonly PermissionAction[];
}

export interface SettingsSection {
  id: SettingsSectionId;
  href: string;
  requiredAction?: PermissionAction;
}

export interface CapabilitySource {
  role?: string;
  actions?: readonly string[];
  permission_actions?: readonly string[];
  permissions?: readonly string[];
}

const navigation: readonly NavigationItem[] = [
  { id: 'ask', href: '/ask', requiredAction: 'read' },
  { id: 'dashboard', href: '/dashboard', requiredAction: 'dashboard_view' },
  { id: 'charts', href: '/charts', requiredAction: 'kpi_view' },
  { id: 'documents', href: '/documents', requiredAction: ['read', 'view_documents'] },
  { id: 'upload', href: '/upload', requiredAction: 'upload' },
  {
    id: 'settings',
    href: '/settings',
    requiredAction: ['manage_settings', 'manage_users', 'view_audit_log', 'view_cost'],
  },
];

const settingsSections: readonly SettingsSection[] = [
  { id: 'profile', href: '/settings#profile' },
  { id: 'notifications', href: '/settings#notifications' },
  { id: 'users', href: '/settings#users', requiredAction: 'manage_users' },
  { id: 'audit', href: '/settings#audit', requiredAction: 'view_audit_log' },
  { id: 'cost', href: '/settings#cost', requiredAction: 'view_cost' },
];

/**
 * Selects the authoritative capability list returned by the current-user API.
 * The role is accepted only to make it explicit that it is never used for
 * access decisions.
 */
export function capabilitiesFor(user: CapabilitySource): readonly string[] {
  return user.actions ?? user.permission_actions ?? user.permissions ?? [];
}

export function hasPermission(
  permissions: readonly string[],
  action: PermissionAction | readonly PermissionAction[],
): boolean {
  const required = typeof action === 'string' ? [action] : action;
  return required.some((candidate) => permissions.includes(candidate));
}

export function canAsk(permissions: readonly string[]): boolean {
  return hasPermission(permissions, 'read');
}

export function canViewDocuments(permissions: readonly string[]): boolean {
  return hasPermission(permissions, ['read', 'view_documents']);
}

export function canUpload(permissions: readonly string[]): boolean {
  return hasPermission(permissions, 'upload');
}

export function canManageSettings(permissions: readonly string[]): boolean {
  return hasPermission(permissions, ['manage_settings', 'manage_users']);
}

export function canAccessSettings(permissions: readonly string[]): boolean {
  return settingsSectionsFor(permissions).length > 0;
}

export function canViewAudit(permissions: readonly string[]): boolean {
  return hasPermission(permissions, 'view_audit_log');
}

/**
 * Notification events whose toggles only make sense for users who can act on
 * them. Upload-related events stay hidden from read-only roles (for example
 * Company Admin), while events without an entry here are available to all.
 */
const notificationEventRequirements: Record<string, readonly PermissionAction[]> = {
  ingestion_complete: ['upload'],
  job_failed: ['upload'],
  dashboard_stale: ['read', 'dashboard_view'],
};

export function canReceiveNotification(
  permissions: readonly string[],
  eventType: string,
): boolean {
  const required = notificationEventRequirements[eventType];
  if (required === undefined) return true;
  return hasPermission(permissions, required);
}

/** Cost view is the System Admin and Executive Leadership pane (ADR-0014). */
export function canViewCost(permissions: readonly string[]): boolean {
  return hasPermission(permissions, 'view_cost');
}

export function navigationFor(permissions: readonly string[]): NavigationItem[] {
  return navigation.filter((item) => hasPermission(permissions, item.requiredAction));
}

export function settingsSectionsFor(
  permissions: readonly string[],
): SettingsSection[] {
  return settingsSections.filter(
    (section) =>
      section.requiredAction === undefined ||
      hasPermission(permissions, section.requiredAction),
  );
}

/**
 * Executives and planners land on Ask. Roles that cannot read financial
 * content land on the first permitted administrative screen.
 */
export function landingPath(permissions: readonly string[]): string {
  if (canAsk(permissions)) {
    return '/ask';
  }
  if (canManageSettings(permissions)) {
    return '/settings';
  }
  if (canViewDocuments(permissions)) {
    return '/documents';
  }
  return '/permission-denied';
}
