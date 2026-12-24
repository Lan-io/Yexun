/** LAN-247: the figures of the history page, night by night. Pure; every number is the report's own. */
import type { DayRow, MatrixCell, TimelinePayload, TimelinePoint } from "../../api/types";
import { monthDay } from "./dates.ts";
import { rank, type FleetRow } from "./overview.ts";

export interface HistoryNight {
  date: string;
  /** Older than the first night the cockpit has anything of. */
  before: boolean;
  hasReport: boolean;
  rate: number | null;
  /** Devices with a P0–P2 risk. */
  risky: number | null;
  /** The same devices by their worst level: P0, P1, P2. */
  levels: [number, number, number] | null;
  collected: { ok: number; total: number } | null;
  /** Both rounds together. */
  seconds: number | null;
  point: TimelinePoint;
}

const collectedCell = (cell: MatrixCell | undefined): boolean =>
  cell !== undefined && cell.status !== "no_data" && cell.status !== "not_run";

/**
 * Devices collected on one night out of those that should have been. A device counts from its first
 * night on, also when that was before these nights; one that is no longer in the inventory counts only on nights it has a record of.
 */
function collection(devices: { cells: Map<string, MatrixCell>; first: string; listed: boolean }[], date: string) {
  let ok = 0;
  let total = 0;
  for (const { cells, first, listed } of devices) {
    const cell = cells.get(date);
    const has = collectedCell(cell);
    if (!has && (!listed || date < first)) continue;
    total += 1;
    if (has && cell?.status !== "collect_failed") ok += 1;
  }
  return { ok, total };
}

function both(...values: (number | null | undefined)[]): number | null {
  const known = values.filter((value): value is number => typeof value === "number");
  return known.length ? known.reduce((sum, value) => sum + value, 0) : null;
}

export interface HistoryInput {
  timeline: TimelinePayload;
  firstDay: string | null;
  /** Devices of the inventory that are collected. */
  listed: ReadonlySet<string>;
  /** Length of the two rounds of the night on screen, from its own run files: known without a report too. */
  shownSeconds: number | null;
}

export function historyNights({ timeline, firstDay, listed, shownSeconds }: HistoryInput): HistoryNight[] {
  const devices = timeline.matrix.devices.map((device) => ({
    cells: new Map(device.cells.map((cell) => [cell.date, cell])),
    first: device.seen_before ? "" : (device.cells.find(collectedCell)?.date ?? "9999"),
    listed: listed.has(device.device_id),
  }));
  return timeline.series.map((point) => {
    const { date } = point;
    const hasReport = point.has_analysis;
    const healthy = point.healthy_devices;
    const risky = hasReport && typeof healthy === "number" && typeof point.inspected === "number" ? point.inspected - healthy : null;
    let levels: HistoryNight["levels"] = null;
    if (risky !== null) {
      const count = (level: string) => devices.filter(({ cells }) => cells.get(date)?.risk_level === level).length;
      const p0 = Math.min(count("P0"), risky);
      const p1 = Math.min(count("P1"), risky - p0);
      levels = [p0, p1, risky - p0 - p1];
    }
    return {
      date,
      before: firstDay === null || date < firstDay,
      hasReport,
      rate: hasReport ? (point.healthy_rate ?? null) : null,
      risky,
      levels,
      collected: point.data_present || hasReport ? collection(devices, date) : null,
      seconds: both(point.runs?.basic?.duration_s, point.runs?.standard?.duration_s) ?? (date === timeline.end ? shownSeconds : null),
      point,
    };
  });
}

/** Devices whose P0–P2 risks are all on hold, by their worst one: P0, P1, P2. Only known for the latest night. */
export function heldLevels(rows: readonly Pick<FleetRow, "level" | "lines">[]): [number, number, number] {
  const found: [number, number, number] = [0, 0, 0];
  for (const { level, lines } of rows) {
    const worst = Math.min(...lines.filter((line) => line.held).map((line) => rank(line.level)));
    if (rank(level) > 2 && worst <= 2) found[worst] += 1;
  }
  return found;
}

/** 「11月24日至12月23日，1 夜没有简报」. */
export function periodText(nights: readonly HistoryNight[]): string {
  if (!nights.length) return "";
  const span = `${monthDay(nights[0].date)}至${monthDay(nights[nights.length - 1].date)}`;
  const known = nights.filter((night) => !night.before);
  const without = known.filter((night) => !night.hasReport).length;
  const start = known.length < nights.length && known.length ? `，${monthDay(known[0].date)}起有数据` : "";
  return `${span}${start}${without ? `，${without} 夜没有简报` : ""}`;
}

/** Foot of the scale for the healthy rate: 50 %, or 0 when a night was below that. */
export const rateFloor = (nights: readonly HistoryNight[]): number => (nights.some((night) => night.rate !== null && night.rate < 50) ? 0 : 50);

export interface NightFiles {
  report: boolean;
  /** The register: there, not there, or kept back in a demo. */
  register: "yes" | "no" | "withheld";
}

export function filesOf(day: DayRow | undefined): NightFiles {
  if (day?.withheld_exports?.includes("registration.xlsx")) return { report: day.has_daily_inspection_html, register: "withheld" };
  return { report: day?.has_daily_inspection_html ?? false, register: day?.has_registration_xlsx ? "yes" : "no" };
}

/** Nights of the table below the figures, newest first. */
export const recordsOf = (nights: readonly HistoryNight[]): HistoryNight[] => nights.filter((night) => !night.before).reverse();

export interface Extra {
  name: string;
  value: (point: TimelinePoint) => number | null | undefined;
}

/**
 * What the reports count beyond the four figures. Their count of recoveries is left out: it takes a value
 * that was not read for a recovery, which the other pages call 「未确认」 (LAN-246).
 */
export const EXTRA: Extra[] = [
  { name: "P0–P3 风险条目", value: (p) => p.risk_rows },
  { name: "其中 P3", value: (p) => p.severity?.P3 },
  { name: "较前日新增", value: (p) => p.new_risks },
  { name: "有告警的设备", value: (p) => p.counts?.alarm_devices },
  { name: "解析待确认的设备", value: (p) => p.counts?.parse_warning_devices },
  { name: "配置有变化的设备", value: (p) => p.counts?.backup_changed },
  { name: "备份缺失的设备", value: (p) => p.counts?.backup_missing },
  { name: "NTP 未同步的设备", value: (p) => p.counts?.ntp_unsync },
];
