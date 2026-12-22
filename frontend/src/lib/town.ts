import type { DeviceCard } from "../api/types";
import type { LedgerGroup, LedgerRow } from "./ledger";
import { codeLabel, roleLabel } from "./status.ts";

/** One device as one storey. */
export interface Storey {
  id: string;
  host: string;
  /** dark = not collected; unsure = collected, but nothing says it is well. */
  state: "calm" | "trouble" | "held" | "dark" | "unsure";
  /** Severity of the problem shown, "" when there is none. */
  s: string;
  /** The problem was there the night before too. */
  old: boolean;
  /** Share of windows that are lit in a calm storey, 0–1. */
  lit: number;
  item: LedgerRow | null;
}

export interface District {
  key: string;
  label: string;
  /** Said after the name in place of the number of devices. */
  tail?: string;
  storeys: Storey[];
}

const UNSEEN = new Set(["collect_failed", "not_run", "no_data"]);
const RANK: Record<string, number> = { P0: 0, P1: 1, P2: 2 };
const severity = (r: LedgerRow) => r.row.severity?.toUpperCase() ?? "";

/** Every device with its worst open problem. Without a report nothing may look well. */
export function storeys(devices: DeviceCard[], groups: LedgerGroup[], judged = true): Storey[] {
  const worst = new Map<string, LedgerRow>();
  const order = (r: LedgerRow) => (r.kind === "held" ? 10 : 0) + (RANK[severity(r)] ?? 5) + (r.kind === "new" ? 0 : 0.5);
  for (const g of groups) {
    if (g.kind === "hint" || g.kind === "resolved" || g.kind === "unconfirmed") continue;
    for (const r of g.rows) {
      const had = worst.get(r.row.device_id);
      if (!had || order(r) < order(had)) worst.set(r.row.device_id, r);
    }
  }
  return devices.map((d): Storey => {
    const item = worst.get(d.device_id) ?? null;
    const unseen = !d.data_present || UNSEEN.has(d.status);
    const well = judged && (d.status === "healthy" || d.status === "info");
    return {
      id: d.device_id,
      host: d.hostname ?? d.device_id,
      state: unseen ? "dark" : item ? (item.kind === "held" ? "held" : "trouble") : well ? "calm" : "unsure",
      s: item ? severity(item) : "",
      old: item !== null && item.kind !== "new" && item.kind !== "undated",
      lit: 1,
      item,
    };
  });
}

/** Splits devices by ``key`` in the order ``rank`` gives; a device keeps its place from night to night. */
export function districts(devices: DeviceCard[], list: Storey[], key: (d: DeviceCard) => string, label: (key: string) => string, rank: (key: string) => number = () => 0): District[] {
  const by = new Map<string, Storey[]>();
  devices.forEach((d, i) => {
    const k = key(d);
    const had = by.get(k);
    if (had) had.push(list[i]);
    else by.set(k, [list[i]]);
  });
  return [...by.entries()]
    .sort((a, b) => rank(a[0]) - rank(b[0]) || a[0].localeCompare(b[0]))
    .map(([k, all]) => ({ key: k, label: label(k), storeys: all.sort((a, b) => a.id.localeCompare(b.id, undefined, { numeric: true })) }));
}

const ROLES = ["core", "border", "aggregation", "access", "management"];
export const roleRank = (role: string): number => (ROLES.includes(role) ? ROLES.indexOf(role) : ROLES.length);

/** Where it happened: by site, or by role when the inventory names only one. */
export function bySite(devices: DeviceCard[], list: Storey[]): District[] {
  const sites = new Set(devices.map((d) => d.site ?? ""));
  return sites.size > 1 ? districts(devices, list, (d) => d.site ?? "", (k) => k || "未分站点") : districts(devices, list, (d) => d.role ?? "", roleLabel, roleRank);
}

/** What the name tag of a storey says after the name. */
export function storeyNote(s: Storey): string {
  if (s.item) return `${codeLabel(s.item.row.code)}${s.state === "held" ? "，已挂起" : ""}`;
  return s.state === "dark" ? "没采到" : s.state === "unsure" ? "没有结论" : "正常";
}

/** The names without the start they all share: SITE-A, SITE-B become A, B. */
export function shortNames(names: string[]): string[] {
  if (names.length < 2) return names;
  let n = 0;
  while (names.every((s) => s[n] !== undefined && s[n] === names[0][n])) n += 1;
  const cut = Math.max(...["-", "_", " ", "."].map((c) => names[0].slice(0, n).lastIndexOf(c))) + 1;
  return cut > 0 && names.every((s) => s.length > cut) ? names.map((s) => s.slice(cut)) : names;
}

export interface Tower {
  x: number;
  /** First storey in the district's list, counted from the ground, and how many there are. */
  from: number;
  n: number;
}

export interface Lot {
  x: number;
  w: number;
  towers: Tower[];
  /** The name fits under it. */
  named: boolean;
}

export interface Plan {
  /** Height of a storey and width of a tower in pixels. */
  storey: number;
  tower: number;
  lots: Lot[];
}

/** Roof lines of a street: no two neighbours are equally tall. */
const ROOFS = [1, 0.68, 0.88, 0.58, 0.8, 0.96, 0.64];
const MIN = 3;

function towers(n: number, rows: number): number[] {
  const out: number[] = [];
  for (let left = n, i = 0; left > 0; i += 1) {
    const take = Math.min(left, Math.max(1, Math.round(rows * ROOFS[i % ROOFS.length])));
    out.push(take);
    left -= take;
  }
  return out;
}

/**
 * Lays the town out in ``width`` × ``height`` pixels. The storeys are as large as the space
 * allows: a few devices are seen from close by, hundreds from far away. ``labels`` are the widths
 * of the names under the districts.
 */
export function planTown(counts: number[], labels: number[], width: number, height: number): Plan {
  const gap = Math.max(12, Math.min(36, width * 0.035));
  const between = (h: number) => Math.max(1, Math.round(h * 0.25));
  const wide = (n: number, h: number, w: number) => n * w + (n - 1) * between(h);
  const narrow = (h: number) => Math.max(5, Math.ceil(h * 2.4));
  const cut = (h: number) => counts.map((n) => towers(n, Math.floor(height / h)));
  /** Width of the whole street; ``named`` keeps room for every name. */
  const need = (h: number, w: number, named: boolean) =>
    gap * (counts.length - 1) + cut(h).reduce((sum, t, i) => sum + Math.max(named ? labels[i] : 0, wide(t.length, h, w)), 0);
  // Names give way before the towers do.
  const room = need(MIN, narrow(MIN), true) <= width;
  let h = Math.max(MIN, Math.round(height * 0.16));
  while (h > MIN && need(h, narrow(h), room) > width) h -= 1;
  let w = h * 5;
  while (w > 1 && need(h, w, room) > width) w -= 1;
  const spare = counts.length > 1 ? Math.max(0, Math.min(gap, (width - need(h, w, room)) / (counts.length - 1))) : 0;
  let x = 0;
  const lots = cut(h).map((list, i): Lot => {
    const own = wide(list.length, h, w);
    let from = 0;
    const lot: Lot = {
      x,
      w: Math.max(room ? labels[i] : 0, own),
      named: room || labels[i] <= own + gap - 6,
      towers: list.map((n, k) => {
        const t = { x: x + k * (w + between(h)), from, n };
        from += n;
        return t;
      }),
    };
    x += lot.w + gap + spare;
    return lot;
  });
  return { storey: h, tower: w, lots };
}
