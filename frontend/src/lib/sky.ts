import type { DeviceCard } from "../api/types";
import type { LedgerGroup, LedgerRow } from "./ledger";

/**
 * Outline of the lit part of a moon of radius ``r`` around 0,0. The lit area is exactly the
 * share ``k`` of the disc, so 9 of 22 healthy devices light 9/22 of it. Lit from the left,
 * like the moon in the logo.
 */
export function moonPath(k: number, r: number): string {
  const share = Math.max(0, Math.min(1, k));
  if (share === 0) return "";
  if (share === 1) return `M0 ${-r}A${r} ${r} 0 1 0 0 ${r}A${r} ${r} 0 1 0 0 ${-r}Z`;
  const rx = Math.abs(1 - 2 * share) * r;
  // The edge of the shadow bulges into the dark side past half, into the lit side before it.
  return `M0 ${-r}A${r} ${r} 0 0 0 0 ${r}A${+rx.toFixed(3)} ${r} 0 0 ${share > 0.5 ? 0 : 1} 0 ${-r}Z`;
}

export interface House {
  deviceId: string;
  host: string;
  /** Left and right edge, 0–1 across the round: when the patrol arrived and when it left. */
  from: number;
  to: number;
  /** Role as height, 0–1: core tallest, access lowest. */
  height: number;
  /** Share of ports that are up; null = not known, no windows are drawn. */
  lit: number | null;
  /** The worst open row of the device; null = nothing P0–P2. */
  item: LedgerRow | null;
  /** Nights the problem has lasted; 1 = new tonight. */
  nights: number;
  /** Not collected: drawn as an outline, never as a quiet device. */
  dark: boolean;
  /** The report looked and found nothing P0–P2. Unparsed output is not calm. */
  calm: boolean;
}

const UNSEEN = new Set(["collect_failed", "not_run", "no_data"]);

export const seconds = (stamp: string | undefined): number | null => {
  const m = /(\d{2}):(\d{2}):(\d{2})/.exec(stamp ?? "");
  return m ? Number(m[1]) * 3600 + Number(m[2]) * 60 + Number(m[3]) : null;
};

const RANK: Record<string, number> = { P0: 0, P1: 1, P2: 2 };
const TALL: Record<string, number> = { core: 1, border: 0.8, aggregation: 0.64 };

/**
 * The night's round as a street: one house per device, in the order and for as long as the
 * patrol stood there. One device is one house, so lit and troubled houses add up to the
 * healthy rate the report gives.
 */
export function street(devices: DeviceCard[], groups: LedgerGroup[]): House[] {
  const worst = new Map<string, LedgerRow>();
  const order = (r: LedgerRow) => (r.kind === "held" ? 10 : 0) + (RANK[r.row.severity?.toUpperCase() ?? ""] ?? 5) + (r.kind === "new" ? 0 : 0.5);
  for (const g of groups) {
    if (g.kind === "hint" || g.kind === "resolved" || g.kind === "unconfirmed") continue;
    for (const r of g.rows) {
      const had = worst.get(r.row.device_id);
      if (!had || order(r) < order(had)) worst.set(r.row.device_id, r);
    }
  }
  const span = devices.map((d) => [seconds(d.collect.basic?.started_at), seconds(d.collect.basic?.finished_at)] as const);
  const starts = span.flatMap(([s]) => (s === null ? [] : [s]));
  const ends = span.flatMap(([, e]) => (e === null ? [] : [e]));
  const [first, last] = [Math.min(...starts), Math.max(...ends)];
  // Without times for every device the houses stand evenly, in inventory order.
  const timed = devices.length > 0 && starts.length === devices.length && ends.length === devices.length && last > first;
  return devices
    .map((d, i): House => {
      const item = worst.get(d.device_id) ?? null;
      const [s, e] = span[i];
      const ports = d.interfaces;
      const dark = !d.data_present || UNSEEN.has(d.status);
      return {
        deviceId: d.device_id,
        host: d.hostname ?? d.device_id,
        from: timed ? ((s as number) - first) / (last - first) : i / devices.length,
        to: timed ? ((e as number) - first) / (last - first) : (i + 1) / devices.length,
        height: TALL[d.role ?? ""] ?? 0.42,
        lit: ports?.total && typeof ports.up === "number" ? ports.up / ports.total : null,
        item,
        nights: item?.kind === "new" || item?.kind === "undated" ? 1 : (item?.days ?? 30),
        dark,
        calm: !item && !dark && (d.status === "healthy" || d.status === "info"),
      };
    })
    .sort((x, y) => x.from - y.from);
}

/** 0 = just past new, 1 = a month or more. Steps get shorter as a problem ages. */
export const sunk = (nights: number): number => Math.min(1, Math.max(0, Math.log(Math.max(2, nights) / 2) / Math.log(15)));

export interface Label {
  /** Row of text, 0 = highest. */
  lane: number;
  side: "left" | "right";
}

/** Puts name tags beside points so that no two overlap: right of the point if it fits, else a row lower. */
export function placeLabels(points: { x: number; w: number }[], width: number, lanes: number): (Label | null)[] {
  const used: [number, number][][] = Array.from({ length: lanes }, () => []);
  const free = (lane: number, a: number, b: number) => a >= 0 && b <= width && used[lane].every(([s, e]) => b < s || a > e);
  return points.map(({ x, w }) => {
    for (let lane = 0; lane < lanes; lane += 1) {
      for (const side of ["right", "left"] as const) {
        const [a, b] = side === "right" ? [x - 8, x + 12 + w] : [x - 12 - w, x + 8];
        if (free(lane, a, b)) {
          used[lane].push([a, b]);
          return { lane, side };
        }
      }
    }
    return null;
  });
}
