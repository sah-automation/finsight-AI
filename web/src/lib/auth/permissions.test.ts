import { describe, expect, it } from 'vitest';

import {
  canAccessSettings,
  canAsk,
  canManageSettings,
  canReceiveNotification,
  canUpload,
  canViewAudit,
  canViewCost,
  canViewDocuments,
  capabilitiesFor,
  landingPath,
  navigationFor,
  settingsSectionsFor,
} from '@/lib/auth/permissions';

const executive = [
  'approve',
  'read',
  'view_original',
  'dashboard_view',
  'dashboard_edit_layout',
  'chart_export',
  'kpi_view',
  'kpi_export',
  'view_cost',
];
const planner = [
  'delete',
  'read',
  'update',
  'upload',
  'view_original',
  'dashboard_view',
  'dashboard_edit_layout',
  'chart_export',
  'kpi_view',
  'kpi_export',
  'document_purge',
];
const auditor = [
  'read',
  'view_audit_log',
  'view_original',
  'dashboard_view',
  'chart_export',
  'kpi_view',
  'kpi_export',
];
const companyAdmin = ['manage_settings', 'manage_users', 'view_audit_log', 'view_documents'];

describe('permissions', () => {
  it('builds navigation from API capabilities, not role names', () => {
    expect(navigationFor(executive).map((item) => item.id)).toEqual([
      'ask',
      'dashboard',
      'charts',
      'documents',
      'settings',
    ]);
    expect(navigationFor(planner).map((item) => item.id)).toEqual([
      'ask',
      'dashboard',
      'charts',
      'documents',
      'upload',
    ]);
    expect(navigationFor(auditor).map((item) => item.id)).toEqual([
      'ask',
      'dashboard',
      'charts',
      'documents',
      'settings',
    ]);
    expect(navigationFor(companyAdmin).map((item) => item.id)).toEqual([
      'documents',
      'settings',
    ]);
    expect(navigationFor([])).toEqual([]);
  });

  it('uses the current-user actions field without inferring access from a role', () => {
    expect(
      capabilitiesFor({
        role: 'company_admin',
        actions: ['read'],
        permission_actions: ['manage_settings'],
        permissions: ['manage_users'],
      }),
    ).toEqual(['read']);
  });

  it('builds settings sections from API capabilities', () => {
    expect(settingsSectionsFor(companyAdmin).map((section) => section.id)).toEqual([
      'profile',
      'notifications',
      'users',
      'audit',
    ]);
    expect(settingsSectionsFor(auditor).map((section) => section.id)).toEqual([
      'profile',
      'notifications',
      'audit',
    ]);
    expect(settingsSectionsFor(planner).map((section) => section.id)).toEqual([
      'profile',
      'notifications',
    ]);
  });

  // Issue #390: Cost view follows the prototype's role visibility — only
  // Executive Leadership gets it via `view_cost`, which `config/permissions.yaml`
  // grants to that role alone (not System Admin).
  it('shows the Cost view pane only where the API grants view_cost', () => {
    expect(settingsSectionsFor(executive).map((section) => section.id)).toEqual([
      'profile',
      'notifications',
      'cost',
    ]);
    expect(settingsSectionsFor(planner)).toHaveLength(2);
    expect(settingsSectionsFor(auditor)).toHaveLength(3);
    expect(settingsSectionsFor(companyAdmin).map((section) => section.id)).toEqual([
      'profile',
      'notifications',
      'users',
      'audit',
    ]);
    expect(settingsSectionsFor([]).map((section) => section.id)).toEqual([
      'profile',
      'notifications',
    ]);

    expect(canViewCost(executive)).toBe(true);
    expect(canViewCost(companyAdmin)).toBe(false);
    expect(canViewCost(planner)).toBe(false);
    expect(canViewCost(auditor)).toBe(false);
    expect(canViewCost([])).toBe(false);
  });

  it('keeps an unknown or forbidden section from blocking Settings access', () => {
    // An unknown hash falls back to Profile, so access only needs one pane.
    expect(canAccessSettings(executive)).toBe(true);
    expect(canAccessSettings([])).toBe(true);
  });

  it('keeps audit and executive navigation read-only', () => {
    expect(canUpload(auditor)).toBe(false);
    expect(canManageSettings(auditor)).toBe(false);
    expect(canViewAudit(auditor)).toBe(true);
    expect(canAsk(auditor)).toBe(true);
    expect(canUpload(executive)).toBe(false);
  });

  it('lands executives and planners on Ask and admins on settings', () => {
    expect(landingPath(executive)).toBe('/ask');
    expect(landingPath(planner)).toBe('/ask');
    expect(landingPath(auditor)).toBe('/ask');
    expect(landingPath(companyAdmin)).toBe('/settings');
    expect(landingPath([])).toBe('/permission-denied');
  });

  // Company Admin holds view_documents (prototype: docs: true for all roles
  // including admin) but no `read`, so they see Documents read-only and
  // cannot Ask (canAsk still keys on `read` alone).
  it('allows the Documents page to Company Admin (read-only, no Ask)', () => {
    expect(canViewDocuments(companyAdmin)).toBe(true);
    expect(canViewDocuments([])).toBe(false);
    expect(canViewDocuments(executive)).toBe(true);
    expect(canViewDocuments(planner)).toBe(true);
    expect(canViewDocuments(auditor)).toBe(true);
  });

  it('keeps Company Admin from Asking (Ask still keys on read alone)', () => {
    expect(canAsk(companyAdmin)).toBe(false);
    expect(canAsk(executive)).toBe(true);
  });

  it('hides upload-related notification toggles from read-only roles', () => {
    expect(canReceiveNotification(planner, 'ingestion_complete')).toBe(true);
    expect(canReceiveNotification(planner, 'job_failed')).toBe(true);
    expect(canReceiveNotification(planner, 'dashboard_stale')).toBe(true);
    expect(canReceiveNotification(planner, 'weekly_digest')).toBe(true);

    expect(canReceiveNotification(companyAdmin, 'ingestion_complete')).toBe(false);
    expect(canReceiveNotification(companyAdmin, 'job_failed')).toBe(false);
    expect(canReceiveNotification(companyAdmin, 'dashboard_stale')).toBe(false);
    expect(canReceiveNotification(companyAdmin, 'weekly_digest')).toBe(true);

    expect(canReceiveNotification(auditor, 'ingestion_complete')).toBe(false);
    expect(canReceiveNotification(auditor, 'dashboard_stale')).toBe(true);
    expect(canReceiveNotification(executive, 'job_failed')).toBe(false);
    expect(canReceiveNotification(executive, 'dashboard_stale')).toBe(true);
  });
});
