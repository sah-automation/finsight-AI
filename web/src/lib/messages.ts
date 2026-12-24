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
  | 'session_rejected'
  | 'temporarily_unavailable'
  | 'invalid_request';

export type ForgotPasswordErrorCode =
  | 'invalid_code'
  | 'expired_code'
  | 'password_policy_violation'
  | 'temporarily_unavailable'
  | 'invalid_request';

export type SessionReason = 'expired';

const COST_MONTH_NAMES = [
  'Jan',
  'Feb',
  'Mar',
  'Apr',
  'May',
  'Jun',
  'Jul',
  'Aug',
  'Sep',
  'Oct',
  'Nov',
  'Dec',
] as const;

function costMonthOption(value: string, current: boolean): string {
  const match = /^(\d{4})-(\d{2})$/.exec(value);
  if (!match) return value;
  const monthName = COST_MONTH_NAMES[Number(match[2]) - 1] ?? value;
  const label = `${monthName} ${match[1]}`;
  return current ? `${label} (so far)` : label;
}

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
    newPasswordTitle: 'Set a new password', // pragma: allowlist secret
    newPasswordSubtitle: 'Your temporary password must be changed before you can continue.', // pragma: allowlist secret
    newPasswordLabel: 'New password', // pragma: allowlist secret
    confirmPasswordLabel: 'Confirm new password', // pragma: allowlist secret
    newPasswordSubmit: 'Set password and sign in', // pragma: allowlist secret
    newPasswordSubmitting: 'Saving password', // pragma: allowlist secret
    newPasswordMismatch: 'Passwords do not match.', // pragma: allowlist secret
    newPasswordTooShort: 'Password must be at least 8 characters long.', // pragma: allowlist secret
    passwordPolicyRequirements:
      'Password must be at least 8 characters and include an uppercase letter, a lowercase letter, a number and a symbol.', // pragma: allowlist secret
    newPasswordRequired: 'Enter and confirm your new password.', // pragma: allowlist secret
    newPasswordInvalid: 'That password does not meet the requirements. Use at least 8 characters and try a stronger password.', // pragma: allowlist secret
    forgotPasswordTitle: 'Reset your password', // pragma: allowlist secret
    forgotPasswordSubtitle: 'Enter your work email and we’ll send a reset code.', // pragma: allowlist secret
    forgotPasswordEmailLabel: 'Work email', // pragma: allowlist secret
    forgotPasswordSendCode: 'Send reset code', // pragma: allowlist secret
    forgotPasswordSending: 'Sending code', // pragma: allowlist secret
    forgotPasswordCodeTitle: 'Enter reset code', // pragma: allowlist secret
    forgotPasswordCodeSubtitle: 'Enter the code sent to your email and choose a new password.', // pragma: allowlist secret
    forgotPasswordCodeLabel: 'Reset code', // pragma: allowlist secret
    forgotPasswordCodePlaceholder: '6-digit code', // pragma: allowlist secret
    forgotPasswordNewPasswordLabel: 'New password', // pragma: allowlist secret
    forgotPasswordConfirmPasswordLabel: 'Confirm new password', // pragma: allowlist secret
    forgotPasswordReset: 'Reset password', // pragma: allowlist secret
    forgotPasswordResetting: 'Resetting password', // pragma: allowlist secret
    forgotPasswordRequestNewCode: 'Request a new code', // pragma: allowlist secret
    forgotPasswordBackToSignIn: 'Back to sign in', // pragma: allowlist secret
    forgotPasswordCheckEmail: 'If an account exists for that email, a reset code has been sent. Check your inbox.', // pragma: allowlist secret
    forgotPasswordCodeSentApi: 'If the account exists, a reset code has been sent.', // pragma: allowlist secret
    forgotPasswordResetDone: 'Password reset.', // pragma: allowlist secret
    forgotPasswordSuccess: 'Your password has been reset. Sign in with your new password.', // pragma: allowlist secret
    forgotPasswordInvalidCode: 'That code is not valid. Check the code and try again, or request a new one.', // pragma: allowlist secret
    forgotPasswordExpiredCode: 'That code has expired. Request a new code to continue.', // pragma: allowlist secret
    forgotPasswordPasswordPolicy: 'That password does not meet the requirements. Use at least 8 characters and try a stronger password.', // pragma: allowlist secret
    invalidCredentials:
      'That email or password doesn’t match. Check both and try again.',
    accountLocked: 'This account is locked. Please contact your administrator.',
    accountNotConfirmed:
      'This account is not confirmed yet. Please check your email or contact your administrator.',
    passwordResetRequired: 'You need to reset your password before you can sign in.', // pragma: allowlist secret
    sessionRejected:
      'We could not set up your access. Please contact your administrator.',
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
      cost: 'Cost view',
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
    searching: 'Searching 124 documents, latest versions only.',
    statusDone: 'Searched documents, checked numbers, verified sources',
    basedOn: 'Based on latest final versions',
    copyAnswer: 'Copy answer',
    goodAnswer: 'Good answer',
    badAnswer: 'Bad answer',
    feedbackWrongNumbers: 'Wrong numbers',
    feedbackWrongSources: 'Wrong sources',
    feedbackOutOfDate: 'Out of date',
    feedbackIncomplete: 'Incomplete',
    feedbackThanks: 'Thanks. Your feedback stays in your company.',
    scopePeriod: 'Period: Q3 2026',
    scopeAllCategories: 'All categories',
    citationChip: (n: number, title: string, page: string | number) =>
      `Source ${n}: ${title}, page ${page}`,
    source: 'Source',
    sources: (n: number) => `${n} sources`,
    relatedQuestions: 'Related questions',
    exampleQuestions: [
      'Why did gross margin fall in Q3?',
      'What were operating expenses by category in Q2?',
      'Which invoices are overdue?',
    ],
    exampleCategory: (category: string) => `What changed in ${category}?`,
    upload: 'Upload a document',
    rephrase: 'Rephrase',
    copied: 'Copied',
    reported: 'Reported. Thank you.',
  },
  documents: {
    empty: 'No documents match',
    emptySub: 'Try a different search or clear the filters.',
    emptyNone: 'No documents yet',
    emptyRecycle: 'The recycle bin is empty',
    emptyRecycleSub: 'Deleted documents stay here for 30 days.',
    clearFilters: 'Clear filters',
    sub: 'Latest versions shown.',
    subViewOnly: 'Latest versions shown. View only.',
    loading: 'Loading documents',
    error: 'Documents are temporarily unavailable. Please try again.',
    searchPlaceholder: 'Search by name',
    category: 'Category',
    categoryAll: 'All categories',
    period: 'Period',
    status: 'Status',
    statusAll: 'All statuses',
    ingestionState: 'Ingestion state',
    ingestionAll: 'All states',
    all: 'All',
    upload: 'Upload document',
    delete: 'Delete',
    restore: 'Restore',
    purge: 'Delete permanently',
    recycleBin: 'Recycle bin',
    library: 'Library',
    view: 'View',
    pagination: 'Pagination',
    of: 'of',
    sort: 'Sort by',
    sortNewest: 'Newest first',
    sortOldest: 'Oldest first',
    sortName: 'Name A to Z',
    draft: 'Draft',
    final: 'Final',
    received: 'Received',
    stored: 'Stored',
    processing: 'Processing',
    ready: 'Ready',
    needsReview: 'Needs review',
    failed: 'Failed',
    detailTitle: 'Details',
    drawerLabel: 'Document details',
    closeDetail: 'Close details',
    cancel: 'Cancel',
    deleteConfirmButton: 'Delete document',
    actions: 'Actions',
    name: 'Name',
    version: 'Version',
    versions: 'Versions',
    latest: 'Latest',
    pageCount: 'Pages',
    uploadedBy: 'Uploaded by',
    updated: 'Updated',
    deletedBy: 'Deleted by',
    deleted: 'Deleted',
    purgesIn: 'Purges in',
    justNow: 'Just now',
    daysAgo: (n: number) => `${n} days ago`,
    purgesInDays: (n: number) => `${n} days`,
    staleContent: 'May be affected.',
    staleReason: 'This document may be affected by a recent change.',
    versionsPending: 'Versions appear when processing finishes.',
    untitled: 'Untitled document',
    notAvailable: '-',
    viewOnly: 'View only',
    binNotice: 'Deleted documents are kept for 30 days, then removed for good.',
    olderVersions: 'Older versions are kept for 365 days.',
    updateDocument: 'Update document',
    deleteConfirm: 'Delete this document?',
    deleteConfirmBody: 'It moves to the recycle bin. You can restore it for 30 days.',
    purgeConfirm: 'Delete permanently?',
    purgeConfirmBody:
      'This removes the document and all its versions for good. This can’t be undone.',
    deleteSuccess: 'Moved to the recycle bin.',
    purgeSuccess: 'Document deleted permanently.',
    restoreSuccess: 'Document restored to the library.',
    countDocuments: (n: number) => `${n} document${n === 1 ? '' : 's'}`,
    countDeletedDocuments: (n: number) => `${n} deleted document${n === 1 ? '' : 's'}`,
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
    profile: {
      title: 'Profile',
      description: 'Your name, email and photo.',
      changePhoto: 'Change photo',
      /** Accessible name for the visually hidden file input behind the button. */
      photoFile: 'Photo file',
      remove: 'Remove',
      hint: 'PNG or JPG, up to 2 MB.',
      badHint: 'Use a PNG or JPG up to 2 MB.',
      fullName: 'Full name',
      email: 'Email',
      company: 'Company',
      role: 'Role',
      lockLine: 'Company and role are set by your administrator.',
      verificationCode: 'Verification code',
      verifyEmail: 'Verify email',
      cancel: 'Cancel',
      saveChanges: 'Save changes',
      saving: 'Saving...',
      emailHint: 'Changing it sends a verification code to the new address.',
      codePlaceholder: '6 digits',
      weSentCode: (email: string) => `We sent a 6-digit code to ${email}.`,
      enterName: 'Enter your name.',
      enterCompany: 'Enter a company name.',
      enterValidEmail: 'Enter a valid email address.',
      enterCode: 'Enter the 6-digit code.',
      emailConflict: 'That email address is already in use.',
      serviceError: 'Profile service is unavailable.',
      emailUpdated: 'Email updated.',
      profileSaved: 'Profile saved.',
      nameOrPhotoUpdated: 'Name or photo updated.',
      sendingVerification: 'Sending verification code...',
    },
    notifications: {
      title: 'Notifications',
      description: 'Choose how we contact you. Changes save automatically.',
      saved: 'Saved',
      event: 'Event',
      email: 'Email',
      pushHint: 'Push notifications also need permission in your browser.',
      saving: 'Saving...',
    },
    users: {
      title: 'Users',
      description: 'of 10 users',
      maxReached: 'Maximum reached.',
      roleFull: (role: string) => `${role} is full. Choose another role.`,
      invite: 'Invite user',
      inviteAction: 'Invite',
      emailPlaceholder: 'name@company.com',
      mfaRequire: 'Require multi-factor sign-in',
      mfaDescription: 'Applies to System Admin and Executive Leadership. They set it up at next sign in.',
      mfaToggle: 'Require multi-factor sign-in for System Admin and Executive Leadership',
      roleChanges: (seconds: number) => `Role changes take effect within ${seconds} seconds.`,
      you: 'You',
      actions: 'Actions',
      tableUser: 'User',
      tableRole: 'Role',
      tableMfa: 'MFA',
      tableStatus: 'Status',
      tableLastActive: 'Last active',
      mfaEnabled: 'Enabled',
      mfaRequiredNotSetUp: 'Required, not set up',
      mfaNotSetUp: 'Not set up',
      statusActive: 'Active',
      statusInvited: 'Invited',
      statusInactive: 'Inactive',
      neverActive: 'Never',
      resendInvite: 'Resend invite',
      roleChangeTakesEffect: (seconds: number) =>
        `Role updated. It takes effect within ${seconds} seconds.`,
      emailUpdatedUsers: 'Email updated.',
      noChanges: 'No changes.',
      userDeactivated: 'User deactivated.',
      userReactivated: 'User reactivated.',
      mfaReset: (name: string) => `MFA reset for ${name}.`,
      inviteSent: (email: string) => `Invite sent to ${email}.`,
      inviteResent: (email: string) => `Invitation resent to ${email}.`,
      confirmInviteTitle: 'Invite user',
      confirmInviteOk: 'Send invite',
      inviteEmailLabel: 'Email',
      inviteRoleLabel: 'Role',
      confirmEditTitle: 'Edit user',
      confirmEditOk: 'Save changes',
      editEmailLabel: 'Email',
      editRoleLabel: 'Role',
      cannotChangeOwnRole: "You can’t change your own role.",
      resetMfaTitle: 'Reset MFA?',
      resetMfaOk: 'Reset MFA',
      resetMfaBody: '{name} will set up multi-factor sign-in again at their next sign in.',
      deactivateTitle: 'Deactivate user?',
      deactivateOk: 'Deactivate',
      deactivateBody: (name: string, seconds: number) =>
        `${name} will lose access within ${seconds} seconds. Their past activity stays in the audit log.`,
      reactivateTitle: 'Reactivate user?',
      reactivateOk: 'Reactivate',
      reactivateBody: '{name} will be able to sign in again.',
      deleteTitle: 'Delete user?',
      deleteOk: 'Delete user',
      deleteBody: 'This permanently removes {name}. Their past activity stays in the audit log.',
      userDeleted: 'User deleted.',
      editUser: 'Edit user',
      resetMfa: 'Reset MFA',
      deactivate: 'Deactivate',
      reactivate: 'Reactivate',
      deleteUser: 'Delete user',
    },
    audit: {
      title: 'Audit log',
      description: 'Every sensitive action in this workspace.',
      readOnly: 'Read only. Entries can’t be edited or deleted.',
      search: 'Search actor, resource or detail',
      action: 'Action',
      actionAll: 'All actions',
      tableActor: 'Actor',
      tableAction: 'Action',
      tableResource: 'Resource',
      tableDetail: 'Detail',
      tableTimestamp: 'Timestamp',
      noEntries: 'No entries match.',
      showMore: 'Show more',
    },
    cost: {
      title: 'Cost view',
      description: 'What this workspace spends on models, document reading and hosting. Estimates from usage.',
      month: 'Month',
      monthOption: costMonthOption,
      tileTotalSpend: 'Total spend',
      tileQuestionsAnswered: 'Questions answered',
      tileDocumentsProcessed: 'Documents processed',
      tileCostPerQuestion: 'Cost per question',
      emptyValue: '—',
      usd: (amount: string) => `USD ${amount}`,
      monthlyBudget: 'Monthly budget',
      usedOfBudget: (used: string, budget: string) => `${used} of ${budget}`,
      noBudgetSet: '(no budget set)',
      percentUsed: (percent: string) =>
        `${percent}% used. We alert the team when the budget is reached. Alerts do not block questions.`,
      spendPerDay: 'Spend per day',
      spendPerDaySub: 'USD',
      costsAreEstimates: 'Costs are estimates from usage records.',
      byService: 'By service',
      modelCalls: 'Model calls',
      reconcileWithinTolerance: (gapPercent: number, tolerancePercent: number | null) =>
        tolerancePercent === null
          ? `Last compared with the real bills: ${gapPercent}% gap, within the configured limit.`
          : `Last compared with the real bills: ${gapPercent}% gap, within the ${tolerancePercent}% limit.`,
      reconcileOutsideTolerance: (gapPercent: number, tolerancePercent: number | null) =>
        tolerancePercent === null
          ? `Last compared with the real bills: ${gapPercent}% gap, above the configured limit.`
          : `Last compared with the real bills: ${gapPercent}% gap, above the ${tolerancePercent}% limit.`,
      reconcileNoBill: (tolerancePercent: number | null) =>
        tolerancePercent === null
          ? 'No provider bill is available for this month. Estimated spend is compared with the configured limit when a bill arrives.'
          : `No provider bill is available for this month. Estimated spend is compared with the ${tolerancePercent}% limit when a bill arrives.`,
      error: 'Cost data is temporarily unavailable. Please try again.',
      tableService: 'Service',
      tableUsage: 'Usage',
      tableCost: 'Cost (USD)',
      tableShare: 'Share',
      tableModel: 'Model',
      tableUsedFor: 'Used for',
      tableCalls: 'Calls',
      tableTokens: 'Tokens in / out',
      tableDay: 'Day',
      tableUsd: 'USD',
    },
  },
  dashboard: {
    figuresPreparing: 'Figures are being prepared.',
    noFigures: 'No figures yet',
    askFinanceTeam: 'Ask your finance team to upload documents.',
    uploadDocument: 'Upload a document',
    saveLayout: 'Save layout',
    layoutChanged:
      'The layout changed elsewhere. Check the current layout and save again to reapply.',
    title: 'Dashboard',
    loading: 'Loading',
    loadingFigures: 'Loading figures',
    period: 'Period',
    currency: 'Currency: USD',
    timeRange: 'Time range',
    warning: 'A document was updated. Figures marked Updating may change.',
    stale: 'Updating, figures may change',
    staleNotice: 'Updating, figures may change.',
    asOf: (period: string) => `As of ${period}.`,
    asOfSample: (period: string) =>
      `As of ${period}. Sample data, last updated 12 Oct 2026.`,
    openDetails: 'Open details.',
    vsPrevious: (period: string) => `vs ${period}`,
    sourcesHeading: 'Sources',
    belowBudget: 'Below budget',
    aboveBudget: 'Above budget',
    unfavorable: 'Unfavorable',
    favorable: 'Favorable',
    versusBudget: (value: string, result: string) =>
      `${value} versus budget, ${result.toLowerCase()}`,
    sources: (count: number) =>
      `${count} source${count !== 1 ? 's' : ''}`,
    source: '{count} source',
    askAboutThisMetric: 'Ask about this metric',
    closeDetails: 'Close details',
    howCalculated: 'How it was calculated',
    trends: 'Trends',
    budgetVsActual: 'Budget vs actual',
    insufficientDataTitle: 'I don’t have enough data for this period.',
    insufficientDataBody: 'Budget figures are only available for Q3 2026 in this sample. Choose Q3 2026 to see them.',
    varianceToBudget: 'Variance to budget',
    varianceSub: 'Q3 2026. Percent difference from budget, largest first. USD thousands in notes.',
    detail: 'Detail',
    detailSub: 'Actual vs budget, Q3 2026, USD thousands',
    columns: {
      item: 'Item',
      lineItem: 'Line item',
      actual: 'Actual',
      budget: 'Budget',
      variance: 'Variance',
      variancePct: 'Variance %',
      result: 'Result',
    },
  },
  charts: {
    title: 'Charts',
    subtitle: 'Build a chart from your documents, then save it as an image or PDF.',
    /** Appended to `subtitle` only while the screen draws the seeded sample series. */
    sampleDataTag: ' Sample data.',
    buildTitle: 'Build a chart',
    chartType: 'Chart type',
    trend: 'Trend',
    comparison: 'Comparison',
    breakdown: 'Breakdown',
    metric: 'Metric',
    timeRange: 'Time range',
    last4Quarters: 'Last 4 quarters',
    last6Quarters: 'Last 6 quarters',
    last8Quarters: 'Last 8 quarters',
    periodsToCompare: 'Periods to compare',
    choosePeriodsHint: 'Choose 2 to 4 periods.',
    chooseAtLeast2: 'Choose at least 2 periods.',
    chooseAtLeastTwo: 'Choose at least 2 periods to compare.',
    useTheList: 'Use the list on the left.',
    breakdownOf: 'Breakdown of',
    breakdownSub: 'USD thousands and share of total',
    period: 'Period',
    q32026: 'Q3 2026',
    q22026: 'Q2 2026',
    chartOrTable: 'Chart or table',
    chart: 'Chart',
    table: 'Table',
    image: 'Image',
    pdf: 'PDF',
    source: 'Source: ',
    tableToggle: 'Table',
    imageSaved: 'Image saved.',
    pdfSaved: 'PDF saved.',
    empty: 'No figures for this chart.',
    error: 'Charts are temporarily unavailable. Please try again.',
    loading: 'Loading figures',
    trendTitle: (metric: string) => `${metric} trend`,
    comparisonTitle: (metric: string) => `${metric}, period comparison`,
    breakdownTitle: (name: string, period: string) =>
      `${name} breakdown, ${period}`,
    trendSummary: (metric: string, from: string, fromPeriod: string, to: string, toPeriod: string) =>
      `${metric} went from ${from} in ${fromPeriod} to ${to} in ${toPeriod}.`,
    comparisonSummary: (metric: string, periods: string[], values: string[]) =>
      `${metric} across ${periods.join(', ')}: ${values.join(', ')}.`,
    breakdownSummary: (name: string, period: string, items: string[]) =>
      `${name} in ${period}: ${items.join('; ')}.`,
    figureList: (label: string, value: string) => `${label} ${value}`,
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
    pageOf: (page: string | number, total: number) => `Page ${page} of ${total}`,
    version: 'Version',
  },
  sourceViewer: {
    loading: 'Loading source',
    error: 'Source temporarily unavailable. Please try again.',
    notAvailable: 'This source is not available.',
    needsReview: 'Needs review. Some numbers couldn’t be read with confidence.',
    needsReviewReasons: {
      currency_missing: 'Needs review. The currency is not specified in this table.',
      units_missing: 'Needs review. The units or scale are not specified in this table.',
      low_confidence: 'Needs review. Some numbers couldn’t be read with confidence.',
      table_ambiguous: 'Needs review. This table layout could not be interpreted confidently.',
    },
    newerVersionAvailable: 'A newer version of this document exists.',
    viewNewerVersion: 'View newer version',
    citation: 'Citation',
    sourceOf: (current: string | number, total: number) => `Source ${current} of ${total}`,
    noContent: 'No content available for this citation.',
    textContent: 'Text',
    tableContent: 'Table',
  },
} as const;

export function sourceViewerNeedsReviewMessage(reason: string | null | undefined): string {
  const byReason: Record<string, string> = messages.sourceViewer.needsReviewReasons;
  return (reason && byReason[reason]) || messages.sourceViewer.needsReview;
}

const signInMessageByCode: Record<SignInErrorCode, string> = {
  invalid_credentials: messages.signIn.invalidCredentials,
  account_locked: messages.signIn.accountLocked,
  account_not_confirmed: messages.signIn.accountNotConfirmed,
  password_reset_required: messages.signIn.passwordResetRequired,
  session_rejected: messages.signIn.sessionRejected,
  temporarily_unavailable: messages.signIn.temporarilyUnavailable,
  invalid_request: messages.signIn.invalidRequest,
};

export function signInMessage(code: SignInErrorCode | null | undefined): string | null {
  return code ? signInMessageByCode[code] : null;
}

export function isSignInErrorCode(value: unknown): value is SignInErrorCode {
  return typeof value === 'string' && value in signInMessageByCode;
}

const forgotPasswordMessageByCode: Record<ForgotPasswordErrorCode, string> = {
  invalid_code: messages.signIn.forgotPasswordInvalidCode,
  expired_code: messages.signIn.forgotPasswordExpiredCode,
  password_policy_violation: messages.signIn.forgotPasswordPasswordPolicy,
  temporarily_unavailable: messages.signIn.temporarilyUnavailable,
  invalid_request: messages.signIn.invalidRequest,
};

export function forgotPasswordMessage(
  code: ForgotPasswordErrorCode | null | undefined,
): string | null {
  return code ? forgotPasswordMessageByCode[code] : null;
}

export function isForgotPasswordErrorCode(value: unknown): value is ForgotPasswordErrorCode {
  return typeof value === 'string' && value in forgotPasswordMessageByCode;
}

const roleLabels: Record<string, string> = {
  executive_leadership: 'Executive Leadership',
  corporate_finance_planners: 'Corporate Finance & Planners',
  audit_compliance: 'Audit & Compliance',
  company_admin: 'Company Admin',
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
