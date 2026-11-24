/**
 * The single approved frontend message set.
 *
 * Every user-facing system message, error, empty state and action label must
 * come from this module. Components never render raw API or Cognito text.
 */

import { formatFileSize } from '@/lib/upload/limits';

export type SignInErrorCode =
  | 'invalid_credentials'
  | 'account_locked'
  | 'account_not_confirmed'
  | 'password_reset_required'
  | 'temporarily_unavailable'
  | 'invalid_request';

export type SessionReason = 'expired';

export const messages = {
  productName: 'FinSight AI',
  productDescription: 'Ask questions about this company’s documents and verify every number.',
  signIn: {
    title: 'Sign in',
    subtitle:
      'Ask questions about your financial documents. Every number links to its source.',
    emailLabel: 'Work email',
    emailPlaceholder: 'name@company.com',
    passwordLabel: 'Password', // pragma: allowlist secret
    forgotPassword: 'Forgot password?', // pragma: allowlist secret
    submit: 'Sign in',
    submitting: 'Signing in',
    tryAgain: 'Try again',
    invalidCredentials:
      'That email or password doesn’t match. Check both and try again.',
    accountLocked: 'This account is locked. Please contact your administrator.',
    accountNotConfirmed:
      'This account is not confirmed yet. Please check your email or contact your administrator.',
    passwordResetRequired: 'You need to reset your password before you can sign in.', // pragma: allowlist secret
    temporarilyUnavailable:
      'Sign in is temporarily unavailable. Please try again in a few minutes.',
    invalidRequest: 'Enter your email and password to sign in.',
    workspaceNotice: 'Your data stays in your company workspace.',
    accessHelp: 'Need access? Contact your administrator.',
  },
  navigation: {
    ask: 'Ask',
    dashboard: 'Dashboard',
    charts: 'Charts',
    documents: 'Documents',
    upload: 'Upload',
    settings: 'Settings',
    primaryLabel: 'Primary navigation',
    skipToContent: 'Skip to content',
  },
  shell: {
    search: 'Search',
    searchPagesAndActions: 'Search pages and actions',
    commandKeyMac: '⌘ K',
    commandKeyOther: 'Ctrl K',
    openMenu: 'Open menu',
    closeMenu: 'Close menu',
    navigationMenu: 'Navigation menu',
    settingsNavigationLabel: 'Settings navigation',
    collapseSidebar: 'Collapse sidebar',
    expandSidebar: 'Expand sidebar',
    commandMenu: 'Command menu',
    goTo: 'Go to',
    help: 'Help',
    account: 'Account',
    noMatchingCommands: 'No matching commands.',
    commandHint: 'Up and down to move, Enter to open, Esc to close',
    keyboardShortcuts: 'Keyboard shortcuts',
    recentQuestions: 'Recent questions',
    recentQuestionsLabel: 'Recent questions',
    shortcutHelp: {
      focusQuestion: 'Focus the question box (Ask page)',
      closePanels: 'Close a panel, menu or dialog',
      nextCitation: 'Next citation in the source viewer',
      previousCitation: 'Previous citation in the source viewer',
      openCommandMenu: 'Open the command menu',
      showHelp: 'Show this help',
      close: 'Close shortcuts help',
    },
    settingsSections: {
      profile: 'Profile',
      notifications: 'Notifications',
      users: 'Users',
      audit: 'Audit log',
    },
  },
  userMenu: {
    label: 'Account menu',
    signedInAs: 'Signed in as',
    signOut: 'Sign out',
  },
  session: {
    ended: 'Your session ended. Please sign in again.',
  },
  permission: {
    denied: 'You don’t have access to this.',
    body:
      'Your role, {role}, can’t open this page. If you think this is a mistake, ask your administrator.',
    goToHome: 'Go to {page}',
    goBack: 'Go back',
  },
  ask: {
    empty: 'What would you like to know?',
    placeholder: 'Ask about your documents',
  },
  documents: {
    empty: 'No documents yet.',
    loading: 'Loading documents',
    error: 'Documents are temporarily unavailable. Please try again.',
    searchPlaceholder: 'Search documents',
    filterNoResults: 'No documents match your filters.',
    clearFilters: 'Clear filters',
    category: 'Category',
    period: 'Period',
    status: 'Status',
    ingestionState: 'Ingestion state',
    all: 'All',
    upload: 'Upload document',
    delete: 'Delete',
    restore: 'Restore',
    purge: 'Permanently delete',
    recycleBin: 'Recycle bin',
    library: 'Library',
    detailTitle: 'Document details',
    closeDetail: 'Close',
    name: 'Document',
    version: 'Version',
    versions: 'Versions',
    pageCount: 'Pages',
    uploadedBy: 'Uploaded by',
    updated: 'Updated',
    staleContent: 'This document may be affected by a recent change.',
    untitled: 'Untitled document',
    notAvailable: '-',
    deleteConfirm: 'Move this document to the recycle bin?',
    purgeConfirm: 'Permanently delete this document? This cannot be undone.',
    restoreWithin: 'It can be restored within the retention period.',
    deleteSuccess: 'Document moved to the recycle bin.',
    purgeSuccess: 'Document permanently deleted.',
    restoreSuccess: 'Document restored.',
    mutating: 'Updating documents',
  },
  upload: {
    empty: 'Upload a document to get started.',
    title: 'Upload document',
    headerSubtitle: 'PDF, Excel, CSV or Word. Up to 50 MB per file.',
    uploadType: 'Upload type',
    new: 'New',
    update: 'Update',
    category: 'Document category',
    categoryPlaceholder: 'Select a category',
    period: 'Period',
    periodHint: '2026-Q3 or 2026-09',
    periodHelper: 'Use 2026-Q3 for a quarter or 2026-09 for a month.',
    status: 'Status',
    draft: 'Draft',
    final: 'Final',
    replaces: 'Document to replace',
    replacesPlaceholder: 'Search by name',
    replacesHint: 'Choose the document this upload replaces.',
    file: 'File',
    chooseFiles: 'Choose files to upload',
    dragFilesHere: 'Drag files here',
    orChooseFiles: ' or choose from your computer',
    cancel: 'Cancel',
    viewInDocuments: 'View in Documents',
    backToDocuments: 'Back to Documents',
    submit: 'Upload document',
    loading: 'Preparing upload',
    uploading: 'Uploading file',
    checkingFile: 'Checking file',
    scanRejected: 'Scanned files can’t be read in this setup. Please upload a digital file.',
    scanRejectedVirus: 'This file was rejected during security scanning.',
    duplicateTitle: 'This looks like an existing document.',
    duplicateBody: (
      fileName: string,
      category: string,
      period: string,
      version: string | null,
    ) =>
      `“${fileName}” (${category}, ${period}, version ${version ?? '1'}) already exists. Update it instead?`,
    updateExisting: 'Update the existing one',
    uploadAsNew: 'Upload as new anyway',
    partitionMissing: 'This company isn’t set up for uploads yet. Please contact your administrator.',
    success: 'Your upload is queued. It will show as Ready when processing finishes.',
    error: 'Upload failed. Please try again.',
    validationRequired: 'Required',
    fileRequired: 'Choose at least one file to upload.',
    fileTypeRejected: 'This file type isn’t allowed.',
    fileTooLarge: 'This file is larger than the limit.',
    fileSize: (bytes: number) => formatFileSize(bytes),
    removeFile: (name: string) => `Remove ${name}`,
    categoryDisplayName: (raw: string) => {
      const sentence = raw.trim().toLowerCase().replace(/[_-]+/g, ' ');
      if (!sentence) return raw;
      return sentence.charAt(0).toUpperCase() + sentence.slice(1);
    },
    allowedTypes: 'PDF, XLSX, XLS, CSV, DOCX. Up to 50 MB each.',
    progressLabel: 'Upload progress',
    storageUnavailable: 'Storage is unavailable. Please try again.',
    uploadLinkRejected: 'Upload link was rejected. Please try again.',
  },
  settings: {
    empty: 'Settings for this workspace appear here.',
  },
  working: {
    search: 'Searching documents',
    numbers: 'Checking numbers',
    sources: 'Verifying sources',
  },
  results: {
    wakingUp: 'Waking up, please wait.',
    stillWorking: 'Still working on your question.',
    stopped: 'Stopped. Ask again or rephrase.',
    busy: 'We’re busy right now. Please try again in a moment.',
    temporarilyUnavailable: 'Temporarily unavailable. Please try again.',
    insufficientData: 'I don’t have enough data to answer this.',
    needsReview: 'Needs review. Some numbers couldn’t be read with confidence.',
  },
  dashboard: {
    figuresPreparing: 'Figures are being prepared.',
    noFigures: 'No figures yet',
    askFinanceTeam: 'Ask your finance team to upload documents.',
    layoutChanged:
      'The layout changed elsewhere. Check the current layout and save again to reapply.',
  },
  actions: {
    tryAgain: 'Try again',
    copy: 'Copy',
    close: 'Close',
    copyCitation: 'Copy citation',
    reportWrongSource: 'Report wrong source',
    openFullDocument: 'Open full document',
    next: 'Next',
    previous: 'Previous',
    page: 'Page',
    version: 'Version',
  },
  sourceViewer: {
    loading: 'Loading source',
    error: 'Source temporarily unavailable. Please try again.',
    notAvailable: 'This source is not available.',
    needsReview: 'Needs review. Some numbers couldn’t be read with confidence.',
    newerVersionAvailable: 'A newer version of this document exists.',
    viewNewerVersion: 'View newer version',
    citation: 'Citation',
    noContent: 'No content available for this citation.',
    textContent: 'Text',
    tableContent: 'Table',
  },
} as const;

const signInMessageByCode: Record<SignInErrorCode, string> = {
  invalid_credentials: messages.signIn.invalidCredentials,
  account_locked: messages.signIn.accountLocked,
  account_not_confirmed: messages.signIn.accountNotConfirmed,
  password_reset_required: messages.signIn.passwordResetRequired,
  temporarily_unavailable: messages.signIn.temporarilyUnavailable,
  invalid_request: messages.signIn.invalidRequest,
};

export function signInMessage(code: SignInErrorCode | null | undefined): string | null {
  return code ? signInMessageByCode[code] : null;
}

export function isSignInErrorCode(value: unknown): value is SignInErrorCode {
  return typeof value === 'string' && value in signInMessageByCode;
}

const roleLabels: Record<string, string> = {
  executive_leadership: 'Executive Leadership',
  corporate_finance_planners: 'Corporate Finance & Planners',
  audit_compliance: 'Audit & Compliance',
  system_admin: 'System Admin',
};

/**
 * Display-only role label. Access decisions never use this mapping.
 */
export function roleDisplayName(roleName: string | null, roleId: string): string {
  if (roleName && roleName.trim()) {
    return roleName;
  }
  return roleLabels[roleId] ?? 'Role unavailable';
}
