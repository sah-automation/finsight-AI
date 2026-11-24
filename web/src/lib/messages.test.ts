import { describe, expect, it } from 'vitest';

import {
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

  it('uses human role names for display only', () => {
    expect(roleDisplayName(null, 'executive_leadership')).toBe('Executive Leadership');
    expect(roleDisplayName('Finance Lead', 'executive_leadership')).toBe('Finance Lead');
    expect(roleDisplayName(null, 'unknown_role')).toBe('Role unavailable');
  });
});
