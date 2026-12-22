import type { MatrixCell, TimelinePoint } from "../api/types";
import type { ChangeKind } from "./changes";
import { shiftDate } from "./format.ts";

/**
 * 「夜痕」: one risk drawn over the last 30 nights. Pure, display only.
 * A night is a calendar day; the axis always ends on the selected day.
 */
export const NIGHTS = 30;

export type RowKind = ChangeKind | "hint" | "resolved" | "unconfirmed";

/**
 * run   this risk was on that night's report
 * now   this risk on the selected night
 * last  a recovered risk, on the night before
 * other the same device had a P0–P2 risk or was not reachable that night, maybe another one
 * gap   the device was not collected that night: unknown, never healthy
 */
export type MarkKind = "run" | "now" | "last" | "other" | "gap";

export interface NightMark {
  i: number;
  kind: MarkKind;
}

export function nightAxis(end: string, span = NIGHTS): string[] {
  return Array.from({ length: span }, (_, i) => shiftDate(end, i - span + 1));
}

const TROUBLE = new Set(["critical", "warning", "collect_failed"]);
const UNKNOWN = new Set(["no_data", "not_run"]);

/** The report counts nights day by day (day_trends.previous_date), so a run is calendar nights. */
export function runLength(kind: RowKind, days: number | null): number {
  if (kind === "resolved" || kind === "unconfirmed") return 0;
  return Math.max(1, days ?? 1);
}

export function nightMarks(axis: string[], kind: RowKind, days: number | null, cells: MatrixCell[] = []): NightMark[] {
  const last = axis.length - 1;
  const run = runLength(kind, days);
  const byDate = new Map(cells.map((c) => [c.date, c.status]));
  const marks: NightMark[] = [];
  axis.forEach((date, i) => {
    if (run > 0 && i > last - run) marks.push({ i, kind: i === last ? "now" : "run" });
    else if (run === 0 && i === last - 1) marks.push({ i, kind: "last" });
    else if (cells.length > 0) {
      const status = byDate.get(date);
      if (status === undefined || UNKNOWN.has(status)) marks.push({ i, kind: "gap" });
      else if (TROUBLE.has(status)) marks.push({ i, kind: "other" });
    }
  });
  return marks;
}

export interface HealthNight {
  date: string;
  /** Healthy share, 0–1; null when the night has no report. */
  share: number | null;
  healthy: number | null;
  inspected: number | null;
  /** False when there is nothing to open for that night. */
  selectable: boolean;
}

export function healthNights(axis: string[], series: TimelinePoint[]): HealthNight[] {
  const byDate = new Map(series.map((s) => [s.date, s]));
  return axis.map((date) => {
    const p = byDate.get(date);
    const healthy = p?.healthy_devices ?? null;
    const inspected = p?.inspected ?? null;
    return {
      date,
      healthy,
      inspected,
      share: healthy !== null && inspected ? healthy / inspected : null,
      selectable: Boolean(p && (p.data_present || p.reports_present)),
    };
  });
}

/** Date labels every seven nights, counted back from the selected one. */
export function axisTicks(axis: string[]): { i: number; label: string }[] {
  const ticks: { i: number; label: string }[] = [];
  for (let i = axis.length - 1; i >= 0; i -= 7) ticks.unshift({ i, label: axis[i].slice(5) });
  return ticks;
}
