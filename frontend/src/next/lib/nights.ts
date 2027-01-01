/**
 * LAN-243: what each column of a 30-night band means (docs/cockpit-content.md「30 夜」). Pure.
 * A night that was not judged is never drawn as normal: the API answers "healthy" for a collected
 * night without a report, because it only knows that the collection worked.
 */
import type { MatrixCell, RiskNight, TimelinePayload } from "../../api/types";
import { monthDay } from "./dates.ts";

export type Night =
  | "p0"
  | "p1"
  | "p2"
  | "p3"
  | "failed"
  | "failed-p0"
  | "unrated"
  | "no-report"
  | "absent"
  | "ok";

export const NIGHT_TEXT: Record<Night, string> = {
  p0: "P0",
  p1: "P1",
  p2: "P2",
  p3: "P3",
  failed: "采集失败",
  "failed-p0": "采集失败，P0",
  unrated: "未评估",
  "no-report": "没有简报",
  absent: "没有数据",
  ok: "正常",
};

/** On the band of one risk a quiet night says nothing about the rest of the device. */
export const nightText = (night: Night, single = false): string => (single && night === "ok" ? "没有这条风险" : NIGHT_TEXT[night]);

const LEVEL: Record<string, Night> = { P0: "p0", P1: "p1", P2: "p2", P3: "p3" };

function hasRecord(cell: MatrixCell | undefined): cell is MatrixCell {
  return cell !== undefined && cell.status !== "no_data" && cell.status !== "not_run";
}

/**
 * Devices of today's inventory that were not collected yet on the last of these nights, nor ever before: they are
 * not missed there. One that was collected long ago is (``seen_before``). The history page counts the same way.
 * None while nobody was collected at all.
 */
export function newcomers(timeline: Pick<TimelinePayload, "matrix"> | null): ReadonlySet<string> {
  const devices = timeline?.matrix.devices ?? [];
  const fresh = devices.filter((device) => device.seen_before === false && !device.cells.some(hasRecord));
  return new Set(fresh.length < devices.length ? fresh.map((device) => device.device_id) : []);
}

/** One device, one night with a record of it. */
function judged(cell: MatrixCell, hasReport: boolean): Night {
  if (cell.status === "collect_failed") return hasReport && cell.risk_level === "P0" ? "failed-p0" : "failed";
  if (!hasReport) return "no-report";
  const level = LEVEL[cell.risk_level ?? ""];
  if (level) return level;
  if (cell.status === "critical") return "p0";
  if (cell.status === "info") return "p3";
  return cell.status === "healthy" && !cell.parse_warning ? "ok" : "unrated";
}

export interface NightInfo {
  date: string;
  has_analysis: boolean;
  data_present: boolean;
}

/**
 * One device's band. ``cells`` and ``series`` are matched by date. Nights before the device first
 * shows up stay blank: it was not managed yet. ``firstDay`` is the first day the cockpit has data
 * for; a later night on which nothing ran at all has no report, also when the band starts with it.
 */
export function deviceNights(cells: readonly MatrixCell[], series: readonly NightInfo[], firstDay: string | null): Night[] {
  const byDate = new Map(cells.map((cell) => [cell.date, cell]));
  const first = series.findIndex((night) => hasRecord(byDate.get(night.date)));
  return series.map((night, i) => {
    const cell = byDate.get(night.date);
    if (hasRecord(cell)) return judged(cell, night.has_analysis);
    if (!night.has_analysis && !night.data_present) {
      return firstDay !== null && night.date >= firstDay ? "no-report" : "absent";
    }
    if (i !== series.length - 1 && (first < 0 || i < first)) return "absent";
    return night.has_analysis ? "unrated" : "no-report";
  });
}

export interface DeviceBand {
  device_id: string;
  hostname: string;
  nights: Night[];
}

export function bandsOf(timeline: TimelinePayload, firstDay: string | null): DeviceBand[] {
  return timeline.matrix.devices.map((device) => ({
    device_id: device.device_id,
    hostname: device.hostname ?? device.device_id,
    nights: deviceNights(device.cells, timeline.series, firstDay),
  }));
}

/**
 * The band of one risk (LAN-245). A night on which the device was not collected follows the band of
 * the device itself: failed, not yet managed, or not judged; never 「没有这条风险」.
 * The report has one row per device and code. A night on which the row was about other ports than
 * on the last night is not a night of this problem, and the report calls the last one 新增.
 */
export function riskBand(nights: readonly RiskNight[], device: readonly Night[], code: string): Night[] {
  const now = nights[nights.length - 1]?.ports ?? [];
  return nights.map(({ state, severity, ports }, i) => {
    if (state === "no_report") return device[i] === "absent" ? "absent" : "no-report";
    if (state === "absent" || (now.length && ports.length && !ports.some((port) => now.includes(port)))) return "ok";
    if (state === "not_collected") return device[i] === "failed" || device[i] === "failed-p0" ? "failed" : device[i] === "absent" ? "absent" : "unrated";
    if (state === "not_evaluated") return "unrated";
    if (code === "collect_fail") return severity === "P0" ? "failed-p0" : "failed";
    return LEVEL[severity ?? ""] ?? "unrated";
  });
}

/** Tooltip title for one night column; omits the date prefix when absent (no literal ``undefined``). */
export function nightTitle(day: string | null | undefined, night: Night, single = false): string {
  const label = monthDay(day);
  const text = nightText(night, single);
  return label ? `${label} ${text}` : text;
}

/** The text a screen reader gets instead of the columns. ``when`` is 「昨夜」 or a date. */
export function bandText(nights: readonly Night[], when: string, held = false, single = false): string {
  const last = nights[nights.length - 1];
  if (!last) return "没有数据";
  return `近 ${nights.length} 夜，${when}${nightText(last, single)}${held ? "，已挂起" : ""}`;
}
