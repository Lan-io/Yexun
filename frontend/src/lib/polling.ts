/**
 * LAN-288: pure conditional-request cache (ETag / 304) and historical-date
 * smart polling rules. Zero DOM dependencies so node --test covers every branch.
 */

export interface CacheEntry<T = unknown> {
  data: T;
  etag: string | null;
  /** Epoch ms when a 200 response last delivered fresh data. Never bumped by 304. */
  updatedAt: number;
  /** Epoch ms of the most recent successful 200 or 304 check. */
  checkedAt: number;
}

export interface FetchOutcome<T = unknown> {
  status: 200 | 304;
  data?: T;
  etag: string | null;
}

export interface LoadResult<T = unknown> {
  data: T;
  etag: string | null;
  updatedAt: number;
  checkedAt: number;
  notModified: boolean;
  fromCache: boolean;
}

export type ConditionalFetcher<T = unknown> = (
  url: string,
  ifNoneMatch: string | null,
) => Promise<FetchOutcome<T>>;

export const DEFAULT_CACHE_MAX_ENTRIES = 128;

/**
 * Bounded LRU in-memory conditional cache keyed by URL.
 *
 * - Enforces a maximum entry count (default ``DEFAULT_CACHE_MAX_ENTRIES``) and
 *   evicts the least-recently-used entry on write overflow.
 * - Cache hits and 200/304 updates refresh recency order (Map tail = MRU,
 *   Map head = LRU); ``peek()`` inspects without mutating LRU order.
 * - Eviction removes only the cache map entry and never mutates or clears data
 *   references already held by mounted React components.
 * - Deduplicates concurrent in-flight fetches for the same URL.
 * - Sends ``If-None-Match`` on revalidation when a prior ETag + data exist.
 * - On ``304 Not Modified``, keeps the previous data reference and its real
 *   ``updatedAt`` timestamp intact (never treats 304 as a data update).
 * - On error, preserves the previous cached entry so callers can keep showing
 *   the last good figures and retry with the same ETag later.
 */
export class ConditionalCache {
  readonly maxEntries: number;
  private readonly entries = new Map<string, CacheEntry<unknown>>();
  private readonly inFlight = new Map<string, Promise<LoadResult<unknown>>>();

  constructor(maxEntries: number = DEFAULT_CACHE_MAX_ENTRIES) {
    const normalized = Number.isFinite(maxEntries) ? Math.floor(maxEntries) : DEFAULT_CACHE_MAX_ENTRIES;
    this.maxEntries = Math.max(1, normalized);
  }

  get size(): number {
    return this.entries.size;
  }

  peek<T>(url: string): CacheEntry<T> | undefined {
    return this.entries.get(url) as CacheEntry<T> | undefined;
  }

  drop(url: string): void {
    this.entries.delete(url);
  }

  clear(): void {
    this.entries.clear();
  }

  private touch<T>(url: string, entry: CacheEntry<T>): void {
    this.entries.delete(url);
    this.entries.set(url, entry);
  }

  private store<T>(url: string, entry: CacheEntry<T>): void {
    this.touch(url, entry);
    while (this.entries.size > this.maxEntries) {
      const oldest = this.entries.keys().next().value;
      if (oldest === undefined) break;
      this.entries.delete(oldest);
    }
  }

  load<T>(
    url: string,
    fetcher: ConditionalFetcher<T>,
    options: { revalidate?: boolean; now?: () => number } = {},
  ): Promise<LoadResult<T>> {
    const { revalidate = false, now = Date.now } = options;
    const existing = this.entries.get(url) as CacheEntry<T> | undefined;
    if (!revalidate && existing !== undefined) {
      this.touch(url, existing);
      return Promise.resolve({
        data: existing.data,
        etag: existing.etag,
        updatedAt: existing.updatedAt,
        checkedAt: existing.checkedAt,
        notModified: false,
        fromCache: true,
      });
    }

    const active = this.inFlight.get(url);
    if (active) {
      return active as Promise<LoadResult<T>>;
    }

    const ifNoneMatch = existing !== undefined ? existing.etag : null;
    const run = (async (): Promise<LoadResult<T>> => {
      const outcome = await fetcher(url, ifNoneMatch);
      const stamp = now();
      if (outcome.status === 304) {
        if (existing !== undefined) {
          const nextEtag = outcome.etag ?? existing.etag;
          const kept: CacheEntry<T> = {
            data: existing.data,
            etag: nextEtag,
            updatedAt: existing.updatedAt,
            checkedAt: stamp,
          };
          this.store(url, kept);
          return {
            data: kept.data,
            etag: kept.etag,
            updatedAt: kept.updatedAt,
            checkedAt: kept.checkedAt,
            notModified: true,
            fromCache: false,
          };
        }
        // Defensive fallback if a proxy returned 304 without a local body.
        const fresh = await fetcher(url, null);
        if (fresh.status !== 200 || fresh.data === undefined) {
          throw new Error("unexpected 304 without cached payload");
        }
        const entry: CacheEntry<T> = {
          data: fresh.data,
          etag: fresh.etag,
          updatedAt: stamp,
          checkedAt: stamp,
        };
        this.store(url, entry);
        return {
          data: entry.data,
          etag: entry.etag,
          updatedAt: entry.updatedAt,
          checkedAt: entry.checkedAt,
          notModified: false,
          fromCache: false,
        };
      }

      const entry: CacheEntry<T> = {
        data: outcome.data as T,
        etag: outcome.etag,
        updatedAt: stamp,
        checkedAt: stamp,
      };
      this.store(url, entry);
      return {
        data: entry.data,
        etag: entry.etag,
        updatedAt: entry.updatedAt,
        checkedAt: entry.checkedAt,
        notModified: false,
        fromCache: false,
      };
    })();

    const settled = run.finally(() => {
      if (this.inFlight.get(url) === settled) {
        this.inFlight.delete(url);
      }
    });
    this.inFlight.set(url, settled as Promise<LoadResult<unknown>>);
    return settled;
  }
}

export interface PollingDateContext {
  /** Selected night currently displayed on screen. */
  date: string | null;
  /** Today in Taipei (local mode) or dataset.last_day (demo mode). */
  newest: string;
  /** Newest finished night in /api/days. */
  latest: string | null;
  /** Explicit ?date= parameter in the URL, or null when following the latest night. */
  asked: string | null;
  demo: boolean;
}

/**
 * True when the viewer is staying on a clearly immutable historical date where
 * periodic background polling adds only pointless I/O.
 *
 * - Current today (``date === newest``) is mutable -> returns false.
 * - Following the latest night without an explicit ``?date=`` (``asked === null``)
 *   in local mode stays mutable so a page left open overnight advances when
 *   tonight's batch finishes -> returns false.
 * - Explicitly viewing a past date strictly earlier than both ``newest`` and
 *   ``latest`` (or any date earlier than ``newest`` on a static demo dataset)
 *   is immutable -> returns true.
 */
export function isImmutableHistoricalDate(ctx: PollingDateContext): boolean {
  const { date, newest, latest, asked, demo } = ctx;
  if (!date) return false;
  if (demo) return date < newest;
  if (asked === null) return false;
  return asked < newest && (latest === null || asked !== latest);
}

const DATE_PARAM_RE = /[?&]date=(\d{4}-\d{2}-\d{2})(?:&|$)/;
const MONTH_PARAM_RE = /[?&]month=(\d{4}-\d{2})(?:&|$)/;

/**
 * True when a request URL itself targets a historical date or month strictly
 * earlier than the mutable boundary (``newest`` and ``latest``).
 */
export function isUrlImmutableHistorical(
  url: string,
  newest: string,
  latest: string | null,
): boolean {
  const dateMatch = DATE_PARAM_RE.exec(url);
  if (dateMatch) {
    const day = dateMatch[1];
    return day < newest && (latest === null || day !== latest);
  }
  const monthMatch = MONTH_PARAM_RE.exec(url);
  if (monthMatch) {
    const month = monthMatch[1];
    const newestMonth = newest.slice(0, 7);
    const latestMonth = (latest ?? newest).slice(0, 7);
    return month < newestMonth && month < latestMonth;
  }
  return false;
}
