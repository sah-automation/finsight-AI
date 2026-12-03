import { render } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import type { ReactElement, SVGProps } from 'react';

import {
  ChartIcon,
  ChatIcon,
  ChevronIcon,
  CloseIcon,
  CopyIcon,
  DashboardIcon,
  DocIcon,
  GearIcon,
  InfoIcon,
  LockIcon,
  MenuIcon,
  ReportsIcon,
  SearchIcon,
  SendIcon,
  StopIcon,
  ThumbDownIcon,
  ThumbUpIcon,
  UploadIcon,
} from '@/components/shell/icons';

/**
 * Parity seam for issue #386: the app shell paints with the prototype's own
 * stroke paths (the `sym()` definitions in `prototype/shell.js` and the
 * `<symbol>` blocks in `prototype/ask.html`), not a third-party icon set.
 */
const PROTOTYPE_PATHS: Array<[string, (props: SVGProps<SVGSVGElement>) => ReactElement, string]> = [
  ['chat', ChatIcon, 'M21 12a8 8 0 0 1-11.6 7.1L3 21l1.9-5.4A8 8 0 1 1 21 12z'],
  ['doc', DocIcon, 'M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8zM14 3v5h5M9 13h6M9 17h6'],
  ['up', UploadIcon, 'M12 16V4M7 9l5-5 5 5M5 20h14'],
  ['gear', GearIcon, 'M12 2v3M12 19v3M2 12h3M19 12h3M4.9 4.9 7 7M17 17l2.1 2.1M4.9 19.1 7 17M17 7l2.1-2.1'],
  ['chev', ChevronIcon, 'M9 6l6 6-6 6'],
  ['chart', ChartIcon, 'M4 20V10M10 20V4M16 20v-8M2 20h20'],
  ['rep', ReportsIcon, 'M8 3v3M16 3v3M4 8h16M5 5h14a1 1 0 0 1 1 1v13a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V6a1 1 0 0 1 1-1zM8 13h4M8 16h8'],
  ['lock', LockIcon, 'M8 11V7a4 4 0 0 1 8 0v4'],
  ['menu', MenuIcon, 'M4 7h16M4 12h16M4 17h16'],
  ['search', SearchIcon, 'm20 20-4-4'],
  ['x', CloseIcon, 'M6 6l12 12M18 6 6 18'],
  ['sendi', SendIcon, 'M12 19V5M5 12l7-7 7 7'],
  ['copy', CopyIcon, 'M5 15V6a2 2 0 0 1 2-2h9'],
  ['tu', ThumbUpIcon, 'M7 11v9H4v-9zM7 11l4-8a2 2 0 0 1 2 2v4h6a2 2 0 0 1 2 2l-1.500 7a2 2 0 0 1-2 1.600H7'],
  ['td', ThumbDownIcon, 'M7 13V4H4v9zM7 13l4 8a2 2 0 0 0 2-2v-4h6a2 2 0 0 0 2-2l-1.500-7A2 2 0 0 0 17.500 4H7'],
  ['inf', InfoIcon, 'M12 11v5M12 8h.01'],
];

describe('shell icons', () => {
  it.each(PROTOTYPE_PATHS)('paints the prototype %s stroke', (_name, Icon, path) => {
    const { container } = render(<Icon />);
    const svg = container.querySelector('svg');
    expect(svg, 'every shell icon renders one svg').not.toBeNull();
    expect(svg!.getAttribute('viewBox')).toBe('0 0 24 24');
    expect(svg!.innerHTML).toContain(path);
  });

  it('paints the prototype dashboard rectangles', () => {
    const { container } = render(<DashboardIcon />);
    const svg = container.querySelector('svg');
    expect(svg!.innerHTML).toContain('width="7" height="9"');
    expect(svg!.innerHTML).toContain('width="7" height="5"');
  });

  it('paints the prototype stop square', () => {
    const { container } = render(<StopIcon />);
    const svg = container.querySelector('svg');
    expect(svg!.innerHTML).toContain('width="10" height="10"');
  });

  it('strokes with the shared svg.i defaults from prototype/styles.css', () => {
    const { container } = render(<ChatIcon />);
    const svg = container.querySelector('svg')!;
    expect(svg.getAttribute('fill')).toBe('none');
    expect(svg.getAttribute('stroke')).toBe('currentColor');
    expect(svg.getAttribute('stroke-width')).toBe('1.5');
    expect(svg.getAttribute('aria-hidden')).toBe('true');
  });
});
