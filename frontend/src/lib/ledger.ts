import type { AnalysisView, DeviceCard, RiskHold, RiskRow } from "../api/types";
import type { DayChanges } from "./changes";
import type { RowKind } from "./nights.ts";

/** One line of 今日: a risk row, or one that is gone since the night before. */
export interface LedgerRow {
  /** Unique in the list. */
  key: string;
  /** What the address bar holds: device + problem. */
  id: string;
  kind: RowKind;
  row: RiskRow;
  days: number | null;
  addedPorts: number;
  hold: RiskHold | null;
}

export interface LedgerGroup {
  kind: RowKind;
  title: string;
  /** Said once under the title, only when the group needs it. */
  note?: string;
  rows: LedgerRow[];
  /** Folded until asked for. */
  folded: boolean;
}

export const ledgerId = (row: Pick<RiskRow, "device_id" | "code">) => `${row.device_id}::${row.code ?? ""}`;

/** Every row of the day in reading order. Nothing is cut off; the quiet groups start folded. */
export function ledger(changes: DayChanges, analysis: Pick<AnalysisView, "risks"> | null | undefined): LedgerGroup[] {
  const g = changes.groups;
  const hints: LedgerRow[] = (analysis?.risks ?? [])
    .filter((r) => !["P0", "P1", "P2"].includes((r.severity ?? "").toUpperCase()))
    .map((row, i) => ({
      key: `hint-${i}-${ledgerId(row)}`,
      id: ledgerId(row),
      kind: "hint",
      row,
      days: row.consecutive_days ?? null,
      addedPorts: 0,
      hold: null,
    }));
  const gone = (rows: RiskRow[], kind: "resolved" | "unconfirmed"): LedgerRow[] =>
    rows.map((row) => ({ key: `${kind}-${ledgerId(row)}`, id: ledgerId(row), kind, row, days: null, addedPorts: 0, hold: null }));
  const live = (items: DayChanges["items"]): LedgerRow[] => items.map((i) => ({ ...i, id: ledgerId(i.row) }));
  const groups: LedgerGroup[] = [
    { kind: "new", title: "新增", rows: live(g.new), folded: false },
    { kind: "undated", title: "分不出新旧", note: "缺前一天简报", rows: live(g.undated), folded: false },
    { kind: "recent", title: "持续", rows: live(g.recent), folded: false },
    { kind: "long", title: "两周以上", rows: live(g.long), folded: false },
    { kind: "unconfirmed", title: "没采到，不知道好了没有", rows: gone(changes.unconfirmed, "unconfirmed"), folded: false },
    { kind: "held", title: "已挂起", rows: live(g.held), folded: true },
    { kind: "resolved", title: "已恢复", rows: gone(changes.resolved, "resolved"), folded: true },
    { kind: "hint", title: "提示 P3", rows: hints, folded: true },
  ];
  return groups.filter((x) => x.rows.length > 0);
}

/** Devices whose open problems were all put aside, not just one of them. */
export function heldDevices(groups: LedgerGroup[]): Set<string> {
  const ids = (test: (g: LedgerGroup) => boolean) => groups.filter(test).flatMap((g) => g.rows.map((r) => r.row.device_id));
  const live = new Set(ids((g) => !["resolved", "unconfirmed", "hint", "held"].includes(g.kind)));
  return new Set(ids((g) => g.kind === "held").filter((id) => !live.has(id)));
}

export interface LedgerFilter {
  sev: string;
  code: string;
  q: string;
}

export const isFiltering = (f: LedgerFilter) => Boolean(f.sev || f.code || f.q.trim());

/** ``labelOf`` turns a problem code into the name on screen, so the name can be searched too. */
export function filterLedger(groups: LedgerGroup[], f: LedgerFilter, labelOf: (code?: string) => string): LedgerGroup[] {
  if (!isFiltering(f)) return groups;
  const needle = f.q.trim().toLowerCase();
  return groups
    .map((g) => ({
      ...g,
      // A level button counts what is open tonight, so the recovered rows stay folded under it.
      folded: g.kind === "resolved" && !needle,
      rows: g.rows.filter(({ row: r }) => {
        if (f.sev && (r.severity ?? "").toUpperCase() !== f.sev) return false;
        if (f.code && r.code !== f.code) return false;
        if (!needle) return true;
        return [r.device_id, r.hostname, r.management_ip, r.code, labelOf(r.code), r.problem, r.sample]
          .filter(Boolean)
          .join(" ")
          .toLowerCase()
          .includes(needle);
      }),
    }))
    .filter((g) => g.rows.length > 0);
}

/** Collected that night: data on disk and the run did not fail. */
export function collectedCount(devices: Pick<DeviceCard, "data_present" | "status">[]): number {
  return devices.filter((d) => d.data_present && d.status !== "collect_failed").length;
}

/**
 * Splits a hostname before its last part that has a letter in it, so "SITE-A-Access-S5720-12"
 * reads as a quiet "SITE-A-Access-" and a strong "S5720-12". Both parts are always shown.
 */
export function splitHost(host: string): { lead: string; tail: string } {
  const parts = host.split("-");
  let at = parts.length - 1;
  while (at > 0 && !/[A-Za-z]/.test(parts[at])) at -= 1;
  return at <= 0 ? { lead: "", tail: host } : { lead: `${parts.slice(0, at).join("-")}-`, tail: parts.slice(at).join("-") };
}
