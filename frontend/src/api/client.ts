import { useCallback, useEffect, useRef, useState, useSyncExternalStore } from "react";
import type { GateMode } from "../lib/access";
import type { QaFailure } from "../lib/ask";
import { Behind } from "../lib/behind";
import { idleHeader } from "../lib/idle";

export class ApiError extends Error {
  constructor(
    public status: number,
    public code: string,
    message: string,
  ) {
    super(message);
  }
}

// Read-only API on 127.0.0.1. A session cache keeps navigation instant; the auto
// refresh below clears it so an open page (a /wall screen left on for days) picks up
// the next night's data without a reload.
const cache = new Map<string, Promise<unknown>>();

// LAN-172: periodic refresh. The data changes about once a night (registration at
// 04:15 rebuilds the index). While the page is visible, every REFRESH_MS the cache is
// dropped and every mounted resource refetches in place; a page that comes back into
// view after REFRESH_MS refreshes at once. A refresh never blanks the page or shows a
// loader, and a failed refresh keeps the last good data (a 401 still goes to the gate).
export const REFRESH_MS = 5 * 60 * 1000;
const RETRY_MS = 60_000;
let refreshGeneration = 0;
const refreshListeners = new Set<() => void>();

export function refreshAll(): void {
  cache.clear();
  refreshGeneration += 1;
  for (const listener of refreshListeners) listener();
}

function subscribeRefresh(listener: () => void): () => void {
  refreshListeners.add(listener);
  return () => {
    refreshListeners.delete(listener);
  };
}

function getRefreshGeneration(): number {
  return refreshGeneration;
}

const behind = new Behind();

/** When the oldest figures on the page were loaded, once a refresh of them has failed; null while all is well. */
export function useBehind(): number | null {
  return useSyncExternalStore(behind.subscribe, behind.since, behind.since);
}

/** Mount once (DeckProvider). Ticks only while the document is visible; after a failure every minute until it works. */
export function useAutoRefresh(intervalMs: number = REFRESH_MS): void {
  useEffect(() => {
    let last = Date.now();
    const tick = () => {
      if (document.visibilityState !== "visible") return;
      if (Date.now() - last < (behind.since() === null ? intervalMs : Math.min(intervalMs, RETRY_MS))) return;
      last = Date.now();
      refreshAll();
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
  }, [intervalMs]);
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

export function fetchJson<T>(url: string): Promise<T> {
  const hit = cache.get(url);
  if (hit) return hit as Promise<T>;
  const request = fetch(url, { headers: { Accept: "application/json", ...idleHeader() } }).then(async (res) => {
    const body = await res.json().catch(() => null);
    if (!res.ok) {
      cache.delete(url);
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
    if (url === api.days()) {
      const gate = res.headers.get("x-aion-gate")?.trim();
      setGateMode(gate === "accounts" || gate === "1" ? gate : "");
    }
    return body as T;
  });
  request.catch(() => cache.delete(url));
  cache.set(url, request);
  return request;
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
  retry: () => void;
}

export function useResource<T>(url: string | null): Resource<T> {
  const [nonce, setNonce] = useState(0);
  const generation = useSyncExternalStore(subscribeRefresh, getRefreshGeneration, getRefreshGeneration);
  // The url and refresh generation of the last successful load.
  const loadedRef = useRef<{ url: string | null; generation: number; at: number }>({ url: null, generation: -1, at: 0 });
  const [state, setState] = useState<{ data: T | null; error: ApiError | Error | null; loading: boolean }>({
    data: null,
    error: null,
    loading: !!url,
  });

  const retry = useCallback(() => {
    if (url) cache.delete(url);
    setNonce((n) => n + 1);
  }, [url]);

  useEffect(() => {
    if (!url) {
      setState({ data: null, error: null, loading: false });
      return;
    }
    let alive = true;
    // Same url already shown, only the refresh generation moved: refetch silently.
    const silent = loadedRef.current.url === url && loadedRef.current.generation !== generation;
    if (!silent) setState((prev) => ({ data: prev.data, error: null, loading: true }));
    fetchJson<T>(url).then(
      (data) => {
        if (!alive) return;
        loadedRef.current = { url, generation, at: Date.now() };
        behind.drop(loadedRef);
        setState({ data, error: null, loading: false });
      },
      (error: Error) => {
        if (!alive) return;
        if (silent) return behind.add(loadedRef, loadedRef.current.at);
        setState({ data: null, error, loading: false });
      },
    );
    return () => {
      alive = false;
    };
  }, [url, nonce, generation]);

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
