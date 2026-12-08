import { describe, expect, it } from 'vitest';

import { mapCognitoError, mapForgotPasswordCognitoError } from '@/lib/auth/cognito-errors';

describe('mapCognitoError', () => {
  it('maps the approved sign-in failure families', () => {
    expect(mapCognitoError({ code: 'NotAuthorizedException' })).toBe('invalid_credentials');
    expect(mapCognitoError({ code: 'NotAuthorizedException', message: 'Too many attempts' })).toBe(
      'account_locked',
    );
    expect(mapCognitoError({ code: 'UserNotFoundException' })).toBe('invalid_credentials');
    expect(mapCognitoError({ code: 'UserNotConfirmedException' })).toBe(
      'account_not_confirmed',
    );
    expect(mapCognitoError({ code: 'PasswordResetRequiredException' })).toBe(
      'password_reset_required',
    );
    expect(mapCognitoError({ code: 'InvalidPasswordException' })).toBe('invalid_request');
    expect(mapCognitoError({ code: 'InvalidParameterException' })).toBe('invalid_request');
  });

  it('treats throttling and unknown failures as temporary', () => {
    expect(mapCognitoError({ code: 'TooManyRequestsException' })).toBe(
      'temporarily_unavailable',
    );
    expect(mapCognitoError({ code: 'NetworkingError' })).toBe('temporarily_unavailable');
    expect(mapCognitoError(new Error('raw provider text'))).toBe('temporarily_unavailable');
    expect(mapCognitoError(null)).toBe('temporarily_unavailable');
  });
});

describe('mapForgotPasswordCognitoError', () => {
  it('maps code and password failures to approved forgot-password codes', () => {
    expect(mapForgotPasswordCognitoError({ code: 'CodeMismatchException' })).toBe('invalid_code');
    expect(mapForgotPasswordCognitoError({ code: 'ExpiredCodeException' })).toBe('expired_code');
    expect(mapForgotPasswordCognitoError({ code: 'InvalidPasswordException' })).toBe('password_policy_violation');
    expect(mapForgotPasswordCognitoError({ code: 'InvalidParameterException' })).toBe('invalid_request');
  });

  it('answers an unknown address like a wrong code so accounts cannot be probed', () => {
    expect(mapForgotPasswordCognitoError({ code: 'UserNotFoundException' })).toBe('invalid_code');
    expect(mapForgotPasswordCognitoError({ code: 'NotAuthorizedException' })).toBe('invalid_code');
  });

  it('treats throttling and unknown failures as temporary', () => {
    expect(mapForgotPasswordCognitoError({ code: 'TooManyRequestsException' })).toBe('temporarily_unavailable');
    expect(mapForgotPasswordCognitoError({ code: 'LimitExceededException' })).toBe('temporarily_unavailable');
    expect(mapForgotPasswordCognitoError(new Error('raw provider text'))).toBe('temporarily_unavailable');
    expect(mapForgotPasswordCognitoError(null)).toBe('temporarily_unavailable');
  });
});
