import { useEffect, useLayoutEffect, useRef } from "react";
import { useLocation, useNavigationType } from "react-router";
import { entryOf, placeFor, readPlaces, returnTo, savePlaces, type View } from "../lib/scroll";
import { pageOf } from "../lib/sections";
import { useNext } from "../state";

const SCROLL_KEYS = new Set(["ArrowUp", "ArrowDown", "PageUp", "PageDown", "Home", "End", " "]);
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
  onScroll: (heard) => {
    window.addEventListener("scroll", heard, { passive: true });
    return () => window.removeEventListener("scroll", heard);
  },
  onReader: (heard) => {
    const onKey = (event: KeyboardEvent) => {
      if (SCROLL_KEYS.has(event.key)) heard("scroll");
      else if (event.key === "Tab") heard("press");
    };
    const onScroll = () => heard("scroll");
    const onPress = () => heard("press");
    const always = { passive: true, capture: true };
    window.addEventListener("wheel", onScroll, always);
    window.addEventListener("touchmove", onScroll, always);
    window.addEventListener("pointerdown", onPress, always);
    window.addEventListener("keydown", onKey, true);
    return () => {
      window.removeEventListener("wheel", onScroll, true);
      window.removeEventListener("touchmove", onScroll, true);
      window.removeEventListener("pointerdown", onPress, true);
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

/**
 * Another page starts at its top; back and forward return to where that page was left. Another night or span on the
 * same page stays where the reader is, although the page is short until its data comes.
 */
export function useScrollPlace(): void {
  const { key, pathname, search, hash } = useLocation();
  const back = useNavigationType() === "POP";
  const entry = entryOf(key, pathname + search + hash);
  const page = pageOf(pathname);
  const { date } = useNext();
  /** What the figures on the page are of; unknown until the nights are. */
  const period = date && `${date}/${new URLSearchParams(search).get("days") ?? ""}`;

  const places = useRef<Map<string, number> | null>(null);
  places.current ??= readPlaces(store);
  /** The entry on screen, its page, and how far down it is: a target on the way counts as reached. */
  const at = useRef<{ entry: string | null; mark: string; page: string | null; period: string | null; top: number; shown: number | null }>({
    entry: null,
    mark: "",
    page: null,
    period: null,
    top: 0,
    shown: null,
  });
  const stop = useRef<(() => void) | null>(null);

  useLayoutEffect(() => {
    const kept = places.current!;
    // The newest night can also move on by itself, in a page left open.
    const turned = at.current.page === page && period !== null && at.current.period !== null && at.current.period !== period;
    if (at.current.entry === entry && !turned) {
      at.current.period = period ?? at.current.period;
      return;
    }
    // Copied before the way back is ended: that reads the position, and the page left is no longer there.
    const was = { ...at.current };
    stop.current?.();
    if (was.entry !== null && was.entry !== entry) {
      kept.delete(was.entry); // moves it to the end, the oldest are dropped first
      kept.set(was.entry, was.top);
    }
    // The first page of this document: only a reload or a step back brings the reader to a place left before.
    const stays = was.entry === entry || (was.entry === null && !cameBack());
    const place = stays ? null : placeFor({ back, samePage: was.page === page, left: kept.get(entry) });
    const target = place ?? was.top;
    at.current = { entry, mark: markOf(key, hash), page, period: period ?? was.period, top: target, shown: null };
    if (place === null && !turned) return;
    if (target === 0) {
      if (place === 0) window.scrollTo(0, 0);
      return;
    }
    stop.current = returnTo(
      view,
      target,
      (scrolled) => {
        // A press while the page is short, on the next night for one, does not give the place up.
        if (scrolled) at.current.top = window.scrollY;
        else at.current.shown = window.scrollY;
        stop.current = null;
      },
      place === null ? "lowest" : "top",
    );
  }, [entry, key, hash, page, period, back]);

  useEffect(() => {
    const onScroll = () => {
      // The address can be one step ahead of the page on screen, and this scrolling then belongs to the next one.
      if (stop.current || at.current.mark !== markNow()) return;
      // Told late of where a page cut short had put the reader; nobody has scrolled yet.
      if (window.scrollY === at.current.shown) return;
      at.current.shown = null;
      at.current.top = window.scrollY;
    };
    // Outside the cockpit the browser goes on doing this itself.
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
