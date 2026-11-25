import type { ReactElement, ReactNode, SVGProps } from 'react';

/**
 * The prototype's own stroke set: the `sym()` definitions in
 * `prototype/shell.js` plus the `<symbol>` blocks in `prototype/ask.html`,
 * rendered as React components so the shell paints exactly the icons the
 * approved prototype draws. Shared defaults mirror `svg.i` from
 * `prototype/styles.css` (16px, 1.5 stroke, currentColor, no fill).
 */
export type ShellIcon = (props: SVGProps<SVGSVGElement>) => ReactElement;

function icon(name: string, children: ReactNode): ShellIcon {
  function ShellIconComponent({
    'aria-hidden': ariaHidden = true,
    ...props
  }: SVGProps<SVGSVGElement>) {
    return (
      <svg
        viewBox="0 0 24 24"
        width="16"
        height="16"
        fill="none"
        stroke="currentColor"
        strokeWidth="1.5"
        strokeLinecap="round"
        strokeLinejoin="round"
        aria-hidden={ariaHidden}
        {...props}
      >
        {children}
      </svg>
    );
  }
  ShellIconComponent.displayName = name;
  return ShellIconComponent;
}

export const ChatIcon = icon(
  'ChatIcon',
  <path d="M21 12a8 8 0 0 1-11.6 7.1L3 21l1.9-5.4A8 8 0 1 1 21 12z" />,
);

export const DocIcon = icon(
  'DocIcon',
  <path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8zM14 3v5h5M9 13h6M9 17h6" />,
);

export const UploadIcon = icon(
  'UploadIcon',
  <path d="M12 16V4M7 9l5-5 5 5M5 20h14" />,
);

export const GearIcon = icon(
  'GearIcon',
  <>
    <circle cx="12" cy="12" r="3" />
    <path d="M12 2v3M12 19v3M2 12h3M19 12h3M4.9 4.9 7 7M17 17l2.1 2.1M4.9 19.1 7 17M17 7l2.1-2.1" />
  </>,
);

export const ChevronIcon = icon('ChevronIcon', <path d="M9 6l6 6-6 6" />);

export const DashboardIcon = icon(
  'DashboardIcon',
  <>
    <rect x="3" y="3" width="7" height="9" rx="1" />
    <rect x="14" y="3" width="7" height="5" rx="1" />
    <rect x="14" y="12" width="7" height="9" rx="1" />
    <rect x="3" y="16" width="7" height="5" rx="1" />
  </>,
);

export const ChartIcon = icon('ChartIcon', <path d="M4 20V10M10 20V4M16 20v-8M2 20h20" />);

export const ReportsIcon = icon(
  'ReportsIcon',
  <path d="M8 3v3M16 3v3M4 8h16M5 5h14a1 1 0 0 1 1 1v13a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V6a1 1 0 0 1 1-1zM8 13h4M8 16h8" />,
);

export const LockIcon = icon(
  'LockIcon',
  <>
    <rect x="5" y="11" width="14" height="10" rx="2" />
    <path d="M8 11V7a4 4 0 0 1 8 0v4" />
  </>,
);

export const MenuIcon = icon('MenuIcon', <path d="M4 7h16M4 12h16M4 17h16" />);

export const SearchIcon = icon(
  'SearchIcon',
  <>
    <circle cx="11" cy="11" r="7" />
    <path d="m20 20-4-4" />
  </>,
);

export const CloseIcon = icon('CloseIcon', <path d="M6 6l12 12M18 6 6 18" />);

export const SendIcon = icon('SendIcon', <path d="M12 19V5M5 12l7-7 7 7" />);

export const StopIcon = icon(
  'StopIcon',
  <rect x="7" y="7" width="10" height="10" rx="1.5" />,
);

export const CopyIcon = icon(
  'CopyIcon',
  <>
    <rect x="9" y="9" width="11" height="11" rx="2" />
    <path d="M5 15V6a2 2 0 0 1 2-2h9" />
  </>,
);

export const ThumbUpIcon = icon(
  'ThumbUpIcon',
  <path d="M7 11v9H4v-9zM7 11l4-8a2 2 0 0 1 2 2v4h6a2 2 0 0 1 2 2l-1.500 7a2 2 0 0 1-2 1.600H7" />,
);

export const ThumbDownIcon = icon(
  'ThumbDownIcon',
  <path d="M7 13V4H4v9zM7 13l4 8a2 2 0 0 0 2-2v-4h6a2 2 0 0 0 2-2l-1.500-7A2 2 0 0 0 17.500 4H7" />,
);

export const InfoIcon = icon(
  'InfoIcon',
  <>
    <circle cx="12" cy="12" r="9" />
    <path d="M12 11v5M12 8h.01" />
  </>,
);

/** `ck` in prototype/documents.html — Ready badge and the toast check. */
export const CheckIcon = icon('CheckIcon', <path d="m5 12 5 5 9-10" />);

/** `cl` in prototype/documents.html — Received/Stored badge and info notices. */
export const ClockIcon = icon(
  'ClockIcon',
  <>
    <circle cx="12" cy="12" r="9" />
    <path d="M12 7v5l3 2" />
  </>,
);

/** `sp` in prototype/documents.html — Processing badge. */
export const SpinnerIcon = icon('SpinnerIcon', <path d="M21 12a9 9 0 1 1-6.2-8.6" />);

/** `al` in prototype/documents.html — Needs review badge and warnings. */
export const AlertIcon = icon(
  'AlertIcon',
  <path d="M12 9v4M12 17h.01M10.3 3.9 1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z" />,
);

/** `er` in prototype/documents.html — Failed badge. */
export const ErrorIcon = icon(
  'ErrorIcon',
  <>
    <circle cx="12" cy="12" r="9" />
    <path d="M15 9l-6 6M9 9l6 6" />
  </>,
);

/** `ud` in prototype/documents.html — sortable column headers. */
export const SortIcon = icon('SortIcon', <path d="M12 5v14M6 13l6 6 6-6" />);

/** `rs` in prototype/documents.html — recycle bin Restore action. */
export const RestoreIcon = icon(
  'RestoreIcon',
  <path d="M3 12a9 9 0 1 0 3-6.7L3 8M3 3v5h5" />,
);
