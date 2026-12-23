import { useEffect, useLayoutEffect, useRef } from "react";
import { useLocation, useNavigationType } from "react-router";
import { entryOf, placeFor, readPlaces, returnTo, savePlaces, type View } from "../lib/scroll";
import { pageOf } from "../lib/sections";

const SCROLL_KEYS = new Set(["ArrowUp", "ArrowDown", "PageUp", "PageDown", "Home", "End", " ", "Tab"]);
const store = () => window.sessionStorage;

const view: View = {
  top: () => window.scrollY,
  limit: () => Math.max(0, document.documentElement.scrollHeight - window.innerHeight),
  scrollTo: (top) => window.scrollTo(0, top),
  onResize: (heard) => {
    const watch = new ResizeObserver(heard);
    watch.observe(document.body);
    return () => watch.disconnect();
  },
  onReader: (heard) => {
    const onKey = (event: KeyboardEvent) => {
      if (SCROLL_KEYS.has(event.key)) heard();
    };
    const acts = ["wheel", "touchmove", "pointerdown"] as const;
    for (const act of acts) window.addEventListener(act, heard, { passive: true, capture: true });
    window.addEventListener("keydown", onKey, true);
    return () => {
      for (const act of acts) window.removeEventListener(act, heard, true);
      window.removeEventListener("keydown", onKey, true);
    };
  },
  after: (ms, then) => {
    const timer = window.setTimeout(then, ms);
    return () => window.clearTimeout(timer);
  },
};

/** The entry the browser is on, as the router names it: its key is in the state of the history. */
const markOf = (key: string, hash: string) => `${key}${hash}`;
const markNow = () => markOf((window.history.state as { key?: string } | null)?.key ?? "default", window.location.hash);

const cameBack = () => {
  const [entry] = performance.getEntriesByType("navigation") as PerformanceNavigationTiming[];
  return entry?.type === "reload" || entry?.type === "back_forward";
};

/** Another page starts at its top; back and forward return to where that page was left. */
export function useScrollPlace(): void {
  const { key, pathname, search, hash } = useLocation();
  const back = useNavigationType() === "POP";
  const entry = entryOf(key, pathname + search + hash);
  const page = pageOf(pathname);

  const places = useRef<Map<string, number> | null>(null);
  places.current ??= readPlaces(store);
  /** The entry on screen, its page, and how far down it is: a target on the way counts as reached. */
  const at = useRef<{ entry: string | null; mark: string; page: string | null; top: number }>({ entry: null, mark: "", page: null, top: 0 });
  const stop = useRef<(() => void) | null>(null);

  useLayoutEffect(() => {
    const kept = places.current!;
    if (at.current.entry === entry) return;
    // Copied before the way back is ended: that reads the position, and the page left is no longer there.
    const was = { ...at.current };
    stop.current?.();
    if (was.entry !== null) {
      kept.delete(was.entry); // moves it to the end, the oldest are dropped first
      kept.set(was.entry, was.top);
    }
    // The first page of this document: only a reload or a step back brings the reader to a place left before.
    const target = was.entry === null && !cameBack() ? null : placeFor({ back, samePage: was.page === page, left: kept.get(entry) });
    at.current = { entry, mark: markOf(key, hash), page, top: target ?? was.top };
    if (target === null) return;
    if (!back || target === 0) window.scrollTo(0, target);
    else {
      stop.current = returnTo(view, target, () => {
        at.current.top = window.scrollY;
        stop.current = null;
      });
    }
  }, [entry, key, hash, page, back]);

  useEffect(() => {
    const onScroll = () => {
      // The address can be one step ahead of the page on screen, and this scrolling then belongs to the next one.
      if (!stop.current && at.current.mark === markNow()) at.current.top = window.scrollY;
    };
    // Outside /next the browser goes on doing this itself.
    const onHide = () => {
      const { entry: open, top } = at.current;
      if (open !== null) places.current!.set(open, top);
      savePlaces(store, places.current!);
      window.history.scrollRestoration = "auto";
    };
    const onShow = () => {
      window.history.scrollRestoration = "manual";
    };
    onShow();
    window.addEventListener("scroll", onScroll, { passive: true });
    window.addEventListener("pagehide", onHide);
    window.addEventListener("pageshow", onShow);
    return () => {
      window.removeEventListener("scroll", onScroll);
      window.removeEventListener("pagehide", onHide);
      window.removeEventListener("pageshow", onShow);
      window.history.scrollRestoration = "auto";
    };
  }, []);
}
