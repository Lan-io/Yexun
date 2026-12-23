/** Line icons on a 20px grid, copied from docs/designs/mockups/yexun-final.html. */
const PATHS = {
  overview: "M3 5h14M3 10h9M3 15h6",
  risks: "M10 3.2 17.4 16H2.6ZM10 8v3.6M10 13.8v.1",
  history: "M3 16V9M7.7 16V4M12.3 16v-5M17 16V7",
  collect: "M10 3v9m0 0 3.5-3.5M10 12 6.5 8.5M3.5 16.5h13",
  backups:
    "M4 6.5C4 5.1 6.7 4 10 4s6 1.1 6 2.5S13.3 9 10 9 4 7.9 4 6.5Zm0 0v7C4 14.9 6.7 16 10 16s6-1.1 6-2.5v-7M4 10c0 1.4 2.7 2.5 6 2.5s6-1.1 6-2.5",
  ask: "M4 4.5h12V13H9.5L6 16v-3H4Z",
  arch: "M7.5 3.5h5v4h-5ZM3 12.5h5v4H3ZM12 12.5h5v4h-5ZM10 7.5V10M5.5 12.5V10h9v2.5",
  holds: "M7 5v10M13 5v10",
  accounts: "M10 10a3 3 0 1 0 0-6 3 3 0 0 0 0 6ZM4 16.5c.6-2.7 2.9-4 6-4s5.4 1.3 6 4",
  find: "M9 14.5a5.5 5.5 0 1 0 0-11 5.5 5.5 0 0 0 0 11ZM13 13l4 4",
  left: "M12 5l-5 5 5 5",
  right: "M8 5l5 5-5 5",
  close: "M5 5l10 10M15 5L5 15",
  copy: "M7 7V4h9v9h-3M4 7h9v9H4z",
  more: "M4 10h.1M10 10h.1M16 10h.1",
} as const;

export type IconName = keyof typeof PATHS;

export function Icon({ name }: { name: IconName }) {
  return (
    <svg className="icon" viewBox="0 0 20 20" aria-hidden="true">
      <path d={PATHS[name]} />
    </svg>
  );
}
