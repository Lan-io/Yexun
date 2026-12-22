import type { DayRow, DeviceCard, FleetPayload, TimelinePayload } from "../api/types";
import { nightlyChain } from "../lib/chain.ts";
import { shortDate, timeOf } from "../lib/format.ts";
import type { LedgerGroup, LedgerRow } from "../lib/ledger";
import { codeLabel, severityRank } from "../lib/status.ts";

export const WALL_SCENES = [
  { id: "overview", name: "今夜" },
  { id: "fleet", name: "设备全景" },
  { id: "risks", name: "需要处理" },
  { id: "trend", name: "最近 14 夜" },
  { id: "delivery", name: "一夜的工作" },
] as const;

export type WallSceneId = (typeof WALL_SCENES)[number]["id"];

export function parseSceneId(raw: string | null): WallSceneId {
  return WALL_SCENES.some((s) => s.id === raw) ? (raw as WallSceneId) : "overview";
}

const VENDOR_CN: Record<string, string> = {
  huawei: "华为",
  h3c: "新华三",
  dptech: "迪普",
};

const VENDOR_ORDER = ["华为", "新华三", "迪普"];

export function vendorLabel(vendor: string | null | undefined): string {
  if (!vendor) return "—";
  return VENDOR_CN[vendor.trim().toLowerCase()] ?? vendor.trim();
}

function shortLabelOf(d: DeviceCard): string {
  switch ((d.device_type ?? "").trim().toLowerCase()) {
    case "firewall":
      return "防火墙";
    case "loadbalancer":
      return "负载";
    case "wlc":
      return "无线控制器";
    default:
      break;
  }
  switch ((d.role ?? "").trim().toLowerCase()) {
    case "core":
      return "核心";
    case "border":
      return "边界";
    case "aggregation":
      return "汇聚";
    case "access":
      return "接入";
    default:
      return "设备";
  }
}

/** Stable short names per day: type/role label + 2-digit sequence sorted by device_id. */
export function buildShortNameMap(devices: DeviceCard[]): Map<string, string> {
  const groups = new Map<string, DeviceCard[]>();
  for (const d of devices) {
    const label = shortLabelOf(d);
    const list = groups.get(label) ?? [];
    list.push(d);
    groups.set(label, list);
  }
  const map = new Map<string, string>();
  for (const [label, list] of groups) {
    const sorted = [...list].sort((a, b) => a.device_id.localeCompare(b.device_id));
    sorted.forEach((d, idx) => {
      map.set(d.device_id, `${label}${String(idx + 1).padStart(2, "0")}`);
    });
  }
  return map;
}

/** Devices per vendor, in a fixed order; null when they do not add up to the report's own count. */
export function vendorCounts(devices: Pick<DeviceCard, "vendor" | "status">[], inspected: number): [string, number][] | null {
  const by = new Map<string, number>();
  for (const d of devices) {
    if (d.status === "not_run" || d.status === "no_data") continue;
    by.set(vendorLabel(d.vendor), (by.get(vendorLabel(d.vendor)) ?? 0) + 1);
  }
  const all = [...by];
  if (!all.length || all.reduce((n, [, c]) => n + c, 0) !== inspected) return null;
  const rank = (name: string) => (VENDOR_ORDER.includes(name) ? VENDOR_ORDER.indexOf(name) : VENDOR_ORDER.length);
  return all.sort((a, b) => rank(a[0]) - rank(b[0]) || b[1] - a[1]);
}

export function formatHM(stamp: string | null | undefined): string {
  const t = timeOf(stamp);
  return t && t !== "—" ? t.slice(0, 5) : "—";
}

/** Height of one device cell; a cell is ``CELL`` times as wide as it is tall. */
export const CELL = 2.5;
export const cellGap = (h: number) => Math.max(2, Math.round(h * 0.12));

/** The largest cell with which every role, each on lines of its own and at least ``head`` tall, fits into the space. */
export function planCells(counts: number[], width: number, height: number, between: number, head = 0, max = 104, min = 6): number {
  for (let h = max; h > min; h -= 1) {
    const gap = cellGap(h);
    const row = Math.floor((width + gap) / (h * CELL + gap));
    if (row < 1) continue;
    const need = counts.reduce((sum, n) => sum + Math.max(head, Math.ceil(n / row) * (h + gap) - gap), 0) + between * (counts.length - 1);
    if (need <= height) return h;
  }
  return min;
}

export interface Problem {
  key: string;
  s: string;
  label: string;
  rows: LedgerRow[];
  /** Devices, and how many of the rows are new this night. */
  devices: number;
  fresh: number;
  advice: string;
}

/**
 * The open problems by kind, worst first. Ten fan faults are one line with ten names, so the list
 * stays about as long however many devices there are.
 */
export function problems(groups: LedgerGroup[]): Problem[] {
  const by = new Map<string, LedgerRow[]>();
  for (const g of groups) {
    if (g.kind !== "new" && g.kind !== "undated" && g.kind !== "recent" && g.kind !== "long") continue;
    for (const r of g.rows) {
      const key = `${(r.row.severity ?? "").toUpperCase()} ${r.row.code ?? ""}`;
      const had = by.get(key);
      if (had) had.push(r);
      else by.set(key, [r]);
    }
  }
  return [...by.entries()]
    .map(([key, rows]): Problem => {
      const advice = rows[0].row.recommendation ?? "";
      return {
        key,
        s: key.split(" ")[0],
        label: codeLabel(rows[0].row.code),
        rows,
        devices: new Set(rows.map((r) => r.row.device_id)).size,
        fresh: rows.filter((r) => r.kind === "new").length,
        // What follows 涉及 names the ports of one device and would be wrong for the others.
        advice: rows.length > 1 ? advice.split(/\s*涉及/)[0] : advice,
      };
    })
    .sort((a, b) => severityRank(a.s) - severityRank(b.s) || Number(b.fresh > 0) - Number(a.fresh > 0) || b.devices - a.devices || a.key.localeCompare(b.key));
}

export interface TrendNight {
  date: string;
  short: string;
  /** Healthy devices in per cent as the report gives it; null when the night has no report. */
  rate: number | null;
  /** Devices with P0–P2 or not collected. */
  open: number | null;
  current: boolean;
}

export interface Trend {
  nights: TrendNight[];
  now: number | null;
  mean: number | null;
  low: number | null;
  p0: number;
}

export function buildTrend(timeline: Pick<TimelinePayload, "series">, date: string): Trend {
  const series = timeline.series ?? [];
  const nights = series.map((p): TrendNight => {
    const told = Boolean(p.has_analysis);
    return {
      date: p.date,
      short: shortDate(p.date),
      rate: told && typeof p.healthy_rate === "number" ? p.healthy_rate : null,
      open: told && typeof p.inspected === "number" && typeof p.healthy_devices === "number" ? Math.max(0, p.inspected - p.healthy_devices) : null,
      current: p.date === date,
    };
  });
  const rates = nights.flatMap((n) => (n.rate === null ? [] : [n.rate]));
  return {
    nights,
    now: nights.find((n) => n.current)?.rate ?? null,
    mean: rates.length ? Math.round(rates.reduce((a, b) => a + b, 0) / rates.length) : null,
    low: rates.length ? Math.min(...rates) : null,
    p0: series.filter((p) => p.has_analysis && (p.severity?.P0 ?? 0) > 0).length,
  };
}

export interface Shift {
  key: string;
  name: string;
  what: string;
  /** Said beside the bar: the clock and what came of it. */
  when: string;
  result: string;
  done: boolean;
  /** Place on the axis, 0–1; null when the files do not say when it ran. */
  from: number | null;
  to: number | null;
}

const WHAT: Record<string, string> = {
  basic: "版本、CPU、内存、端口、配置",
  standard: "堆叠、电源风扇、温度、告警、时钟",
  report: "按固定规则定级，写出处理建议",
  registry: "更新设备登记表和驾驶舱",
};

/** The jobs of one night on one axis, at the times the files give. */
export function nightShifts(fleet: FleetPayload, dayRow: DayRow | undefined): { shifts: Shift[]; start: string; end: string } {
  const sec = (v: string | null | undefined) => {
    const t = timeOf(v);
    const m = /^(\d\d):(\d\d)(?::(\d\d))?/.exec(t);
    return m ? +m[1] * 3600 + +m[2] * 60 + +(m[3] ?? 0) : null;
  };
  const { basic, standard } = fleet.runs ?? {};
  const said = fleet.analysis?.generated_at;
  const span: Record<string, [number | null, number | null]> = {
    basic: [sec(basic?.started_at), sec(basic?.finished_at)],
    standard: [sec(standard?.started_at), sec(standard?.finished_at)],
    report: [sec(said), sec(said)],
    registry: [null, null],
  };
  const known = Object.values(span).flat().filter((v): v is number => v !== null);
  const [a, z] = known.length ? [Math.min(...known), Math.max(...known)] : [0, 1];
  const at = (v: number | null) => (v === null ? null : z > a ? (v - a) / (z - a) : 0);
  const clock = (v: string | null | undefined) => formatHM(v);
  const shifts = nightlyChain(fleet, dayRow).map((stage): Shift => {
    const run = stage.key === "basic" ? basic : stage.key === "standard" ? standard : null;
    const done = stage.done || (stage.key === "registry" && Boolean(fleet.day.exports?.registration_xlsx));
    return {
      key: stage.key,
      name: stage.name,
      what: WHAT[stage.key],
      when: run?.started_at && run.finished_at ? `${clock(run.started_at)} 到 ${clock(run.finished_at)}` : (stage.actual ?? (/\d/.test(stage.at) ? `计划 ${stage.at}` : stage.at)),
      result: stage.ratio ? `${stage.ratio} 台` : (stage.note ?? (done ? "已生成" : "还没有")),
      done,
      from: at(span[stage.key][0]),
      to: at(span[stage.key][1]),
    };
  });
  const hm = (v: number) => `${String(Math.floor(v / 3600)).padStart(2, "0")}:${String(Math.floor((v % 3600) / 60)).padStart(2, "0")}`;
  return { shifts, start: known.length ? hm(a) : "", end: known.length ? hm(z) : "" };
}
