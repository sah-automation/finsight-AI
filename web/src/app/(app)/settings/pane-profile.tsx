'use client';

import { useRef } from 'react';

import type { CurrentUser } from '@/lib/auth/current-user';
import { cn } from '@/lib/cn';
import { messages } from '@/lib/messages';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { InlineNotice } from '@/components/ui/inline-notice';

import { useProfileEditor } from './use-profile-editor';

export interface PaneProfileProps {
  user: CurrentUser;
  permissions: readonly string[];
}

export function PaneProfile({ user, permissions }: PaneProfileProps) {
  void permissions;
  const fileInputRef = useRef<HTMLInputElement>(null);
  const editor = useProfileEditor(user);

  // The prototype card holds these as direct children (card gap var(--s5)
  // between each); a wrapper div would collapse them into one child and
  // replace the card's 20px rhythm with its own.
  return (
    <>
      <div
        className="avrow"
        data-state={
          editor.loading ? 'loading' : editor.error ? 'error' : 'ready'
        }
      >
        <span className="avbig">
          {editor.avatar ? (
            // A data URL from the picker or a short-lived object URL; next/image
            // cannot optimise either, so a plain img is correct here.
            // eslint-disable-next-line @next/next/no-img-element
            <img alt="" src={editor.avatar} />
          ) : (
            editor.initials
          )}
        </span>
        <div className="flex gap-2 flex-wrap">
          <Button
            variant="secondary"
            // Prototype .btn.sm: 40px touch, 32px desktop, 13px text.
            size="sm"
            onClick={() => fileInputRef.current?.click()}
            disabled={editor.loading || editor.saving}
          >
            {messages.settings.profile.changePhoto}
          </Button>
          <Button
            variant="secondary"
            size="sm"
            onClick={editor.handleRemoveAvatar}
            disabled={!editor.hasPhoto || editor.saving}
          >
            {messages.settings.profile.remove}
          </Button>
          <input
            ref={fileInputRef}
            type="file"
            accept="image/png,image/jpeg"
            className="sr-only"
            aria-label={messages.settings.profile.photoFile}
            onChange={editor.handleAvatarChange}
          />
        </div>
      </div>

      <p
        className={cn('hint', editor.badPhoto && 'text-negative')}
        // Prototype sets this inline: the photo hint tucks under the avatar
        // row instead of sitting a full paragraph below it.
        style={{ marginTop: 'calc(-1 * var(--s3))' }}
      >
        {editor.badPhoto ? messages.settings.profile.badHint : messages.settings.profile.hint}
      </p>

      <div className="two">
        <div className={cn('field', editor.badName && 'bad')}>
          <label htmlFor="profile-name">{messages.settings.profile.fullName}</label>
          <Input
            id="profile-name"
            value={editor.name}
            onChange={(event) => editor.setName(event.target.value)}
            aria-invalid={editor.badName}
          />
          {editor.badName && <span className="err">{messages.settings.profile.enterName}</span>}
        </div>
        <div className={cn('field', editor.badEmail && 'bad')}>
          <label htmlFor="profile-email">{messages.settings.profile.email}</label>
          <Input
            id="profile-email"
            type="email"
            value={editor.email}
            onChange={(event) => editor.setEmail(event.target.value)}
            aria-invalid={editor.badEmail}
          />
          <span className="hint">{messages.settings.profile.emailHint}</span>
          {editor.badEmail && (
            <span className="err">{messages.settings.profile.enterValidEmail}</span>
          )}
        </div>
        <div className="field">
          <label htmlFor="profile-company">{messages.settings.profile.company}</label>
          <Input
            id="profile-company"
            value={editor.profile?.company_name ?? user.company_name}
            readOnly
            aria-readonly="true"
          />
        </div>
        <div className="field">
          <label htmlFor="profile-role">{messages.settings.profile.role}</label>
          <Input
            id="profile-role"
            value={editor.profile?.role_name ?? user.role_name ?? user.role}
            readOnly
            aria-readonly="true"
          />
        </div>
      </div>

      <p className="lock">
        <svg className="i" width="16" height="16" viewBox="0 0 24 24">
          <rect x="5" y="11" width="14" height="10" rx="2" />
          <path d="M8 11V7a4 4 0 0 1 8 0v4" />
        </svg>
        {messages.settings.profile.lockLine}
      </p>

      <div
        className={cn('code', editor.showCode && 'on')}
        data-show={editor.showCode ? 'on' : undefined}
      >
        <div className={cn('field flex-1 max-w-[220px]', editor.badCode && 'bad')}>
          <label htmlFor="profile-code">{messages.settings.profile.verificationCode}</label>
          <Input
            id="profile-code"
            inputMode="numeric"
            maxLength={6}
            placeholder={messages.settings.profile.codePlaceholder}
            value={editor.code}
            onChange={(event) => {
              editor.setCode(event.target.value);
              editor.setBadCode(false);
            }}
            aria-invalid={editor.badCode}
          />
          <span id="profile-code-error" className="err">
            {messages.settings.profile.enterCode}
          </span>
        </div>
        <Button
          variant="primary"
          onClick={() => void editor.handleVerifyCode()}
          disabled={editor.saving}
        >
          {messages.settings.profile.verifyEmail}
        </Button>
      </div>

      <div className="actions">
        <Button variant="secondary" onClick={editor.revert} disabled={editor.saving}>
          {messages.settings.profile.cancel}
        </Button>
        <Button
          variant="primary"
          onClick={() => void editor.handleSave()}
          disabled={!editor.isDirty || editor.saving || editor.loading}
        >
          {editor.saving
            ? messages.settings.profile.saving
            : messages.settings.profile.saveChanges}
        </Button>
      </div>

      {editor.error && (
        <InlineNotice tone="error" role="alert">
          {editor.error}
        </InlineNotice>
      )}
      {editor.toast && (
        <div role="status" aria-live="polite" className="saved on">
          <svg className="i" width="16" height="16">
            <path d="m5 12 5 5 9-10" />
          </svg>
          {editor.toast}
        </div>
      )}
    </>
  );
}
