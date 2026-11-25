import { describe, expect, it } from 'vitest';

import {
  canAsk,
  canManageSettings,
  canUpload,
  canViewAudit,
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
const systemAdmin = ['manage_settings', 'manage_users', 'view_audit_log'];

describe('permissions', () => {
  it('builds navigation from API capabilities, not role names', () => {
    expect(navigationFor(executive).map((item) => item.id)).toEqual([
      'ask',
      'dashboard',
      'charts',
      'documents',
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
    expect(navigationFor(systemAdmin).map((item) => item.id)).toEqual(['settings']);
    expect(navigationFor([])).toEqual([]);
  });

  it('uses the current-user actions field without inferring access from a role', () => {
    expect(
      capabilitiesFor({
        role: 'system_admin',
        actions: ['read'],
        permission_actions: ['manage_settings'],
        permissions: ['manage_users'],
      }),
    ).toEqual(['read']);
  });

  it('builds settings sections from API capabilities', () => {
    expect(settingsSectionsFor(systemAdmin).map((section) => section.id)).toEqual([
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
    expect(landingPath(systemAdmin)).toBe('/settings');
    expect(landingPath([])).toBe('/permission-denied');
  });

  // Issue #388: the Documents page guard is `requirePageAccess(user,
  // canViewDocuments(permissions))`, so a role without `read` is redirected to
  // /permission-denied. System Admin holds no read capability.
  it('denies the Documents page to System Admin and capability-free users', () => {
    expect(canViewDocuments(systemAdmin)).toBe(false);
    expect(canViewDocuments([])).toBe(false);
    expect(canViewDocuments(executive)).toBe(true);
    expect(canViewDocuments(planner)).toBe(true);
    expect(canViewDocuments(auditor)).toBe(true);
  });
});
