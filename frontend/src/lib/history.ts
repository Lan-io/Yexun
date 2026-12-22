import type { MatrixCell, TimelinePoint } from "../api/types";
import { deviceNights, type NightCell } from "./devices.ts";
import { nightAxis } from "./nights.ts";

/** The window stays where it is while a night inside it is picked; only an older night moves it. */
export function windowEnd(date: string, latest: string | null, span: number): string {
  return latest && latest > date && nightAxis(latest, span).includes(date) ? latest : date;
}

export interface HistoryRow {
  id: string;
  host: string;
  marks: NightCell[];
  /** Nights with a P0–P2 problem. */
  bad: number;
}

/** Devices with the most troubled nights first; quiet ones keep the inventory's order. */
export function historyRows(axis: string[], devices: { device_id: string; hostname?: string; cells: MatrixCell[] }[], judged?: ReadonlySet<string>): HistoryRow[] {
  return devices
    .map((d) => {
      const marks = deviceNights(axis, d.cells, judged);
      return { id: d.device_id, host: d.hostname ?? d.device_id, marks, bad: marks.filter((m) => m.k === "P0" || m.k === "P1" || m.k === "P2").length };
    })
    .sort((a, b) => b.bad - a.bad || a.id.localeCompare(b.id));
}

export interface HistorySums {
  reports: number;
  gaps: number;
  average: number | null;
  low: TimelinePoint | null;
  high: TimelinePoint | null;
  fresh: number;
  resolved: number;
  failed: number;
}

export function historySums(points: (TimelinePoint | undefined)[]): HistorySums {
  const seen = points.filter((p): p is TimelinePoint => Boolean(p?.has_analysis));
  const rated = seen.filter((p) => typeof p.healthy_rate === "number");
  const rate = (p: TimelinePoint) => p.healthy_rate as number;
  const add = (pick: (p: TimelinePoint) => number | null | undefined) => seen.reduce((a, p) => a + (pick(p) ?? 0), 0);
  return {
    reports: seen.length,
    gaps: points.filter((p) => !p?.data_present).length,
    average: rated.length ? Math.round(rated.reduce((a, p) => a + rate(p), 0) / rated.length) : null,
    low: rated.length ? rated.reduce((a, p) => (rate(p) <= rate(a) ? p : a)) : null,
    high: rated.length ? rated.reduce((a, p) => (rate(p) > rate(a) ? p : a)) : null,
    fresh: add((p) => p.trend_counts?.new),
    resolved: add((p) => p.trend_counts?.resolved),
    failed: add((p) => p.counts?.fail_devices),
  };
}
