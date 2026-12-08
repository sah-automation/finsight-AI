import 'server-only';

import type { CurrentUser, CurrentUserClient } from '@/lib/auth/current-user';
import { BackendUnavailableError } from '@/lib/auth/types';

/**
 * Mock current user client for local development.
 * Extracts user info from mock tokens instead of calling backend.
 * ONLY use in development - never in production.
 */
export class MockCurrentUserClient implements CurrentUserClient {
  private readonly users = new Map<string, CurrentUser>([
    ['admin@testcompany.com', {
      company_id: 'aacd404c-30bf-49ec-8675-985b1c308a2e',
      company_name: 'Test Company',
      company_display_name: 'Test Company',
      role: 'corporate_finance_planners',
      role_id: 'corporate_finance_planners',
      name: 'Priya Nair',
      email: 'admin@testcompany.com',
      photo: null,
      permissions: ['chart_export', 'dashboard_edit_layout', 'dashboard_view', 'delete', 'document_purge', 'kpi_export', 'kpi_view', 'read', 'update', 'upload', 'view_original'],
      category_permissions: {
        invoice: ['read', 'upload', 'update', 'delete', 'view_original'],
        bank_statement: ['read', 'upload', 'update', 'delete', 'view_original'],
        financial_statement: ['read', 'upload', 'update', 'delete', 'view_original'],
        budget: ['read', 'upload', 'update', 'delete', 'view_original'],
        contract: ['read', 'upload', 'update', 'delete', 'view_original'],
        board_report: ['read', 'upload', 'update', 'delete', 'view_original'],
      },
    }],
    ['user@testcompany.com', {
      company_id: 'aacd404c-30bf-49ec-8675-985b1c308a2e',
      company_name: 'Test Company',
      company_display_name: 'Test Company',
      role: 'corporate_finance_planners',
      role_id: 'corporate_finance_planners',
      name: 'Daniel Okoye',
      email: 'user@testcompany.com',
      photo: null,
      permissions: ['chart_export', 'dashboard_edit_layout', 'dashboard_view', 'document_purge', 'kpi_export', 'kpi_view', 'read', 'upload'],
      category_permissions: {
        invoice: ['read', 'upload'],
        bank_statement: ['read', 'upload'],
      },
    }],
    // The identity the forgot-password walk resets, kept apart from the
    // others so the local flows keep their passwords.
    ['reset@testcompany.com', {
      company_id: 'aacd404c-30bf-49ec-8675-985b1c308a2e',
      company_name: 'Test Company',
      company_display_name: 'Test Company',
      role: 'corporate_finance_planners',
      role_id: 'corporate_finance_planners',
      name: 'Daniel Okoye',
      email: 'reset@testcompany.com',
      photo: null,
      permissions: ['chart_export', 'dashboard_edit_layout', 'dashboard_view', 'document_purge', 'kpi_export', 'kpi_view', 'read', 'upload'],
      category_permissions: {
        invoice: ['read', 'upload'],
        bank_statement: ['read', 'upload'],
      },
    }],
    // Company Admin: `config/permissions.yaml` role_actions for company_admin.
    // Seeded so the capability-gated Settings panes (Users, Audit log) are
    // reachable locally — Cost view is executive-only and therefore hidden.
    // The two identities above are Corporate Finance & Planners and therefore
    // only ever see Profile and Notifications, exactly as the prototype hides
    // them.
    ['companyadmin@testcompany.com', {
      company_id: 'aacd404c-30bf-49ec-8675-985b1c308a2e',
      company_name: 'Test Company',
      company_display_name: 'Test Company',
      role: 'company_admin',
      role_id: 'company_admin',
      name: 'Priya Nair',
      email: 'companyadmin@testcompany.com',
      photo: null,
      permissions: ['manage_users', 'manage_settings', 'view_audit_log', 'view_documents'],
      category_permissions: {},
    }],
    ['restricted@testcompany.com', {
      company_id: 'aacd404c-30bf-49ec-8675-985b1c308a2e',
      company_name: 'Test Company',
      company_display_name: 'Test Company',
      role: 'restricted_reviewer',
      role_id: 'restricted_reviewer',
      role_name: 'Restricted Reviewer',
      name: 'Rohan Mehta',
      email: 'restricted@testcompany.com',
      photo: null,
      permissions: [],
      category_permissions: {},
    }],
    ['auditor@testcompany.com', {
      company_id: 'aacd404c-30bf-49ec-8675-985b1c308a2e',
      company_name: 'Test Company',
      company_display_name: 'Test Company',
      role: 'audit_compliance',
      role_id: 'audit_compliance',
      role_name: 'Audit & Compliance',
      name: 'Meera Shah',
      email: 'auditor@testcompany.com',
      photo: null,
      permissions: ['view_audit_log'],
      category_permissions: {},
    }],
    ['manager@testcompany.com', {
      company_id: 'aacd404c-30bf-49ec-8675-985b1c308a2e',
      company_name: 'Test Company',
      company_display_name: 'Test Company',
      role: 'company_admin',
      role_id: 'company_admin',
      role_name: 'Company Admin',
      name: 'Priya Nair',
      email: 'manager@testcompany.com',
      photo: null,
      permissions: ['manage_users', 'manage_settings'],
      category_permissions: {},
    }],
    // Newly onboarded company admin who must set a new password on first sign-in.
    ['newadmin@testcompany.com', {
      company_id: 'aacd404c-30bf-49ec-8675-985b1c308a2e',
      company_name: 'Test Company',
      company_display_name: 'Test Company',
      role: 'company_admin',
      role_id: 'company_admin',
      role_name: 'Company Admin',
      name: 'New Admin',
      email: 'newadmin@testcompany.com',
      photo: null,
      permissions: ['manage_users', 'manage_settings', 'view_audit_log', 'view_documents'],
      category_permissions: {},
    }],
  ]);

  addUser(email: string, user: CurrentUser): void {
    this.users.set(email.toLowerCase(), user);
  }

  async fetch(accessToken: string): Promise<CurrentUser> {
    // Extract email from mock token: "mock-access-token-email@domain.com-timestamp"
    const match = accessToken.match(/^mock-access-token-(.+)-\d+$/);
    if (!match) {
      throw new BackendUnavailableError('Invalid mock access token');
    }
    const email = (match[1] ?? '').toLowerCase();
    const user = this.users.get(email);
    if (!user) {
      throw new BackendUnavailableError(`User not found: ${email}`);
    }
    return user;
  }
}

/**
 * Singleton for development use.
 * In production, this should never be used.
 */
let devMockClient: MockCurrentUserClient | null = null;

export function getDevMockCurrentUserClient(): MockCurrentUserClient {
  if (process.env.NODE_ENV === 'production') {
    throw new Error('MockCurrentUserClient must not be used in production');
  }
  devMockClient ??= new MockCurrentUserClient();
  return devMockClient;
}

export function resetDevMockCurrentUserClientForTests(): void {
  devMockClient = null;
}
