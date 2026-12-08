import { describe, expect, it } from 'vitest';

import {
  forgotPasswordMessage,
  isForgotPasswordErrorCode,
  isSignInErrorCode,
  messages,
  roleDisplayName,
  signInMessage,
} from '@/lib/messages';

describe('approved messages', () => {
  it('maps every sign-in error code to an approved message', () => {
    expect(signInMessage('invalid_credentials')).toBe(messages.signIn.invalidCredentials);
    expect(signInMessage('account_locked')).toBe(messages.signIn.accountLocked);
    expect(signInMessage('account_not_confirmed')).toBe(messages.signIn.accountNotConfirmed);
    expect(signInMessage('password_reset_required')).toBe(
      messages.signIn.passwordResetRequired,
    );
    expect(signInMessage('temporarily_unavailable')).toBe(
      messages.signIn.temporarilyUnavailable,
    );
    expect(signInMessage('invalid_request')).toBe(messages.signIn.invalidRequest);
    expect(signInMessage(null)).toBeNull();
  });

  it('includes the new-password challenge copy', () => {
    expect(messages.signIn.newPasswordTitle).toBe('Set a new password');
    expect(messages.signIn.newPasswordSubmit).toBe('Set password and sign in');
    expect(messages.signIn.newPasswordMismatch).toBe('Passwords do not match.');
  });

  it('includes the forgot-password flow copy', () => {
    expect(messages.signIn.forgotPasswordTitle).toBe('Reset your password');
    expect(messages.signIn.forgotPasswordSendCode).toBe('Send reset code');
    expect(messages.signIn.forgotPasswordCodeLabel).toBe('Reset code');
    expect(messages.signIn.forgotPasswordReset).toBe('Reset password');
    expect(messages.signIn.forgotPasswordRequestNewCode).toBe('Request a new code');
    expect(messages.signIn.forgotPasswordBackToSignIn).toBe('Back to sign in');
  });

  it('maps every forgot-password error code to approved copy', () => {
    expect(forgotPasswordMessage('invalid_code')).toBe(messages.signIn.forgotPasswordInvalidCode);
    expect(forgotPasswordMessage('expired_code')).toBe(messages.signIn.forgotPasswordExpiredCode);
    expect(forgotPasswordMessage('password_policy_violation')).toBe(
      messages.signIn.forgotPasswordPasswordPolicy,
    );
    expect(forgotPasswordMessage('temporarily_unavailable')).toBe(
      messages.signIn.temporarilyUnavailable,
    );
    expect(forgotPasswordMessage('invalid_request')).toBe(messages.signIn.invalidRequest);
    expect(forgotPasswordMessage(null)).toBeNull();
    expect(isForgotPasswordErrorCode('invalid_code')).toBe(true);
    expect(isForgotPasswordErrorCode('CodeMismatchException')).toBe(false);
  });

  it('rejects unknown error codes so raw API text cannot reach the UI', () => {
    expect(isSignInErrorCode('NotAuthorizedException')).toBe(false);
    expect(isSignInErrorCode('invalid_credentials')).toBe(true);
  });

  it('holds the §5.2 ask status and dashboard conflict copy verbatim', () => {
    expect(messages.results.stillWorking).toBe('Still working on your question.');
    expect(messages.dashboard.figuresPreparing).toBe('Figures are being prepared.');
    expect(messages.dashboard.layoutChanged).toBe(
      'The layout changed elsewhere. Check the current layout and save again to reapply.',
    );
  });

  it('holds the stop and dashboard empty copy verbatim', () => {
    expect(messages.results.stopped).toBe('Stopped. Ask again or rephrase.');
    expect(messages.dashboard.noFigures).toBe('No figures yet');
    expect(messages.dashboard.askFinanceTeam).toBe(
      'Ask your finance team to upload documents.',
    );
  });

  it('holds the ask empty-state copy verbatim', () => {
    expect(messages.ask.empty).toBe('What would you like to know?');
  });

  it('holds the upload queued copy verbatim (prototype upload.html)', () => {
    expect(messages.upload.success).toBe(
      'Your upload is queued. It will show as Ready when processing finishes.',
    );
  });

  it('builds the duplicate body with file, category, period and version', () => {
    expect(
      messages.upload.duplicateBody('Q3 Management Report', 'Board report', '2026-Q3', '2'),
    ).toBe(
      '“Q3 Management Report” (Board report, 2026-Q3, version 2) already exists. Update it instead?',
    );
    expect(
      messages.upload.duplicateBody('Q3', 'Board report', '2026-Q3', null),
    ).toContain('version 1');
  });

  it('humanises raw category values for display only', () => {
    expect(messages.upload.categoryDisplayName('BOARD_REPORT')).toBe('Board report');
    expect(messages.upload.categoryDisplayName('financial-statement')).toBe(
      'Financial statement',
    );
    expect(messages.upload.categoryDisplayName('Board report')).toBe('Board report');
  });

  it('holds the access-denied copy verbatim', () => {
    expect(messages.permission.denied).toBe("You don’t have access to this.");
  });

  it('holds the settings profile copy verbatim', () => {
    expect(messages.settings.profile.title).toBe('Profile');
    expect(messages.settings.profile.description).toBe('Your name, email and photo.');
    expect(messages.settings.profile.changePhoto).toBe('Change photo');
    expect(messages.settings.profile.remove).toBe('Remove');
    expect(messages.settings.profile.hint).toBe('PNG or JPG, up to 2 MB.');
    expect(messages.settings.profile.badHint).toBe('Use a PNG or JPG up to 2 MB.');
    expect(messages.settings.profile.lockLine).toBe(
      'Company and role are set by your administrator.',
    );
    expect(messages.settings.profile.verifyEmail).toBe('Verify email');
    expect(messages.settings.profile.saveChanges).toBe('Save changes');
    expect(messages.settings.profile.weSentCode('priya@example.com')).toBe(
      'We sent a 6-digit code to priya@example.com.',
    );
    expect(messages.settings.profile.enterName).toBe('Enter your name.');
    expect(messages.settings.profile.enterValidEmail).toBe(
      'Enter a valid email address.',
    );
    expect(messages.settings.profile.enterCode).toBe('Enter the 6-digit code.');
    expect(messages.settings.profile.saving).toBe('Saving...');
    expect(messages.settings.profile.emailHint).toBe(
      'Changing it sends a verification code to the new address.',
    );
    expect(messages.settings.profile.codePlaceholder).toBe('6 digits');
    expect(messages.settings.profile.emailConflict).toBe(
      'That email address is already in use.',
    );
    expect(messages.settings.profile.serviceError).toBe('Profile service is unavailable.');
  });

  it('holds the settings notifications copy verbatim', () => {
    expect(messages.settings.notifications.title).toBe('Notifications');
    expect(messages.settings.notifications.saved).toBe('Saved');
    expect(messages.settings.notifications.pushHint).toBe(
      'Push notifications also need permission in your browser.',
    );
  });

  it('holds the settings cost copy verbatim', () => {
    expect(messages.settings.cost.title).toBe('Cost view');
    expect(messages.settings.cost.monthlyBudget).toBe('Monthly budget');
    expect(messages.settings.cost.usedOfBudget('USD 38.42', 'USD 50.00')).toBe(
      'USD 38.42 of USD 50.00',
    );
    expect(messages.settings.cost.percentUsed('77')).toBe(
      '77% used. We alert the team when the budget is reached. Alerts do not block questions.',
    );
    expect(messages.settings.cost.byService).toBe('By service');
    expect(messages.settings.cost.modelCalls).toBe('Model calls');
  });

  it('holds the settings users copy verbatim', () => {
    expect(messages.settings.users.title).toBe('Users');
    expect(messages.settings.users.invite).toBe('Invite user');
    expect(messages.settings.users.mfaRequire).toBe('Require multi-factor sign-in');
    expect(messages.settings.users.roleChanges(60)).toBe(
      'Role changes take effect within 60 seconds.',
    );
    expect(messages.settings.users.you).toBe('You');
    expect(messages.settings.users.mfaReset('Priya Nair')).toBe(
      'MFA reset for Priya Nair.',
    );
    expect(messages.settings.users.inviteSent('priya@example.com')).toBe(
      'Invite sent to priya@example.com.',
    );
  });

  it('holds the settings audit copy verbatim', () => {
    expect(messages.settings.audit.title).toBe('Audit log');
    expect(messages.settings.audit.readOnly).toBe(
      "Read only. Entries can’t be edited or deleted.",
    );
    expect(messages.settings.audit.noEntries).toBe('No entries match.');
    expect(messages.settings.audit.showMore).toBe('Show more');
  });

  it('holds the dashboard copy verbatim', () => {
    expect(messages.dashboard.title).toBe('Dashboard');
    expect(messages.dashboard.warning).toBe(
      'A document was updated. Figures marked Updating may change.',
    );
    expect(messages.dashboard.stale).toBe('Updating, figures may change');
    expect(messages.dashboard.asOf('Q3 2026')).toBe('As of Q3 2026.');
    expect(messages.dashboard.sources(1)).toBe('1 source');
    expect(messages.dashboard.sources(3)).toBe('3 sources');
    expect(messages.dashboard.askAboutThisMetric).toBe('Ask about this metric');
    expect(messages.dashboard.trends).toBe('Trends');
    expect(messages.dashboard.budgetVsActual).toBe('Budget vs actual');
    expect(messages.dashboard.varianceToBudget).toBe('Variance to budget');
    expect(messages.dashboard.columns.item).toBe('Item');
    expect(messages.dashboard.columns.variance).toBe('Variance');
    expect(messages.dashboard.loading).toBe('Loading');
    expect(messages.dashboard.loadingFigures).toBe('Loading figures');
  });

  it('holds the charts copy verbatim', () => {
    expect(messages.charts.title).toBe('Charts');
    expect(messages.charts.subtitle).toBe(
      'Build a chart from your documents, then save it as an image or PDF.',
    );
    expect(messages.charts.buildTitle).toBe('Build a chart');
    expect(messages.charts.chartType).toBe('Chart type');
    expect(messages.charts.trend).toBe('Trend');
    expect(messages.charts.comparison).toBe('Comparison');
    expect(messages.charts.breakdown).toBe('Breakdown');
    expect(messages.charts.metric).toBe('Metric');
    expect(messages.charts.timeRange).toBe('Time range');
    expect(messages.charts.chooseAtLeast2).toBe('Choose at least 2 periods.');
    expect(messages.charts.image).toBe('Image');
    expect(messages.charts.pdf).toBe('PDF');
    expect(messages.charts.source).toBe('Source: ');
    expect(messages.charts.imageSaved).toBe('Image saved.');
    expect(messages.charts.pdfSaved).toBe('PDF saved.');
  });

  it('uses human role names for display only', () => {
    expect(roleDisplayName(null, 'executive_leadership')).toBe('Executive Leadership');
    expect(roleDisplayName('Finance Lead', 'executive_leadership')).toBe('Finance Lead');
    expect(roleDisplayName(null, 'unknown_role')).toBe('Role unavailable');
  });
});
