/**
 * LAN-225: an upgrade replaces the hashed page files, so a tab opened before it gets a 404
 * for the next page it loads (or the sign-in page, once the session has ended). Loading
 * the whole page again gets the new version, so do that once; if it fails again soon
 * after, the caller shows the error instead of reloading in a loop.
 */
export const RELOAD_GAP_MS = 60_000;
const KEY = "aion-reloaded-at";

interface Host {
  now: () => number;
  get: () => string | null;
  set: (v: string) => void;
  reload: () => void;
}

const browser: Host = {
  now: () => Date.now(),
  get: () => window.sessionStorage.getItem(KEY),
  set: (v) => window.sessionStorage.setItem(KEY, v),
  reload: () => window.location.reload(),
};

/** Reloads unless it did so within the last minute. Returns whether it did. */
export function reloadOnce(host: Host = browser): boolean {
  try {
    const last = Number(host.get() ?? 0);
    if (host.now() - last < RELOAD_GAP_MS) return false;
    host.set(String(host.now()));
  } catch {
    return false; // No storage: a loop could not be ruled out.
  }
  host.reload();
  return true;
}

/** For `lazy()`: a page file that cannot be loaded reloads the tab once, then fails. */
export function loadPage<T>(load: () => Promise<T>, host: Host = browser): () => Promise<T> {
  return () =>
    load().catch((error: unknown) => {
      // Stay pending while the browser reloads, so no error flashes up.
      if (reloadOnce(host)) return new Promise<T>(() => {});
      throw error;
    });
}
