/**
 * LAN-251: where a page of the cockpit of before stands now, and where ``/next`` went when it became ``/deck``.
 * Pure. Of the old filters only those with a counterpart come along: the night, the period, one change, one risk.
 */
import { HOME } from "./sections.ts";

const KEPT = ["date", "days", "diff"];

/** The address to go to instead, or ``null`` when this one is right. Without the deploy prefix. */
export function movedTo(pathname: string, search: string): string | null {
  const path = pathname.replace(/\/+$/, "") || "/";
  const old = new URLSearchParams(search);
  const to = (page: string) => {
    const kept = new URLSearchParams(KEPT.flatMap((key) => (old.has(key) ? [[key, old.get(key)!]] : [])));
    return page + (kept.size ? `?${kept}` : "");
  };
  if (path === "/next" || path.startsWith("/next/")) return HOME + path.slice("/next".length) + search;
  // One device used to open in a drawer beside the page.
  const device = encodeURIComponent(old.get("inspect") ?? "");
  switch (path) {
    case "/":
    case "/home":
      return to(HOME);
    case `${HOME}/fleet`:
      return to(device ? `${HOME}/device/${device}` : HOME);
    case `${HOME}/timeline`:
      return to(`${HOME}/history`);
    case `${HOME}/ops`:
      return to(`${HOME}/collect`);
    case HOME:
      return device ? to(`${HOME}/device/${device}`) : null;
    case `${HOME}/risks`: {
      const code = old.get("code") ?? "all";
      if (device) return to(code === "all" ? `${HOME}/device/${device}` : `${HOME}/risks/${device}/${encodeURIComponent(code)}`);
      const tab = old.get("tab") ?? "";
      return ["change", "alarms", "parse"].includes(tab) ? to(`${HOME}/risks/${tab}`) : null;
    }
    default:
      return null;
  }
}
