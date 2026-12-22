import type { DeviceCard, MatrixCell } from "../api/types";
import { interfaceErrorSum } from "./fleet.ts";

/** What stands in the first column: the worst severity of the report, else why there is none. */
export type Mark = "P0" | "P1" | "P2" | "P3" | "没采到" | "待确认" | "未运行" | "无数据" | "未判定" | "正常";

export const MARKS: Mark[] = ["P0", "P1", "P2", "P3", "没采到", "待确认", "未运行", "无数据", "未判定", "正常"];

const WORD: Record<string, Mark> = {
  collect_failed: "没采到",
  parse_warning: "待确认",
  not_run: "未运行",
  no_data: "无数据",
  healthy: "正常",
};

/** ``judged`` is false on a night without a report: only the report may call a device well or not. */
export function markOf(d: Pick<DeviceCard, "risk_level" | "status">, judged = true): Mark {
  const sev = (d.risk_level ?? "").toUpperCase();
  const known = sev === "P0" || sev === "P1" || sev === "P2" || sev === "P3";
  if (judged) return known ? sev : (WORD[d.status] ?? "无数据");
  return known || d.status === "healthy" ? "未判定" : (WORD[d.status] ?? "无数据");
}

export type SortKey = "mark" | "host" | "cpu" | "memory" | "temp" | "ports" | "errors" | "score";

const VALUE: Record<SortKey, (d: DeviceCard, judged?: boolean) => number | string | null | undefined> = {
  mark: (d, judged) => MARKS.indexOf(markOf(d, judged)),
  host: (d) => d.hostname ?? d.device_id,
  cpu: (d) => d.cpu,
  memory: (d) => d.memory,
  temp: (d) => d.temperature?.max_c,
  ports: (d) => d.interfaces?.up,
  errors: (d) => interfaceErrorSum(d.interfaces),
  score: (d) => d.device_score,
};

/** Unknown values always go last, whichever way the column is sorted. */
export function sortDevices(rows: DeviceCard[], key: SortKey, dir: 1 | -1, judged = true): DeviceCard[] {
  const get = VALUE[key];
  return [...rows].sort((a, b) => {
    const [x, y] = [get(a, judged), get(b, judged)];
    if (x === y) return a.device_id.localeCompare(b.device_id);
    if (x === null || x === undefined) return 1;
    if (y === null || y === undefined) return -1;
    return (x < y ? -1 : 1) * dir;
  });
}

export interface DeviceFilter {
  q: string;
  mark: string;
  role: string;
  vendor: string;
}

export function filterDevices(rows: DeviceCard[], f: DeviceFilter, judged = true): DeviceCard[] {
  const needle = f.q.trim().toLowerCase();
  return rows.filter((d) => {
    if (f.mark && markOf(d, judged) !== f.mark) return false;
    if (f.role && d.role !== f.role) return false;
    if (f.vendor && d.vendor !== f.vendor) return false;
    return (
      !needle ||
      [d.device_id, d.hostname, d.management_ip, d.vendor, d.model, d.model_full, d.software_version, ...d.risk_codes]
        .filter(Boolean)
        .join(" ")
        .toLowerCase()
        .includes(needle)
    );
  });
}

/** The highest readings of the fleet. Zero error counters are not a ranking. */
export function topDevices(devices: DeviceCard[], key: "cpu" | "memory" | "temp" | "errors", n = 3): { card: DeviceCard; value: number }[] {
  return sortDevices(devices, key, -1)
    .map((card) => ({ card, value: VALUE[key](card) }))
    .filter((r): r is { card: DeviceCard; value: number } => typeof r.value === "number" && (key !== "errors" || r.value > 0))
    .slice(0, n);
}

export interface NightCell {
  i: number;
  /** P0–P3, "gap" = not collected or no report, "odd" = something the report could not judge. */
  k: "P0" | "P1" | "P2" | "P3" | "gap" | "odd";
}

/**
 * One device over the last nights: nothing is drawn for a night without a finding. ``judged`` holds
 * the nights that have a report; without one a quiet night is a gap, not a good night.
 */
export function deviceNights(axis: string[], cells: MatrixCell[] = [], judged?: ReadonlySet<string>): NightCell[] {
  const byDate = new Map(cells.map((c) => [c.date, c]));
  return axis.flatMap((date, i): NightCell[] => {
    const c = byDate.get(date);
    if (!c || c.status === "no_data" || c.status === "not_run") return [{ i, k: "gap" }];
    const known = !judged || judged.has(date);
    const sev = (c.risk_level ?? "").toUpperCase();
    if (known && (sev === "P0" || sev === "P1" || sev === "P2" || sev === "P3")) return [{ i, k: sev }];
    if (c.status === "collect_failed" || c.status === "parse_warning") return [{ i, k: "odd" }];
    return known ? [] : [{ i, k: "gap" }];
  });
}
