/**
 * LAN-246: the risk page and the hold list as data (docs/cockpit-content.md「风险」「挂起」). Pure. Levels, days and what
 * is new or gone are the report's; the rows are the ones the overview shows, in another order.
 */
import type { FleetPayload, RiskHold, RiskNight, RiskRow } from "../../api/types";
import type { HoldRow } from "../../lib/holds.ts";
import { codeLabel } from "../../lib/status.ts";
import { addDays, monthDay } from "./dates.ts";
import { holdText, keyOf, linesOf, rank, replacedText, type RiskLine } from "./overview.ts";
import { HOME } from "./sections.ts";
import { faultText, placesOf } from "./wording.ts";

/** 昨夜新增, 持续未恢复, 已挂起, 昨夜恢复. */
export type RiskGroup = "new" | "open" | "held" | "gone";
export const RISK_GROUPS: RiskGroup[] = ["new", "open", "held", "gone"];

export interface RiskItem {
  /** 「dev-15/env_fan_fault」: what the address of the risk ends with. */
  id: string;
  group: RiskGroup;
  deviceId: string;
  name: string;
  ip: string;
  level: string;
  code: string;
  text: string;
  row: RiskRow;
  /** Null for a risk that is gone. */
  line: RiskLine | null;
}

export interface RiskBook {
  hasReport: boolean;
  /** There is a report of the night before to compare with. */
  comparable: boolean;
  /** Risks on the report of this night, the count in the menu. */
  total: number;
  items: RiskItem[];
  /** Off the report, but the device was not collected: not a recovery. */
  unconfirmed: RiskItem[];
}

export const riskPath = (deviceId: string, code: string): string =>
  `${HOME}/risks/${encodeURIComponent(deviceId)}/${encodeURIComponent(code)}`;

const urgency = (a: RiskItem, b: RiskItem): number =>
  rank(a.level) - rank(b.level) ||
  Number(b.line?.fresh ?? false) - Number(a.line?.fresh ?? false) ||
  (b.line?.days ?? 0) - (a.line?.days ?? 0) ||
  a.name.localeCompare(b.name) ||
  a.code.localeCompare(b.code);

export function riskBook(fleet: FleetPayload): RiskBook {
  const { lines, changes } = linesOf(fleet);
  const cards = new Map(fleet.devices.map((card) => [card.device_id, card]));
  const used = new Map<string, number>();
  const itemOf = (row: RiskRow, group: RiskGroup, line: RiskLine | null): RiskItem => {
    const card = cards.get(row.device_id);
    const code = row.code ?? "unknown";
    const key = `${row.device_id}/${code}`;
    // The report has one row per device and code. Should it ever have two, both keep an address.
    const nth = (used.get(key) ?? 0) + 1;
    used.set(key, nth);
    return {
      id: nth > 1 ? `${key}~${nth}` : key,
      group,
      deviceId: row.device_id,
      name: card?.hostname || row.hostname || row.device_id,
      ip: card?.management_ip || row.management_ip || "—",
      level: (row.severity ?? "").toUpperCase(),
      code,
      text: line?.text ?? faultText(row),
      row,
      line,
    };
  };
  const items = [...lines.values()].flat().map((line) => itemOf(line.row, line.held ? "held" : line.fresh ? "new" : "open", line));

  // P0–P2 come from dayChanges; P3 follows the exact same unified trend.resolved / trend.unconfirmed buckets.
  const now = new Set((fleet.analysis?.risks ?? []).map(keyOf));
  const resolvedHints = new Map<string, RiskRow>();
  const unconfirmedHints = new Map<string, RiskRow>();
  if (changes.comparable) {
    for (const row of fleet.analysis?.trend?.resolved ?? []) {
      if (rank(row.severity) >= 3 && !now.has(keyOf(row)) && !resolvedHints.has(keyOf(row))) {
        resolvedHints.set(keyOf(row), row);
      }
    }
    for (const row of fleet.analysis?.trend?.unconfirmed ?? []) {
      if (
        rank(row.severity) >= 3 &&
        !now.has(keyOf(row)) &&
        !resolvedHints.has(keyOf(row)) &&
        !unconfirmedHints.has(keyOf(row))
      ) {
        unconfirmedHints.set(keyOf(row), row);
      }
    }
  }
  const gone = [...changes.resolved, ...resolvedHints.values()];
  const unsure = [...changes.unconfirmed, ...unconfirmedHints.values()];
  return {
    hasReport: fleet.analysis !== null,
    comparable: changes.comparable,
    total: items.length,
    items: [...items, ...gone.map((row) => itemOf(row, "gone", null))].sort(
      (a, b) => RISK_GROUPS.indexOf(a.group) - RISK_GROUPS.indexOf(b.group) || urgency(a, b),
    ),
    unconfirmed: unsure.map((row) => itemOf(row, "gone", null)).sort(urgency),
  };
}

export function groupTitle(group: RiskGroup, word: string, comparable: boolean): string {
  if (group === "held") return "已挂起";
  if (group === "gone") return `${word}恢复`;
  if (!comparable) return "未恢复，没有前一夜可比";
  return group === "new" ? `${word}新增` : "持续未恢复";
}

/** What else happened to its ports that night. */
export function portNote(line: RiskLine, word: string): string {
  if (line.fresh) return replacedText(line);
  return [line.addedPorts ? `${word}新增 ${line.addedPorts} 个端口` : "", line.gone.length ? `${placesOf(line.gone)} 已恢复` : ""]
    .filter(Boolean)
    .join("，");
}

export interface Age {
  /** 「已持续」, 「昨夜新增」, 「昨夜恢复」; empty when the report does not say. */
  label: string;
  nights: number | null;
  /** 「夜」, or 「夜以上」 when nobody knows how it began. */
  unit: string;
  /** What else there is to say: ports, a hold. */
  more: string[];
}

/** How long a risk is there, or was until this night. */
export function ageOf(item: RiskItem, nights: readonly RiskNight[] | null, word: string): Age {
  const { line } = item;
  if (!line) return { label: `${word}恢复`, ...nightsBefore(nights), more: [] };
  const hold = line.hold && line.held ? `已挂起：${holdText(line.hold)}` : line.hold && line.due ? `挂起已到期：${holdText(line.hold)}` : "";
  return {
    label: line.fresh ? `${word}新增` : line.days === null ? "" : "已持续",
    nights: line.fresh ? null : line.days,
    unit: "夜",
    more: [portNote(line, word), hold].filter(Boolean),
  };
}

/** How many nights in a row a risk was there before the last one. */
function nightsBefore(nights: readonly RiskNight[] | null): { nights: number | null; unit: string } {
  let count = 0;
  let unit = "夜";
  for (let i = (nights?.length ?? 0) - 2; nights && i >= 0; i--) {
    if (nights[i].state === "present") {
      count += 1;
      // As far back as the 30 nights go.
      if (i === 0) unit = "夜以上";
    } else {
      // Nobody knows about the night before: at least this many.
      if (nights[i].state !== "absent") unit = "夜以上";
      break;
    }
  }
  return { nights: count || null, unit };
}

// ------------------------------------------------------------------ list

export interface RiskFilter {
  text: string;
  level: string;
  code: string;
}
export const NO_FILTER: RiskFilter = { text: "", level: "", code: "" };

export function matching(items: readonly RiskItem[], filter: RiskFilter): RiskItem[] {
  const words = filter.text.trim().toLowerCase().split(/\s+/).filter(Boolean);
  return items.filter((item) => {
    if (filter.level && item.level !== filter.level) return false;
    if (filter.code && item.code !== filter.code) return false;
    if (!words.length) return true;
    const { row } = item;
    const text = [item.name, item.ip, item.deviceId, item.text, codeLabel(item.code), item.code, row.problem, row.sample_full ?? row.sample, ...(row.ports ?? [])]
      .join(" ")
      .toLowerCase();
    return words.every((word) => text.includes(word));
  });
}

export const levelsOf = (items: readonly RiskItem[]): string[] =>
  ["P0", "P1", "P2", "P3"].filter((level) => items.some((item) => item.level === level));

/** Kinds of problem of this night, the most urgent first. Numbers are of what is there: a recovery can be chosen, but is not counted. */
export function codesOf(items: readonly RiskItem[]): { code: string; name: string; count: number }[] {
  const found = new Map<string, { code: string; name: string; count: number; worst: number }>();
  for (const item of items) {
    const kind = found.get(item.code) ?? { code: item.code, name: codeLabel(item.code), count: 0, worst: 9 };
    if (item.line) kind.count += 1;
    kind.worst = Math.min(kind.worst, rank(item.level));
    found.set(item.code, kind);
  }
  return [...found.values()].sort((a, b) => a.worst - b.worst || b.count - a.count || a.name.localeCompare(b.name));
}

// ------------------------------------------------------------------ detail

/** What the report judged by, word for word: the line of the device, or the sentence with the value. */
export function evidence(row: RiskRow): string[] {
  const raw = row.sample_full || row.sample || "";
  const said = row.problem ?? "";
  if (!raw) return said ? [said] : [];
  // 「当日 3 次 up/down」 is in the sentence only.
  return said.includes("（") && !raw.includes(said) ? [said, raw] : [raw];
}

export function basisFacts(row: RiskRow): [string, string][] {
  const out: [string, string][] = [];
  if (row.native_level) out.push(["设备告警级别", row.native_level]);
  if (typeof row.repeat_count === "number" && row.native_level) {
    const all = row.sample_count ?? 0;
    out.push(["重复次数", `${row.repeat_count} 次${all > row.repeat_count ? `，这台设备同类日志共 ${all} 次` : ""}`]);
  }
  if (row.ports && row.ports.length > 1) out.push(["涉及端口", row.ports.join("、")]);
  if (row.device_recorded_time) out.push(["设备记录时间", `${row.device_recorded_time}${row.clock_unreliable ? "，设备时间不可信" : ""}`]);
  if (typeof row.deduction === "number") out.push(["扣分", String(row.deduction)]);
  return out;
}

// ------------------------------------------------------------------ hold list

export type HoldState = "expired" | "active" | "ended";
const HOLD_ORDER: HoldState[] = ["expired", "active", "ended"];
export const HOLD_TEXT: Record<HoldState, string> = { expired: "已到复核日", active: "挂起中", ended: "已结束" };

export interface HoldLine {
  key: string;
  row: HoldRow;
  state: HoldState;
  name: string;
  ip: string;
  /** 「1/FAN1 风扇故障」 while the report has it, else the kind of problem. */
  text: string;
  level: string;
  /** Oldest night first: on the report, not, not known. Null when the overview has none for it. */
  history: (boolean | null)[] | null;
}

/** Every hold of the list, due ones first. Names, places and nights come from the night on screen. */
export function holdLines(rows: readonly HoldRow[], fleet: FleetPayload | null): HoldLine[] {
  const book = fleet ? riskBook(fleet) : null;
  const nights = new Map<string, RiskHold>((fleet?.holds?.items ?? []).map((hold) => [keyOf(hold), hold]));
  return rows
    .map((row): HoldLine => {
      const card = fleet?.devices.find((item) => item.device_id === row.device_id);
      const item = book?.items.find((risk) => keyOf(risk.row) === keyOf(row));
      const history = nights.get(keyOf(row))?.history;
      return {
        key: keyOf(row),
        row,
        state: HOLD_ORDER.includes(row.state as HoldState) ? (row.state as HoldState) : "ended",
        name: row.hostname || card?.hostname || row.device_id,
        ip: card?.management_ip ?? "",
        text: item?.text ?? codeLabel(row.code),
        level: item?.line ? item.level : "",
        history: history?.length ? history : null,
      };
    })
    .sort(
      (a, b) =>
        HOLD_ORDER.indexOf(a.state) - HOLD_ORDER.indexOf(b.state) || a.row.until.localeCompare(b.row.until) || a.name.localeCompare(b.name) || a.key.localeCompare(b.key),
    );
}

export const historyOf = (nights: readonly RiskNight[]): (boolean | null)[] =>
  nights.map(({ state }) => (state === "present" ? true : state === "absent" ? false : null));

/**
 * The night a hold came to its end: the first one since it was made whose report no longer had the problem.
 * Empty when that may lie before the nights shown, or is not among them.
 */
export function endedOn(history: readonly (boolean | null)[] | null, last: string, since: string): string {
  if (!history || since < addDays(last, 1 - history.length)) return "";
  const at = history.findIndex((known, i) => known === false && addDays(last, i + 1 - history.length) >= since);
  return at < 0 ? "" : addDays(last, at + 1 - history.length);
}

export const historyWord = (known: boolean | null): string => (known === null ? "没有简报或没读到" : known ? "在简报里" : "不在简报里");

export function historyText(history: readonly (boolean | null)[]): string {
  const on = history.filter((night) => night === true).length;
  const unknown = history.filter((night) => night === null).length;
  return `近 ${history.length} 夜，${on} 夜有这个问题${unknown ? `，${unknown} 夜不知道` : ""}`;
}

/** 「1月15日」, with the year only where the month alone could be read as another year's. */
export function reviewDay(day: string, today: string): string {
  const far = Math.abs(Date.parse(`${day}T00:00:00Z`) - Date.parse(`${today}T00:00:00Z`)) > 300 * 86_400_000;
  return far ? `${day.slice(0, 4)}年${monthDay(day)}` : monthDay(day);
}
