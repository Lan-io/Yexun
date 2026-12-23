/**
 * LAN-243: where a page was left, and how to get back there although its data comes later.
 * The browser restores the position at once, when the page is still short, so /next does it itself. No React.
 */

/** What the page and the reader do; the window in the app, a stand-in in the tests. */
export interface View {
  top: () => number;
  /** The lowest position the page can be scrolled to right now. */
  limit: () => number;
  scrollTo: (top: number) => void;
  /** Calls back whenever the page gets longer or shorter. Returns the way to stop. */
  onResize: (heard: () => void) => () => void;
  /** Calls back when the reader scrolls, presses or types a scroll key. */
  onReader: (heard: () => void) => () => void;
  after: (ms: number, then: () => void) => () => void;
}

/** Once there, the page is held for so long after it last grew: a part above that comes late would push it down. */
export const QUIET_MS = 3_000;
/** Data that takes longer is not waited for: by then a jump would surprise. */
export const PATIENCE_MS = 20_000;

/**
 * Brings the page back to ``target`` and holds it there while it is still being filled. Until the page is long
 * enough its top is shown, so a page that fails to load shows what it has to say. Ends for good when the reader
 * does something, when the page has come to rest, or when patience runs out. Returns the way to end it early.
 */
export function returnTo(view: View, target: number, ended: () => void = () => undefined): () => void {
  let over = false;
  let quiet = () => undefined as void;
  const stops: (() => void)[] = [];
  const end = () => {
    if (over) return;
    over = true;
    quiet();
    for (const stop of stops) stop();
    ended();
  };
  const place = () => {
    if (over) return;
    quiet();
    const there = view.limit() >= target - 1;
    const top = there ? target : 0;
    if (Math.abs(view.top() - top) > 1) view.scrollTo(top);
    if (there) quiet = view.after(QUIET_MS, end);
  };
  stops.push(view.onResize(place), view.onReader(end), view.after(PATIENCE_MS, end));
  place();
  return end;
}

/** One entry of the browser's history: the same address opened twice has two places. */
export const entryOf = (key: string, address: string) => `${key} ${address}`;

/**
 * Where a page that has just come up belongs. ``null``: leave it where it is.
 * A link to another page starts at its top; a change inside a page moves nothing.
 */
export function placeFor(step: { back: boolean; samePage: boolean; left: number | undefined }): number | null {
  if (step.back) return step.left ?? (step.samePage ? null : 0);
  return step.samePage ? null : 0;
}

const KEY = "yexun-next-places";
const KEPT = 50;

type Store = Pick<Storage, "getItem" | "setItem">;

/** Places survive a reload and a visit to a page outside /next, in this tab only. */
export function readPlaces(store: () => Store): Map<string, number> {
  try {
    const rows: unknown = JSON.parse(store().getItem(KEY) ?? "[]");
    if (!Array.isArray(rows)) return new Map();
    return new Map(rows.filter((row): row is [string, number] => Array.isArray(row) && typeof row[0] === "string" && Number.isFinite(row[1])));
  } catch {
    return new Map();
  }
}

export function savePlaces(store: () => Store, places: Map<string, number>): void {
  try {
    store().setItem(KEY, JSON.stringify([...places].slice(-KEPT)));
  } catch {
    // Private mode or a full store: going back then starts at the top after a reload.
  }
}
