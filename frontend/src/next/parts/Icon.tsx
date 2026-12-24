/** Icons of the menu, filled, on a 20px grid. */
const FILLED = {
  overview: "M2.5 3.5h6.2v13H3.7a1.2 1.2 0 0 1-1.2-1.2zM11 3.5h5.3a1.2 1.2 0 0 1 1.2 1.2v4H11zM11 11h6.5v4.3a1.2 1.2 0 0 1-1.2 1.2H11z",
  risks: "M10 2.2 18.4 17a.6.6 0 0 1-.5.9H2.1a.6.6 0 0 1-.5-.9zM9.1 7.6v5h1.8v-5zm0 6.4v1.8h1.8V14z",
  history: "M3 17V9.5h3.2V17zm5.4 0V3h3.2v14zm5.4 0V7h3.2v10z",
  collect: "M9 2.5h2v7h3.4L10 14 5.6 9.5H9zM3 12.5h2.2v3h9.6v-3H17v4a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1z",
  backups:
    "M10 2c4 0 6.7 1 6.7 2.5S14 7 10 7 3.3 6 3.3 4.5 6 2 10 2zM3.3 6.8C4.7 8 7.2 8.6 10 8.6s5.3-.6 6.7-1.8v3.3c0 1.5-2.7 2.5-6.7 2.5s-6.7-1-6.7-2.5zm0 5.6c1.4 1.2 3.9 1.8 6.7 1.8s5.3-.6 6.7-1.8v3.1C16.7 17 14 18 10 18s-6.7-1-6.7-2.5z",
  ask: "M4 3h12a1.8 1.8 0 0 1 1.8 1.8v7.4A1.8 1.8 0 0 1 16 14h-5l-4.5 3.8V14H4a1.8 1.8 0 0 1-1.8-1.8V4.8A1.8 1.8 0 0 1 4 3zm1.7 4v1.6h8.6V7zm0 3v1.6h5.6V10z",
  arch: "M10 1.8 17.6 5.7 10 9.6 2.4 5.7zM2.4 8.4 10 12.3l7.6-3.9v2.3L10 14.6l-7.6-3.9zM2.4 12.7 10 16.6l7.6-3.9V15L10 18.9 2.4 15z",
  holds: "M10 2a8 8 0 1 1 0 16 8 8 0 0 1 0-16zM7 6.7v6.6h2.1V6.7zm3.9 0v6.6H13V6.7z",
  accounts: "M10 2.4a3.9 3.9 0 1 1 0 7.8 3.9 3.9 0 0 1 0-7.8zM2.8 17.5c.4-4 3.3-6 7.2-6s6.8 2 7.2 6z",
  play: "M5 2.8 16.5 10 5 17.2z",
  pause: "M5 3.5h3.6v13H5zM11.4 3.5H15v13h-3.6z",
} as const;

/** Line icons on the same grid. */
const LINES = {
  find: "M9 14.5a5.5 5.5 0 1 0 0-11 5.5 5.5 0 0 0 0 11ZM13 13l4 4",
  left: "M12 5l-5 5 5 5",
  right: "M8 5l5 5-5 5",
  close: "M5 5l10 10M15 5L5 15",
  copy: "M7 7V4h9v9h-3M4 7h9v9H4z",
  more: "M4 10h.1M10 10h.1M16 10h.1",
  moving: "M1.5 10c2-5.5 4-5.5 5.7 0s3.7 5.5 5.6 0 3.7-5.5 5.7 0",
  still: "M2 10h16",
  plus: "M10 4v12M4 10h12",
  minus: "M4 10h12",
  fit: "M4 8V4h4M12 4h4v4M16 12v4h-4M8 16H4v-4",
} as const;

export type IconName = keyof typeof FILLED | keyof typeof LINES;

export function Icon({ name }: { name: IconName }) {
  const filled = name in FILLED;
  return (
    <svg className="icon" viewBox="0 0 20 20" data-filled={filled || undefined} aria-hidden="true">
      <path d={filled ? FILLED[name as keyof typeof FILLED] : LINES[name as keyof typeof LINES]} fillRule="evenodd" />
    </svg>
  );
}
