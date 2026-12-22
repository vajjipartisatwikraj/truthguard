import type { SVGProps } from 'react';

/* One icon set, drawn here: 24px grid, 1.75 stroke, round caps. Paths are plain geometry. */
const PATHS = {
  check: 'M5 12.5l4.5 4.5L19 7.5',
  x: 'M6 6l12 12M18 6L6 18',
  plus: 'M12 5v14M5 12h14',
  minus: 'M5 12h14',
  search: 'M11 4a7 7 0 100 14 7 7 0 000-14zM20 20l-4-4',
  menu: 'M4 7h16M4 12h16M4 17h16',
  'chevron-down': 'M6 9.5l6 6 6-6',
  'chevron-up': 'M6 14.5l6-6 6 6',
  'chevron-right': 'M9.5 6l6 6-6 6',
  'chevron-left': 'M14.5 6l-6 6 6 6',
  'arrow-right': 'M5 12h14M13 6l6 6-6 6',
  'arrow-up-right': 'M7 17L17 7M9 7h8v8',
  alert: 'M12 4l9 15.5H3L12 4zM12 10v4.5M12 17.2v.1',
  info: 'M12 3.5a8.5 8.5 0 100 17 8.5 8.5 0 000-17zM12 11v5M12 8v.1',
  help: 'M12 3.5a8.5 8.5 0 100 17 8.5 8.5 0 000-17zM9.6 9.6a2.5 2.5 0 114 2c-.9.6-1.6 1.1-1.6 2.2M12 17v.1',
  'circle-check': 'M12 3.5a8.5 8.5 0 100 17 8.5 8.5 0 000-17zM8.2 12.3l2.7 2.7 5-5.5',
  'circle-slash': 'M12 3.5a8.5 8.5 0 100 17 8.5 8.5 0 000-17zM6 6l12 12',
  'circle-x': 'M12 3.5a8.5 8.5 0 100 17 8.5 8.5 0 000-17zM9 9l6 6M15 9l-6 6',
  scale: 'M12 4v16M7 20h10M5 7h14M5 7l-2.5 6a3 3 0 005 0L5 7zM19 7l-2.5 6a3 3 0 005 0L19 7z',
  merge: 'M6 4v4a4 4 0 004 4h4a4 4 0 014 4v4M6 4a1.8 1.8 0 100 .01M18 20a1.8 1.8 0 100 .01',
  file: 'M7 3.5h6.5L18 8v12.5H7zM13.5 3.5V8H18',
  'file-text': 'M7 3.5h6.5L18 8v12.5H7zM13.5 3.5V8H18M9.5 12.5h5M9.5 16h5',
  files: 'M8 7.5h7L19 11.5V20H8zM15 7.5v4h4M5 16.5V4h7',
  upload: 'M12 16V5M7.5 9.5L12 5l4.5 4.5M5 19h14',
  download: 'M12 5v11M7.5 11.5L12 16l4.5-4.5M5 19h14',
  logout: 'M10 4.5H5.5v15H10M14 8l4 4-4 4M18 12H9.5',
  user: 'M12 4a4 4 0 100 8 4 4 0 000-8zM4.5 20a7.5 7.5 0 0115 0',
  users: 'M9.5 5a3.5 3.5 0 100 7 3.5 3.5 0 000-7zM3 19.5a6.5 6.5 0 0113 0M16 5.3a3.5 3.5 0 010 6.4M18 13.5a6.5 6.5 0 013 6',
  shield: 'M12 3.5l7 2.5v5.5c0 4.2-2.9 7.6-7 9-4.1-1.4-7-4.8-7-9V6l7-2.5zM9 12l2.2 2.2L15.2 10',
  home: 'M4 11l8-6.5 8 6.5M6 9.5V20h12V9.5M10 20v-5.5h4V20',
  inbox: 'M4 13l2.5-8h11L20 13M4 13v6.5h16V13M4 13h4.5l1 2.5h5l1-2.5H20',
  list: 'M9 6.5h11M9 12h11M9 17.5h11M4.5 6.5h.1M4.5 12h.1M4.5 17.5h.1',
  sliders: 'M5 7h9M18 7h1M5 17h1M10 17h9M14 4.5v5M6 14.5v5',
  network: 'M12 4a2.2 2.2 0 100 4.4A2.2 2.2 0 0012 4zM5.5 15.6a2.2 2.2 0 100 4.4 2.2 2.2 0 000-4.4zM18.5 15.6a2.2 2.2 0 100 4.4 2.2 2.2 0 000-4.4zM11 8l-4.3 7.8M13 8l4.3 7.8M8 17.8h8',
  link: 'M10 14a4 4 0 005.7 0l3-3a4 4 0 00-5.7-5.7l-1 1M14 10a4 4 0 00-5.7 0l-3 3A4 4 0 0011 18.7l1-1',
  hash: 'M8.5 4L7 20M17 4l-1.5 16M4.5 9h16M3.5 15h16',
  clock: 'M12 3.5a8.5 8.5 0 100 17 8.5 8.5 0 000-17zM12 7.5V12l3 2',
  flag: 'M6 20.5V4M6 5h11l-2 4 2 4H6',
  play: 'M8 5.5v13l10-6.5-10-6.5z',
  pause: 'M8.5 5.5v13M15.5 5.5v13',
  'step-forward': 'M6 5.5v13l9-6.5-9-6.5zM18 5.5v13',
  rewind: 'M5 5.5v13M19 6v12l-9-6 9-6z',
  repeat: 'M4.5 11a7.5 7.5 0 0113-4.5L20 9M20 4v5h-5M19.5 13a7.5 7.5 0 01-13 4.5L4 15M4 20v-5h5',
  terminal: 'M4 5.5h16v13H4zM7.5 10l3 2.5-3 2.5M13 15h3.5',
  layers: 'M12 4l8.5 4.5L12 13 3.5 8.5 12 4zM3.5 12.5L12 17l8.5-4.5M3.5 16.5L12 21l8.5-4.5',
  cpu: 'M7 7h10v10H7zM10 10h4v4h-4zM9.5 3.5v3.5M14.5 3.5v3.5M9.5 17v3.5M14.5 17v3.5M3.5 9.5H7M3.5 14.5H7M17 9.5h3.5M17 14.5h3.5',
  edit: 'M5 19l1-4L16.5 4.5a2 2 0 013 3L9 18l-4 1zM14.5 6.5l3 3',
  filter: 'M4 5.5h16l-6 7.5v5.5l-4 1.5V13L4 5.5z',
  eye: 'M2.5 12S6 5.5 12 5.5 21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12zM12 9.2a2.8 2.8 0 100 5.6 2.8 2.8 0 000-5.6z',
  lock: 'M6.5 11h11v8.5h-11zM8.5 11V8a3.5 3.5 0 017 0v3',
  fingerprint: 'M12 3.5a8 8 0 00-8 8M20 11.5a8 8 0 00-3-6.2M12 7.5a4 4 0 00-4 4c0 3 .7 5.2 2 7.5M12 7.5a4 4 0 014 4c0 2.2-.3 4-1 5.5M12 11.5c0 3 .2 5 1 7.5',
  activity: 'M3 12h4l2.5-6.5 5 13L17 12h4',
  zoom: 'M11 4a7 7 0 100 14 7 7 0 000-14zM20 20l-4-4M8.5 11h5M11 8.5v5',
  expand: 'M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5',
  copy: 'M9 9h10.5v11H9zM15 9V4H4.5v11H9',
} as const;

export type IconName = keyof typeof PATHS;

interface Props extends Omit<SVGProps<SVGSVGElement>, 'name'> {
  name: IconName;
  size?: number;
  title?: string;
}

export function Icon({ name, size = 18, title, ...rest }: Props) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={1.75}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden={title ? undefined : true}
      role={title ? 'img' : undefined}
      focusable="false"
      {...rest}
    >
      {title ? <title>{title}</title> : null}
      <path d={PATHS[name]} />
    </svg>
  );
}
