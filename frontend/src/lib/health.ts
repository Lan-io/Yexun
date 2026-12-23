import type { DeviceCard, DisplayStatus, RiskRow, TimelinePoint } from "../api/types";
import { shiftDate } from "./format";
import { asStatus, roleLabel } from "./status";

/** LAN-221: the overview's device cells and 30-day calendar. Pure, display only. */

export interface HealthCell {
  card: DeviceCard;
  /** Worst P0–P2 on the day's report, else null (the device counts as healthy). */
  severity: "P0" | "P1" | "P2" | null;
  status: DisplayStatus;
  /** Every P0–P2 risk of the device is on hold (LAN-223). */
  held: boolean;
}

export interface HealthGroup {
  key: string;
  label: string;
  cells: HealthCell[];
}

const SEVERITIES = ["P0", "P1", "P2"] as const;
const GROUPS: { key: string; label: string; roles: string[] }[] = [
  { key: "core", label: "核心·汇聚", roles: ["core", "aggregation"] },
  { key: "border", label: "边界", roles: ["border"] },
  { key: "access", label: "接入", roles: ["access"] },
  { key: "management", label: "管理", roles: ["management"] },
];

/** Worst first; used by the cells and their legend. */
export const cellRank = (c: HealthCell) => (c.severity ? SEVERITIES.indexOf(c.severity) : c.status === "healthy" ? 9 : 5);

/** One cell per device, grouped by role, worst first. No device is ever left out. */
export function healthGroups(devices: DeviceCard[], risks: RiskRow[] = [], heldRows: RiskRow[] = []): HealthGroup[] {
  const onHold = new Set(heldRows);
  const open = new Set(risks.filter((r) => r.severity !== "P3" && !onHold.has(r)).map((r) => r.device_id));
  const worst = new Map<string, number>();
  for (const r of risks) {
    const rank = (SEVERITIES as readonly string[]).indexOf((r.severity ?? "").toUpperCase());
    if (rank >= 0) worst.set(r.device_id, Math.min(rank, worst.get(r.device_id) ?? 9));
  }
  const groups = new Map<string, HealthGroup>();
  for (const g of GROUPS) groups.set(g.key, { key: g.key, label: g.label, cells: [] });
  for (const card of devices) {
    const role = card.role ?? "";
    const key = GROUPS.find((g) => g.roles.includes(role))?.key ?? `role:${role}`;
    if (!groups.has(key)) groups.set(key, { key, label: role ? roleLabel(role) : "其他", cells: [] });
    const rank = worst.get(card.device_id);
    groups.get(key)?.cells.push({
      card,
      severity: rank === undefined ? null : SEVERITIES[rank],
      status: asStatus(card.status),
      held: rank !== undefined && !open.has(card.device_id),
    });
  }
  return [...groups.values()]
    .filter((g) => g.cells.length > 0)
    .map((g) => ({
      ...g,
      cells: g.cells.sort((a, b) => cellRank(a) - cellRank(b) || a.card.device_id.localeCompare(b.card.device_id)),
    }));
}

/** Calendar colour step: 1 = quiet (90% and up) … 5 = furthest off. */
export type RateStep = 1 | 2 | 3 | 4 | 5;

export const RATE_STEPS: { step: RateStep; label: string }[] = [
  { step: 1, label: "≥90%" },
  { step: 2, label: "75–89%" },
  { step: 3, label: "65–74%" },
  { step: 4, label: "55–64%" },
  { step: 5, label: "<55%" },
];

export function rateStep(rate: number): RateStep {
  if (rate >= 90) return 1;
  if (rate >= 75) return 2;
  if (rate >= 65) return 3;
  return rate >= 55 ? 4 : 5;
}

export interface CalendarDay {
  date: string;
  day: number;
  rate: number | null;
  step: RateStep | null;
  /** False when the day has neither collected data nor a report: nothing to open. */
  selectable: boolean;
}

export interface HealthCalendar {
  /** Empty cells before the first day; the week starts on Monday. */
  lead: number;
  days: CalendarDay[];
  min: number | null;
  avg: number | null;
}

/** The last 30 calendar days up to the newest point. A day missing from the series stays visible. */
export function healthCalendar(series: TimelinePoint[], span = 30): HealthCalendar {
  if (!series.length) return { lead: 0, days: [], min: null, avg: null };
  const byDate = new Map(series.map((s) => [s.date, s]));
  const sorted = [...byDate.keys()].sort();
  const last = sorted[sorted.length - 1];
  const days: CalendarDay[] = [];
  for (let i = span - 1; i >= 0; i -= 1) {
    const date = shiftDate(last, -i);
    if (date < sorted[0]) continue;
    const point = byDate.get(date);
    const rate = typeof point?.healthy_rate === "number" ? point.healthy_rate : null;
    days.push({
      date,
      day: Number(date.slice(8)),
      rate,
      step: rate === null ? null : rateStep(rate),
      selectable: Boolean(point && (point.data_present || point.reports_present)),
    });
  }
  const rates = days.map((d) => d.rate).filter((v): v is number => v !== null);
  return {
    lead: (new Date(`${days[0].date}T00:00:00`).getDay() + 6) % 7,
    days,
    min: rates.length ? Math.min(...rates) : null,
    avg: rates.length ? Math.round(rates.reduce((a, b) => a + b, 0) / rates.length) : null,
  };
}
