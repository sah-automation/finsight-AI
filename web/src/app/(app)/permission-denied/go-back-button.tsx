'use client';

import { Button } from '@/components/ui/button';
import { messages } from '@/lib/messages';

export function GoBackButton() {
  return (
    <Button type="button" variant="secondary" onClick={() => window.history.back()}>
      {messages.permission.goBack}
    </Button>
  );
}
