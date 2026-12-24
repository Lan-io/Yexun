/**
 * LAN-244: the overview as data. Pure: groups, order, headline, blocks and the values of each row.
 * Levels, health rate and day counts are the report's; nothing here works out a level (docs/cockpit-content.md「总览」).
 */
import type { DeviceCard, FleetPayload, ParseWarning, RiskHold, RiskRow } from "../../api/types";
import { dayChanges } from "../../lib/changes.ts";
import { kindName, vendorName } from "./find.ts";
import type { DeviceBand, Night } from "./nights.ts";
import { failReason, faultText, faultyParts, placesOf } from "./wording.ts";

/** hot 待处理, held 已挂起, watch 关注, ok 正常. Without a report: 采集失败, none, 未采集, 已采集. */
export type Group = "hot" | "held" | "watch" | "ok";
export const GROUPS: Group[] = ["hot", "held", "watch", "ok"];

export interface RiskLine {
  key: string;
  level: string;
  text: string;
  /** The report's own sentence, for the tooltip. */
  source: string;
  row: RiskRow;
  /** Nights in a row on the report; null when the report does not say. */
  days: number | null;
  /** First night of this risk. */
  fresh: boolean;
  /** Ports that went bad this night inside an older risk. */
  addedPorts: number;
  /**
   * Ports with this very fault the night before that are fine now. The report has one row per device
   * and fault, so a new port in place of an old one is a new risk on a band that is already coloured.
   */
  gone: string[];
  hold: RiskHold | null;
  held: boolean;
  /** The hold has reached its review day. */
  due: boolean;
}

export interface FleetRow {
  id: string;
  name: string;
  card: DeviceCard;
  group: Group;
  /** Highest level that is not on hold; null when the report gives none. */
  level: string | null;
  lines: RiskLine[];
  /** One sentence for a single-line row, or the reason of a failure without a report. */
  note: string;
  /** Titles of P0–P2 risks that are gone since the previous report. */
  recovered: string[];
  unparsed: number;
  failed: boolean;
  /** There are measurements of this night to show. */
  measured: boolean;
}

export interface Overview {
  hasReport: boolean;
  rows: FleetRow[];
  /** P0–P2 risks that are new and not on hold. Null without a previous report. */
  fresh: number | null;
  recovered: number | null;
  /** Devices with a hold that has reached its review day. */
  due: number;
  rate: number | null;
  collected: number;
  /** Devices that should have been collected: everything in the inventory but the disabled ones. */
  total: number;
  /** Devices whose configuration changed; null when the report did not compare. */
  changed: number | null;
}

const LEVELS = ["P0", "P1", "P2", "P3"];
export const rank = (level: string | null | undefined): number => {
  const i = LEVELS.indexOf((level ?? "").toUpperCase());
  return i < 0 ? 9 : i;
};
export const keyOf = (row: Pick<RiskRow, "device_id" | "code">): string => `${row.device_id}::${row.code ?? ""}`;

/** 「前一夜是 GE1/0/2」, beside 「昨夜新增」. */
export const replacedText = (line: Pick<RiskLine, "gone" | "fresh">): string =>
  line.fresh && line.gone.length ? `前一夜是 ${placesOf(line.gone)}` : "";

export const NO_DATA = new Set(["not_run", "no_data"]);

/** Gone from the report is a recovery only when what the risk is judged by was read that night. */
export const lookedAt = (row: RiskRow): boolean => row.night !== "not_evaluated" && row.night !== "not_collected";

/** Every risk row of the night by device, P3 and held ones included, the most urgent first. */
export function linesOf(fleet: FleetPayload): { lines: Map<string, RiskLine[]>; changes: ReturnType<typeof dayChanges> } {
  const day = dayChanges(fleet.analysis, fleet.devices, fleet.holds?.items);
  const changes = { ...day, resolved: day.resolved.filter(lookedAt), unconfirmed: [...day.unconfirmed, ...day.resolved.filter((row) => !lookedAt(row))] };
  const gone = new Map<string, string[]>();
  for (const row of changes.comparable ? (fleet.analysis?.trend?.resolved ?? []) : []) {
    if (row.port) gone.set(keyOf(row), [...(gone.get(keyOf(row)) ?? []), row.port]);
  }
  const lines = new Map<string, RiskLine[]>();
  const add = (line: RiskLine) => {
    const list = lines.get(line.row.device_id);
    if (list) list.push(line);
    else lines.set(line.row.device_id, [line]);
  };
  for (const item of changes.items) {
    const held = item.kind === "held";
    add({
      key: item.key,
      level: (item.row.severity ?? "").toUpperCase(),
      text: faultText(item.row),
      source: item.row.problem ?? "",
      row: item.row,
      days: item.days,
      fresh: changes.comparable && item.row.trend === "new",
      addedPorts: item.addedPorts,
      gone: gone.get(keyOf(item.row)) ?? [],
      hold: item.hold,
      held,
      due: item.hold?.state === "expired",
    });
  }
  // P3 rows, and a level this page does not know: shown, never counted as 待处理.
  (fleet.analysis?.risks ?? []).forEach((row, i) => {
    if (rank(row.severity) < 3) return;
    add({
      key: `${row.device_id}::${row.code ?? ""}::hint${i}`,
      level: (row.severity ?? "").toUpperCase(),
      text: faultText(row),
      source: row.problem ?? "",
      row,
      days: row.consecutive_days ?? null,
      fresh: changes.comparable && row.trend === "new",
      addedPorts: 0,
      gone: gone.get(keyOf(row)) ?? [],
      hold: null,
      held: false,
      due: false,
    });
  });
  for (const list of lines.values()) {
    list.sort(
      (a, b) =>
        Number(a.held) - Number(b.held) ||
        rank(a.level) - rank(b.level) ||
        Number(b.fresh) - Number(a.fresh) ||
        (b.days ?? 0) - (a.days ?? 0),
    );
  }
  return { lines, changes };
}

/** Why the collection of a device failed, from the run summaries. Used when no report says it. */
function runFailure(fleet: FleetPayload, id: string): string {
  const parts = (["basic", "standard"] as const).flatMap((run) =>
    (fleet.runs?.[run]?.devices ?? [])
      .filter((device) => device.device_id === id && device.status === "fail" && device.message)
      .map((device) => `${run}：${device.message}`),
  );
  return parts.length ? failReason(parts.join("；")) : "";
}

function reviewText(hold: RiskHold): string {
  const [, month, day] = hold.until.split("-").map(Number);
  return `${month}月${day}日复核`;
}

export const holdText = (hold: RiskHold): string => `${hold.reason}，${reviewText(hold)}`;
export const heldMark = (hold: RiskHold): string => `已挂起，${reviewText(hold)}`;

function groupOf(card: DeviceCard, lines: RiskLine[], hasReport: boolean): Group {
  const failed = card.status === "collect_failed";
  if (!hasReport) return failed ? "hot" : NO_DATA.has(card.status) ? "watch" : "ok";
  const serious = lines.filter((line) => rank(line.level) < 3);
  if (serious.some((line) => !line.held) || (failed && serious.length === 0)) return "hot";
  if (serious.length) return "held";
  // 正常 only when the read model says so: not run, unparsed and unknown states all need a look.
  return lines.length || card.parse_warning || card.status !== "healthy" ? "watch" : "ok";
}

function noteOf(row: Omit<FleetRow, "note">, fleet: FleetPayload, hasReport: boolean, word: string): string {
  const kind = `${vendorName(row.card.vendor)}${kindName(row.card)}`;
  if (row.failed && row.lines.length === 0) {
    const why = runFailure(fleet, row.id);
    return why ? `采集失败，${why}` : "采集失败";
  }
  if (row.card.enabled === false && row.lines.length === 0) return "已停用巡检";
  // Without a report the group heading already says 「未采集」.
  if (!hasReport) return kind;
  if (NO_DATA.has(row.card.status) && row.lines.length === 0) return "未巡检，没有数据";
  const [first, ...more] = row.lines;
  const others = more.length ? `，另 ${more.length} 项` : "";
  if (row.group === "held" && first?.hold) return `${first.text}，${holdText(first.hold)}${others}`;
  const unparsed = row.unparsed ? `${row.unparsed} 项输出未解析` : "";
  if (row.group === "watch") return [first ? `${first.text}${others}` : "", unparsed].filter(Boolean).join("，") || "未评估";
  if (row.recovered.length) return `${word}恢复：${row.recovered.join("；")}`;
  return kind;
}

/** A device without data that night. Without a report its note only says what it is. */
export const missedText = (row: Pick<FleetRow, "note" | "card">, hasReport: boolean): string =>
  hasReport || row.card.enabled === false ? `${row.note}。` : "当夜没有巡检这台设备，风险未评定。";

export function buildOverview(fleet: FleetPayload, word: string): Overview {
  const analysis = fleet.analysis;
  const hasReport = analysis !== null;
  const { lines, changes } = linesOf(fleet);
  const warnings = countBy(analysis?.parse_warnings ?? []);
  const recovered = new Map<string, string[]>();
  for (const row of changes.resolved) recovered.set(row.device_id, [...(recovered.get(row.device_id) ?? []), faultText(row)]);

  const rows = fleet.devices.map((card): FleetRow => {
    const own = lines.get(card.device_id) ?? [];
    const base = {
      id: card.device_id,
      name: card.hostname ?? card.device_id,
      card,
      group: groupOf(card, own, hasReport),
      level: own.find((line) => !line.held && rank(line.level) < 4)?.level ?? null,
      lines: own,
      recovered: recovered.get(card.device_id) ?? [],
      unparsed: warnings.get(card.device_id) ?? 0,
      failed: card.status === "collect_failed",
      measured: card.data_present && card.status !== "collect_failed" && !NO_DATA.has(card.status),
    };
    return { ...base, note: noteOf(base, fleet, hasReport, word) };
  });
  const order = new Map(rows.map((row, i) => [row.id, i]));
  const urgent = (row: FleetRow) => row.lines.find((line) => !line.held) ?? row.lines[0];
  rows.sort((a, b) => {
    const [x, y] = [urgent(a), urgent(b)];
    return (
      GROUPS.indexOf(a.group) - GROUPS.indexOf(b.group) ||
      rank(x?.level) - rank(y?.level) ||
      Number(y?.fresh ?? false) - Number(x?.fresh ?? false) ||
      (y?.days ?? 0) - (x?.days ?? 0) ||
      (order.get(a.id) ?? 0) - (order.get(b.id) ?? 0)
    );
  });

  const compared = fleet.devices.some((card) => card.backup?.status === "changed" || card.backup?.status === "unchanged");
  return {
    hasReport,
    rows,
    fresh: changes.comparable ? changes.groups.new.length : null,
    recovered: changes.comparable ? changes.resolved.length : null,
    due: new Set(changes.items.filter((item) => item.hold?.state === "expired").map((item) => item.row.device_id)).size,
    rate: analysis?.healthy_rate ?? null,
    collected: rows.filter((row) => !row.failed && !NO_DATA.has(row.card.status)).length,
    total: fleet.devices.filter((card) => card.enabled !== false).length,
    changed: compared ? fleet.devices.filter((card) => card.backup?.status === "changed").length : null,
  };
}

function countBy(warnings: ParseWarning[]): Map<string, number> {
  const count = new Map<string, number>();
  for (const row of warnings) count.set(row.device_id, (count.get(row.device_id) ?? 0) + 1);
  return count;
}

export const inGroup = (view: Overview, group: Group): FleetRow[] => view.rows.filter((row) => row.group === group);

export interface Headline {
  title: string;
  text: string;
}

/** ``open``: tonight's batch is still at work on this very night. */
export function headline(view: Overview, word: string, open: boolean): Headline {
  if (!view.hasReport) {
    const done = `采集成功 ${view.collected}/${view.total}，风险未评定。`;
    return open ? { title: "日批进行中", text: done } : { title: `${word}简报未生成`, text: done };
  }
  const hot = inGroup(view, "hot").length;
  const held = inGroup(view, "held").length;
  const parts = [
    view.fresh === null ? "没有前一夜的简报，新增和恢复未比较" : view.fresh ? `${word}新增 ${view.fresh} 项` : `${word}无新增`,
    view.recovered ? `恢复 ${view.recovered} 项` : "",
    held ? `挂起 ${held} 台` : "",
    view.due ? `挂起到期 ${view.due} 台` : "",
  ];
  return { title: hot ? `${hot} 台设备待处理` : `${word}无待处理设备`, text: `${parts.filter(Boolean).join("，")}。` };
}

// ------------------------------------------------------------------ blocks over the band

export type Block = "p0" | "p1" | "p2" | "failed" | "failed-p0" | "held";
export interface NightBlocks {
  date: string;
  blocks: Block[];
  /** No device was judged that night. */
  noReport: boolean;
  /** Nothing is known of that night: not a day of this cockpit yet. */
  absent: boolean;
}

const STACK: Block[] = ["failed-p0", "failed", "p0", "p1", "p2", "held"];

/** One block per device with a P0–P2 risk or a failed collection, the most urgent at the bottom. */
export function blocksOf(bands: readonly DeviceBand[], dates: readonly string[], held: ReadonlySet<string>): NightBlocks[] {
  return dates.map((date, i) => {
    const last = i === dates.length - 1;
    const nights = bands.map((band) => (last && held.has(band.device_id) ? "held" : band.nights[i]));
    const known = nights.filter((night) => night !== "absent");
    return {
      date,
      blocks: nights
        .filter((night): night is Block => STACK.includes(night as Block))
        .sort((a, b) => STACK.indexOf(a) - STACK.indexOf(b)),
      noReport: known.length > 0 && known.every((night: Night | "held") => night === "no-report" || night === "failed"),
      absent: known.length === 0,
    };
  });
}

/** What the line under the headline says while a column is pointed at. */
export function nightCaption(night: NightBlocks, day: string): string {
  if (night.absent) return `${day}没有数据。`;
  if (night.noReport) return `${day}没有简报${night.blocks.length ? `，采集失败 ${night.blocks.length} 台` : ""}。`;
  return `${day}有 P0–P2 风险的设备 ${night.blocks.length} 台。`;
}

// ------------------------------------------------------------------ values of a row

export interface Value {
  text: string;
  /** Level whose ground marks the value; only a risk on the report sets it. */
  level?: string;
  title?: string;
}

export interface Values {
  cpu: Value;
  memory: Value;
  temperature: Value;
  /** Power and fans; two values when both have a fault. */
  hardware: Value[];
  ports: Value;
  backup: Value;
}

const NONE: Value = { text: "—" };

/** Same words as ``_ENV_FAULT_TOKENS`` in src/aion/analysis/load_day.py; a test compares them. */
export const FAULT_WORDS = ["fault", "fail", "abnormal", "error"];

type Unit = { count?: number | null; states: Record<string, number> } | null | undefined;

const tally = (unit: Unit, match: (state: string) => boolean): number =>
  Object.entries(unit?.states ?? {}).reduce((sum, [state, n]) => (match(state.toLowerCase()) ? sum + n : sum), 0);
const installed = (unit: Unit): number => (unit?.count ?? 0) - tally(unit, (state) => state.includes("absent"));

function hardwareOf(row: FleetRow, hasReport: boolean, unparsed: boolean): Value[] {
  const { power, fans } = row.card;
  const out: Value[] = [];
  for (const [name, unit, code] of [
    ["电源", power, "env_power_fault"],
    ["风扇", fans, "env_fan_fault"],
  ] as const) {
    const line = row.lines.find((item) => item.row.code === code);
    const bad = line ? faultyParts(line.row.problem).length : hasReport ? 0 : tally(unit, (s) => FAULT_WORDS.some((w) => s.includes(w)));
    if (!bad) continue;
    const all = Math.max(installed(unit), bad);
    out.push({ text: `${name} ${all - bad}/${all}`, level: line?.level, title: `${name} ${all} 个，正常 ${all - bad} 个` });
  }
  if (out.length) return out;
  const alarm = row.lines.find((item) => item.row.code === "alarm_power_fault" || item.row.code === "alarm_chassis_fail");
  if (alarm) return [{ text: "有告警", level: alarm.level, title: alarm.text }];
  if (unparsed) return [{ text: "未评估", title: "电源或风扇的输出未解析，不能当作正常" }];
  if (installed(power) + installed(fans) <= 0) return [NONE];
  return [{ text: "正常", title: `电源 ${installed(power)} 个，风扇 ${installed(fans)} 个` }];
}

export const BACKUP_TEXT: Record<string, string> = {
  changed: "有变化",
  unchanged: "一致",
  present: "已备份",
  missing_today: "缺失",
};

function backupOf(card: DeviceCard): Value {
  const known = BACKUP_TEXT[card.backup?.status ?? ""];
  if (known) return { text: known, title: card.backup.change_summary || undefined };
  if (card.backup?.collected === true) return { text: "已备份", title: "没有简报，未和上一次比较" };
  return card.backup?.collected === false || card.status === "collect_failed" ? { text: "缺失" } : NONE;
}

/** Physical ports when the night has them (LAN-242); older nights keep the count with logical ones. */
export function portsInUse(card: Pick<DeviceCard, "interfaces">): Value {
  const ports = card.interfaces;
  if (typeof ports?.physical_up === "number" && typeof ports.physical_total === "number" && ports.physical_total > 0) {
    return { text: `${ports.physical_up}/${ports.physical_total}`, title: `物理口 ${ports.physical_total} 个，Up ${ports.physical_up} 个` };
  }
  if (typeof ports?.up !== "number" || typeof ports.total !== "number") return NONE;
  return { text: `${ports.up}/${ports.total}`, title: `接口 ${ports.total} 个，Up ${ports.up} 个，含逻辑口` };
}

export function valuesOf(row: FleetRow, view: Overview, warnings: readonly ParseWarning[] = []): Values {
  const { card } = row;
  const backup = backupOf(card);
  if (!row.measured) return { cpu: NONE, memory: NONE, temperature: NONE, hardware: [NONE], ports: NONE, backup };
  const marked = (value: Value, match: (code: string) => boolean): Value => {
    const line = value === NONE ? undefined : row.lines.find((item) => match(item.row.code ?? ""));
    return line ? { ...value, level: line.level, title: line.text } : value;
  };
  const percent = (value: number | null | undefined): Value =>
    typeof value === "number" ? { text: `${Math.round(value)}%` } : NONE;
  const hottest = card.temperature?.max_c;
  const unparsed = warnings.some(
    (item) => item.device_id === row.id && item.code === "environment_unparsed" && /^(电源|风扇)/.test(item.message ?? ""),
  );
  return {
    cpu: marked(percent(card.cpu), (code) => code.startsWith("cpu_")),
    memory: marked(percent(card.memory), (code) => code.startsWith("mem")),
    temperature: marked(typeof hottest === "number" ? { text: `${Math.round(hottest)}°` } : NONE, (code) => code.startsWith("temp")),
    hardware: hardwareOf(row, view.hasReport, unparsed),
    ports: marked(portsInUse(card), (code) => code === "alarm_port_down" || code === "alarm_half_duplex" || code.startsWith("alarm_optical_")),
    backup,
  };
}

// ------------------------------------------------------------------ filters

const KIND_ORDER = ["核心", "汇聚", "边界", "防火墙", "负载均衡", "无线控制器", "接入", "管理"];

/** Kinds in this fleet, for the drop-down. */
export function kindsOf(rows: readonly FleetRow[]): string[] {
  const at = (kind: string) => (KIND_ORDER.includes(kind) ? KIND_ORDER.indexOf(kind) : KIND_ORDER.length);
  return [...new Set(rows.map((row) => kindName(row.card)).filter(Boolean))].sort((a, b) => at(a) - at(b) || a.localeCompare(b));
}

export const isKind = (row: FleetRow, kind: string): boolean => !kind || kindName(row.card) === kind;

/** Group names. Without a report nothing was judged, so the groups only say what was collected. */
export function groupName(group: Group, hasReport: boolean): string {
  const names: Record<Group, string> = hasReport
    ? { hot: "待处理", held: "挂起", watch: "关注", ok: "正常" }
    : { hot: "采集失败", held: "挂起", watch: "未采集", ok: "已采集" };
  return names[group];
}
