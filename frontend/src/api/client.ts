import { useCallback, useEffect, useRef, useState, useSyncExternalStore } from "react";
import type { GateMode } from "../lib/access";
import type { QaFailure } from "../lib/ask";
import { Behind } from "../lib/behind";
import { idleHeader } from "../lib/idle";
import { ConditionalCache, type FetchOutcome, type LoadResult } from "../lib/polling";

export class ApiError extends Error {
  constructor(
    public status: number,
    public code: string,
    message: string,
  ) {
    super(message);
  }
}

// Read-only API on 127.0.0.1. An in-memory conditional cache keeps navigation instant
// and sends If-None-Match on refresh so unchanged responses return 304 without re-parsing
// or bumping the real data update timestamp (LAN-288).
const cache = new ConditionalCache();

// LAN-172 / LAN-288: periodic refresh. The data changes about once a night (registration at
// 04:15 rebuilds the index). While the page is visible on a mutable date, every REFRESH_MS
// mounted resources revalidate in place via If-None-Match; immutable historical dates skip
// periodic polling. A refresh never blanks the page or shows a loader, and a failed refresh
// keeps the last good data (a 401 still goes to the gate).
export const REFRESH_MS = 5 * 60 * 1000;
const RETRY_MS = 60_000;

interface RefreshState {
  periodic: number;
  force: number;
}

let refreshState: RefreshState = { periodic: 0, force: 0 };
const refreshListeners = new Set<() => void>();

function notifyRefresh(): void {
  for (const listener of refreshListeners) listener();
}

/** Periodic background tick: skipped by resources pinned to immutable historical dates. */
export function refreshPeriodic(): void {
  refreshState = { periodic: refreshState.periodic + 1, force: refreshState.force };
  notifyRefresh();
}

/** Explicit invalidation (e.g. after a hold write or assist run finish): revalidates all mounted resources. */
export function refreshAll(): void {
  refreshState = { periodic: refreshState.periodic + 1, force: refreshState.force + 1 };
  notifyRefresh();
}

function subscribeRefresh(listener: () => void): () => void {
  refreshListeners.add(listener);
  return () => {
    refreshListeners.delete(listener);
  };
}

function getRefreshState(): RefreshState {
  return refreshState;
}

const behind = new Behind();

/** When the oldest figures on the page were loaded, once a refresh of them has failed; null while all is well. */
export function useBehind(): number | null {
  return useSyncExternalStore(behind.subscribe, behind.since, behind.since);
}

/**
 * Mount once (NextProvider). Ticks only while the document is visible and ``enabled`` is true
 * (paused on clearly immutable historical dates); after a failure retries every minute until it works.
 */
export function useAutoRefresh(intervalMs: number = REFRESH_MS, enabled: boolean = true): void {
  useEffect(() => {
    if (!enabled) return;
    let last = Date.now();
    const tick = () => {
      if (document.visibilityState !== "visible") return;
      if (Date.now() - last < (behind.since() === null ? intervalMs : Math.min(intervalMs, RETRY_MS))) return;
      last = Date.now();
      refreshPeriodic();
    };
    const back = () => {
      if (behind.since() === null) return;
      last = 0;
      tick();
    };
    // Twice as often as the shortest wait: a timer that comes a moment early would otherwise double it.
    const timer = window.setInterval(tick, Math.min(intervalMs, RETRY_MS) / 2);
    document.addEventListener("visibilitychange", tick);
    window.addEventListener("online", back);
    return () => {
      window.clearInterval(timer);
      window.removeEventListener("online", back);
      document.removeEventListener("visibilitychange", tick);
    };
  }, [intervalMs, enabled]);
}

// How people sign in, from the header nginx adds to /api/days: "1" = shared gate code,
// "accounts" = personal accounts (LAN-217), absent = no proxy (local start).
let gateMode: GateMode = "";
const gateListeners = new Set<() => void>();

function setGateMode(next: GateMode): void {
  if (gateMode === next) return;
  gateMode = next;
  for (const listener of gateListeners) listener();
}

function subscribeGate(listener: () => void): () => void {
  gateListeners.add(listener);
  return () => {
    gateListeners.delete(listener);
  };
}

function getGateSnapshot(): GateMode {
  return gateMode;
}

export function useGateMode(): GateMode {
  return useSyncExternalStore(subscribeGate, getGateSnapshot, getGateSnapshot);
}

/** To the sign-in page, which comes back here afterwards (it takes only addresses of the cockpit). */
function toSignIn(): void {
  window.location.assign(`${import.meta.env.BASE_URL}_gate/?to=${window.location.pathname}${window.location.search}`);
}

async function rawFetchJson<T>(url: string, ifNoneMatch: string | null): Promise<FetchOutcome<T>> {
  const res = await fetch(url, {
    cache: "no-store",
    headers: { Accept: "application/json", ...(ifNoneMatch ? { "If-None-Match": ifNoneMatch } : {}), ...idleHeader() },
  });
  if (url === api.days() && (res.ok || res.status === 304)) {
    const gate = res.headers.get("x-aion-gate")?.trim();
    setGateMode(gate === "accounts" || gate === "1" ? gate : "");
  }
  const etag = res.headers.get("etag");
  if (res.status === 304) {
    return { status: 304, etag };
  }
  const body = await res.json().catch(() => null);
  if (!res.ok) {
    const code = body && typeof body.error === "string" ? body.error : "http_error";
    // Behind the access gate (aiom / cloud demo), nginx answers 401 {"error":"unauthorized"}
    // once the session ends (docs/accounts.md) or the code is changed. Go back to the gate page
    // instead of showing a data error. The local cockpit API never returns 401.
    if (res.status === 401 && code === "unauthorized") {
      toSignIn();
    }
    const message = body && typeof body.message === "string" ? body.message : res.statusText;
    throw new ApiError(res.status, code, message);
  }
  return { status: 200, data: body as T, etag };
}

export function fetchJsonWithMeta<T>(url: string, revalidate: boolean = false): Promise<LoadResult<T>> {
  return cache.load<T>(url, rawFetchJson, { revalidate });
}

export function fetchJson<T>(url: string): Promise<T> {
  return fetchJsonWithMeta<T>(url, false).then((res) => res.data);
}

export class QaError extends Error {
  constructor(public failure: QaFailure) {
    super(failure.code);
  }
}

/** LAN-209: one uncached call to the Q&A service; POST when ``body`` is given. Throws ``QaError``. */
export function qaCall<T = unknown>(path: string, body?: Record<string, string>): Promise<T> {
  return serviceCall<T>(`qa/${path}`, body);
}

/** LAN-217: the same for account management on the sign-in service. */
export function authCall<T = unknown>(path: string, body?: Record<string, unknown>): Promise<T> {
  return serviceCall<T>(`auth/${path}`, body);
}

async function serviceCall<T>(path: string, body?: Record<string, unknown>): Promise<T> {
  const res = await fetch(`${BASE}api/${path}`, {
    method: body ? "POST" : "GET",
    cache: "no-store",
    headers: { Accept: "application/json", ...idleHeader(), ...(body ? { "Content-Type": "application/json" } : {}) },
    body: body ? JSON.stringify(body) : undefined,
  }).catch(() => {
    throw new QaError({ status: 0, code: "network" });
  });
  const data = await res.json().catch(() => null);
  if (res.ok && data) return data as T;
  // 401 means signed out (see fetchJson); a missing right or the Q&A passcode answers 403.
  if (res.status === 401) toSignIn();
  const message = typeof data?.message === "string" ? data.message : undefined;
  const errors = Array.isArray(data?.errors) ? data.errors.filter((item: unknown) => typeof item === "string") : undefined;
  // A 429 without a code of the service is nginx's: too many requests from this address (LAN-262).
  const code = data?.error ?? (res.status === 429 ? "too_many" : "http_error");
  throw new QaError({ status: res.status, code, remaining: data?.remaining, message, errors });
}

export interface Resource<T> {
  data: T | null;
  error: ApiError | Error | null;
  loading: boolean;
  /** Epoch ms when the displayed data last actually updated (not bumped by 304). */
  updatedAt: number | null;
  retry: () => void;
}

export interface ResourceOptions {
  /** When false, periodic background ticks skip this URL (manual retry / refreshAll still work). */
  poll?: boolean;
}

export function useResource<T>(url: string | null, options: ResourceOptions = {}): Resource<T> {
  const { poll = true } = options;
  const [nonce, setNonce] = useState(0);
  const refresh = useSyncExternalStore(subscribeRefresh, getRefreshState, getRefreshState);
  // The url, refresh generations, and real data update time of the last successful load.
  const loadedRef = useRef<{ url: string | null; periodic: number; force: number; nonce: number; at: number }>({
    url: null,
    periodic: -1,
    force: -1,
    nonce: -1,
    at: 0,
  });
  const seqRef = useRef(0);
  const [state, setState] = useState<{
    data: T | null;
    error: ApiError | Error | null;
    loading: boolean;
    updatedAt: number | null;
  }>({
    data: null,
    error: null,
    loading: !!url,
    updatedAt: null,
  });

  const retry = useCallback(() => {
    if (url) cache.drop(url);
    setNonce((n) => n + 1);
  }, [url]);

  useEffect(() => {
    if (!url) {
      seqRef.current += 1;
      setState((prev) =>
        prev.data === null && prev.error === null && !prev.loading && prev.updatedAt === null
          ? prev
          : { data: null, error: null, loading: false, updatedAt: null },
      );
      return;
    }

    const sameUrl = loadedRef.current.url === url;
    const onlyPeriodic =
      sameUrl &&
      loadedRef.current.force === refresh.force &&
      loadedRef.current.nonce === nonce &&
      loadedRef.current.periodic !== refresh.periodic;

    // Immutable historical resource: skip periodic background polling completely.
    if (onlyPeriodic && !poll) {
      loadedRef.current.periodic = refresh.periodic;
      return;
    }

    const revalidate =
      sameUrl &&
      (loadedRef.current.periodic !== refresh.periodic ||
        loadedRef.current.force !== refresh.force ||
        loadedRef.current.nonce !== nonce);
    const silent = sameUrl && loadedRef.current.nonce === nonce && revalidate;

    let alive = true;
    const reqSeq = (seqRef.current += 1);
    if (!silent) {
      setState((prev) => ({ data: prev.data, error: null, loading: true, updatedAt: prev.updatedAt }));
    }

    fetchJsonWithMeta<T>(url, revalidate).then(
      (result) => {
        if (!alive || seqRef.current !== reqSeq) return;
        // On 304, result.updatedAt is the original 200 timestamp (never bumped by 304).
        loadedRef.current = {
          url,
          periodic: refresh.periodic,
          force: refresh.force,
          nonce,
          at: result.updatedAt,
        };
        behind.drop(loadedRef);
        setState((prev) => {
          if (
            prev.data === result.data &&
            prev.error === null &&
            !prev.loading &&
            prev.updatedAt === result.updatedAt
          ) {
            return prev;
          }
          return { data: result.data, error: null, loading: false, updatedAt: result.updatedAt };
        });
      },
      (error: Error) => {
        if (!alive || seqRef.current !== reqSeq) return;
        if (silent) return behind.add(loadedRef, loadedRef.current.at);
        setState({ data: null, error, loading: false, updatedAt: null });
      },
    );

    return () => {
      alive = false;
    };
  }, [url, nonce, refresh.periodic, refresh.force, poll]);

  // Another address, or another page: what was old is no longer shown.
  useEffect(() => () => behind.drop(loadedRef), [url]);

  return { ...state, retry };
}

// Deploy prefix. "/" on the collector; a sub-path build (AION_BASE=/aion/) puts the
// app, its API calls and exports under that path behind a reverse proxy.
export const BASE = import.meta.env.BASE_URL.endsWith("/") ? import.meta.env.BASE_URL : `${import.meta.env.BASE_URL}/`;
export const ROUTER_BASENAME = BASE === "/" ? undefined : BASE.replace(/\/$/, "");

export const api = {
  days: () => `${BASE}api/days`,
  me: () => `${BASE}api/auth/me`,
  fleet: (date: string) => `${BASE}api/fleet?date=${encodeURIComponent(date)}`,
  quality: (date: string) => `${BASE}api/quality?date=${encodeURIComponent(date)}`,
  timeline: (date: string, days: number) =>
    `${BASE}api/timeline?date=${encodeURIComponent(date)}&days=${days}`,
  device: (id: string, date: string) =>
    `${BASE}api/device/${encodeURIComponent(id)}?date=${encodeURIComponent(date)}`,
  deviceTrend: (id: string, date: string, days: number) =>
    `${BASE}api/device/${encodeURIComponent(id)}/trend?date=${encodeURIComponent(date)}&days=${days}`,
  deviceRisks: (id: string, date: string, days: number) =>
    `${BASE}api/device/${encodeURIComponent(id)}/risks?date=${encodeURIComponent(date)}&days=${days}`,
  export: (name: string, date: string) => `${BASE}export/${name}?date=${encodeURIComponent(date)}`,
  pipeline: () => `${BASE}api/pipeline`,
  assist: (date: string) => `${BASE}api/assist?date=${encodeURIComponent(date)}`,
  backups: (month: string) => `${BASE}api/backups?month=${encodeURIComponent(month)}`,
  backupDiff: (id: string, date: string) =>
    `${BASE}api/backups/diff?device=${encodeURIComponent(id)}&date=${encodeURIComponent(date)}`,
  baseline: (date: string) => `${BASE}api/backups/baseline?date=${encodeURIComponent(date)}`,
  backupFile: (date: string, id: string) =>
    `${BASE}export/backup/${encodeURIComponent(date)}/${encodeURIComponent(id)}.cfg`,
};
