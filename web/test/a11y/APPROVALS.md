# Manual accessibility pass log

This file records the **manual screen-reader and keyboard passes** required by
UI_STANDARDS.md §18 and phase2_spec.md §5.5. It is intentionally **pending** —
the agent cannot perform NVDA/VoiceOver testing, so each row is unchecked. A
human tester must complete each row before the a11y gate is considered fully
satisfied.

## Claim wording

The UI **aims for WCAG 2.2 AA, checked by these tests**. This is not a formal
conformance claim; no audit has been performed (UI_STANDARDS.md §18, line ~634
and ~705).

## How to use

1. Open the screen in a browser (desktop at 1280px, phone at 390px).
2. Run the test with the named screen reader + browser combination.
3. Verify: all functions are keyboard-operable, focus is visible and never
   trapped, labels and roles are announced correctly, and no content is missed.
4. Fill in the row: tester, date, browser, screen reader, result (pass/fail),
   notes.
5. A serious finding blocks that screen until fixed.

## Screens

| # | Screen | Tester | Date | Browser | Screen reader | Result | Notes |
|---|--------|--------|------|---------|---------------|--------|-------|
| 1 | Sign in | | | Firefox desktop | NVDA | | |
| 2 | Sign in | | | Safari iOS | VoiceOver | | |
| 3 | Ask | | | Firefox desktop | NVDA | | |
| 4 | Ask | | | Safari iOS | VoiceOver | | |
| 5 | Dashboard | | | Firefox desktop | NVDA | | |
| 6 | Dashboard | | | Safari iOS | VoiceOver | | |
| 7 | Charts | | | Firefox desktop | NVDA | | |
| 8 | Charts | | | Safari iOS | VoiceOver | | |
| 9 | Documents | | | Firefox desktop | NVDA | | |
| 10 | Documents | | | Safari iOS | VoiceOver | | |
| 11 | Upload | | | Firefox desktop | NVDA | | |
| 12 | Upload | | | Safari iOS | VoiceOver | | |
| 13 | Settings — profile | | | Firefox desktop | NVDA | | |
| 14 | Settings — profile | | | Safari iOS | VoiceOver | | |
| 15 | Settings — notifications | | | Firefox desktop | NVDA | | |
| 16 | Settings — notifications | | | Safari iOS | VoiceOver | | |
| 17 | Settings — users | | | Firefox desktop | NVDA | | |
| 18 | Settings — users | | | Safari iOS | VoiceOver | | |
| 19 | Settings — audit log | | | Firefox desktop | NVDA | | |
| 20 | Settings — audit log | | | Safari iOS | VoiceOver | | |
| 21 | Settings — cost | | | Firefox desktop | NVDA | | |
| 22 | Settings — cost | | | Safari iOS | VoiceOver | | |
| 23 | Access denied | | | Firefox desktop | NVDA | | |
| 24 | Access denied | | | Safari iOS | VoiceOver | | |

## Keyboard-only checks (automated)

These are covered by `test/a11y/keyboard.spec.ts` and run in CI:

- Skip link is first tab stop, moves focus to main region
- Command menu (Ctrl+K) opens, filters, Escape restores focus
- Shortcuts dialog (? ) opens, Escape restores focus
- Phone drawer opens/closes from keyboard, Escape returns focus to menu
- Tab order follows visual order on ask screen
- Visible focus indicator on skip link

## Automated axe gate

`npm run test:a11y` runs `@axe-core/playwright` on every screen at 390px and
1280px. Gate = zero serious or critical violations (moderate/minor allowed).
See `test/a11y/screens.spec.ts` and `test/a11y/keyboard.spec.ts`.
