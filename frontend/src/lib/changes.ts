import type { AnalysisView, DeviceCard, RiskHold, RiskRow } from "../api/types";

/**
 * LAN-220: the overview's 「今日变化」 groups. Pure, display only: severity, health rate and
 * scores stay as the nightly report wrote them.
 *
 * Every count here uses one unit, the risk row (one device + one problem type), P0–P2 only.
 * `trend.counts` is NOT that unit: it counts device + problem + port, so one row with three
 * ports counts three times there. Never mix the two.
 */

/** A continuing risk of this many days or more is 「长期未恢复」. */
export const LONG_DAYS = 14;

export type ChangeKind = "new" | "recent" | "long" | "undated" | "held";

export interface ChangeItem {
  key: string;
  kind: ChangeKind;
  row: RiskRow;
  /** Days the risk has been on the report; null when the report does not say. */
  days: number | null;
  /** Ports that are new today inside a row that is otherwise continuing. */
  addedPorts: number;
  /** The hold on this risk: folded while active, back in its group once expired (LAN-223). */
  hold: RiskHold | null;
}

export interface DayChanges {
  /** False when there is no previous report to compare with: new / resolved are unknown. */
  comparable: boolean;
  items: ChangeItem[];
  groups: Record<ChangeKind, ChangeItem[]>;
  /** Gone since the previous report, confirmed collected and evaluated today (LAN-279). */
  resolved: RiskRow[];
  /** Gone from the report, but collection or evaluation was incomplete: not a recovery. */
  unconfirmed: RiskRow[];
  devices: number;
}

const SEV = ["P0", "P1", "P2"];

const sevRank = (row: RiskRow) => SEV.indexOf((row.severity ?? "").toUpperCase());
const riskKey = (row: RiskRow) => `${row.device_id}::${row.code ?? ""}`;

/** Age step for the four ticks: 1–3, 4–13, 14–30, more than 30 days. */
export function ageStep(days: number): 1 | 2 | 3 | 4 {
  if (days > 30) return 4;
  if (days >= LONG_DAYS) return 3;
  return days >= 4 ? 2 : 1;
}

export function dayChanges(
  analysis: Pick<AnalysisView, "risks" | "trend"> | null | undefined,
  _devices: Pick<DeviceCard, "device_id" | "status">[] = [],
  holds: RiskHold[] = [],
): DayChanges {
  const trend = analysis?.trend;
  const comparable = trend?.available === true;
  const allRows = analysis?.risks ?? [];
  const rows = allRows.filter((r) => sevRank(r) >= 0);

  const longest = new Map<string, number>();
  for (const r of trend?.continuing ?? []) {
    if (typeof r.consecutive_days !== "number") continue;
    longest.set(riskKey(r), Math.max(longest.get(riskKey(r)) ?? 0, r.consecutive_days));
  }
  const newPorts = new Map<string, number>();
  for (const r of trend?.new ?? []) {
    if (r.port) newPorts.set(riskKey(r), (newPorts.get(riskKey(r)) ?? 0) + 1);
  }

  const held = new Map(holds.filter((h) => h.state !== "ended").map((h) => [`${h.device_id}::${h.code}`, h]));

  const items = rows.map((row, i): ChangeItem => {
    const days = row.consecutive_days ?? longest.get(riskKey(row)) ?? null;
    let kind: ChangeKind = "undated";
    if (comparable && row.trend === "new") kind = "new";
    else if (comparable && row.trend === "continuing") kind = days !== null && days >= LONG_DAYS ? "long" : "recent";
    const addedPorts = kind === "recent" || kind === "long" ? (newPorts.get(riskKey(row)) ?? 0) : 0;
    const hold = held.get(riskKey(row)) ?? null;
    // A port that went bad today is a new problem: the row stays in sight for the day.
    if (hold?.state === "active" && addedPorts === 0) kind = "held";
    return { key: `${riskKey(row)}::${i}`, kind, row, days, addedPorts, hold };
  });

  const groups: DayChanges["groups"] = { new: [], recent: [], long: [], undated: [], held: [] };
  for (const item of items) groups[item.kind].push(item);
  for (const list of Object.values(groups)) {
    list.sort(
      (a, b) =>
        sevRank(a.row) - sevRank(b.row) ||
        (b.days ?? 0) - (a.days ?? 0) ||
        a.row.device_id.localeCompare(b.row.device_id),
    );
  }

  // One entry per device + problem. Still on today's report (other ports, or any severity)
  // means the problem is not over. Resolved vs unconfirmed comes directly from analysis.trend
  // (normalized on the server for legacy reports, LAN-279); the frontend never re-judges it.
  const seen = new Set(allRows.map(riskKey));
  const resolved: RiskRow[] = [];
  const unconfirmed: RiskRow[] = [];
  for (const row of comparable ? (trend?.resolved ?? []) : []) {
    if (sevRank(row) < 0 || seen.has(riskKey(row))) continue;
    seen.add(riskKey(row));
    resolved.push(row);
  }
  for (const row of comparable ? (trend?.unconfirmed ?? []) : []) {
    if (sevRank(row) < 0 || seen.has(riskKey(row))) continue;
    seen.add(riskKey(row));
    unconfirmed.push(row);
  }

  return {
    comparable,
    items: [...groups.new, ...groups.undated, ...groups.recent, ...groups.long, ...groups.held],
    groups,
    resolved,
    unconfirmed,
    devices: new Set(rows.map((r) => r.device_id)).size,
  };
}

/** LAN-224: the risk row a device name leads to: the first one on the page, held rows last. */
export function firstRowOf(changes: DayChanges, hints: ChangeItem[], id: string): ChangeItem | null {
  const g = changes.groups;
  const shown = changes.items.length ? [...g.new, ...g.undated, ...g.recent, ...g.long, ...g.held] : hints;
  return shown.find((i) => i.row.device_id === id) ?? null;
}

/**
 * LAN-227: hostnames cut to fit a small card. Site names share a long start and differ at the
 * end, so whole leading parts go first ("…S5720-28-3"), and only while no other name in the
 * list ends the same way. The full name stays in the tooltip and the accessible name.
 */
export function shortHosts(names: string[], max = 18): Map<string, string> {
  const all = [...new Set(names)];
  const out = new Map<string, string>();
  for (const name of all) {
    let short = name;
    while (short.length > max) {
      const cut = short.indexOf("-");
      const rest = short.slice(cut + 1);
      if (cut < 0 || !rest.includes("-")) break;
      if (all.some((other) => other !== name && (other === rest || other.endsWith(`-${rest}`)))) break;
      short = rest;
    }
    out.set(name, short === name ? name : `…${short}`);
  }
  return out;
}
