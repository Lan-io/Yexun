/**
 * LAN-244: the overview as data. Pure: groups, order, headline, blocks and the values of each row.
 * Levels, health rate and day counts are the report's; nothing here works out a level (docs/cockpit-content.md「总览」).
 */
import type { DeviceCard, FleetPayload, ParseWarning, RiskHold, RiskRow } from "../../api/types";
import { dayChanges } from "../../lib/changes.ts";
import { kindName, vendorName } from "./find.ts";
import type { DeviceBand, Night } from "./nights.ts";
import { failReason, faultText, placesOf } from "./wording.ts";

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
  /** Not collected yet on this night, nor before it. */
  waits: boolean;
}

export interface Overview {
  hasReport: boolean;
  rows: FleetRow[];
  /** P0–P2 risks that are new and not on hold. Null without a previous report. */
  fresh: number | null;
  recovered: number | null;
  /** P0–P2 risks gone from the report whose collection or evaluation was incomplete. Null without a previous report. */
  unconfirmed: number | null;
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

const NOBODY: ReadonlySet<string> = new Set();
export const NO_DATA = new Set(["not_run", "no_data"]);

/** Every risk row of the night by device, P3 and held ones included, the most urgent first. */
export function linesOf(fleet: FleetPayload): { lines: Map<string, RiskLine[]>; changes: ReturnType<typeof dayChanges> } {
  const changes = dayChanges(fleet.analysis, fleet.devices, fleet.holds?.items);
  // Only confirmed resolved ports appear in ``trend.resolved`` (LAN-279); unconfirmed ports
  // live in ``trend.unconfirmed`` and must not be announced as recovered.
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

/** A device without data that night. Without a report its note only says what it is; while the batch runs it may still come. */
export const missedText = (row: Pick<FleetRow, "note" | "card"> & { waits?: boolean }, hasReport: boolean, running = false): string =>
  hasReport || row.waits || row.card.enabled === false ? `${row.note}。` : running ? "日批进行中，还没有采到这台设备。" : "当夜没有巡检这台设备，风险未评定。";

/** ``unborn``: devices that were not collected yet that night. They stay in the list and are not counted as missed. */
export function buildOverview(fleet: FleetPayload, word: string, unborn: ReadonlySet<string> = NOBODY): Overview {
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
      waits: unborn.has(card.device_id) && NO_DATA.has(card.status) && card.enabled !== false,
      measured: card.data_present && card.status !== "collect_failed" && !NO_DATA.has(card.status),
    };
    return { ...base, note: base.waits ? "还没有采集过这台设备" : noteOf(base, fleet, hasReport, word) };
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
    unconfirmed: changes.comparable ? changes.unconfirmed.length : null,
    due: new Set(changes.items.filter((item) => item.hold?.state === "expired").map((item) => item.row.device_id)).size,
    rate: analysis?.healthy_rate ?? null,
    collected: rows.filter((row) => !row.failed && !NO_DATA.has(row.card.status)).length,
    total: fleet.devices.filter((card) => card.enabled !== false).length - rows.filter((row) => row.waits).length,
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
    view.unconfirmed ? `未确认 ${view.unconfirmed} 项` : "",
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

// ------------------------------------------------------------------ readings of a device

/** Same words as ``_ENV_FAULT_TOKENS`` in src/aion/analysis/load_day.py; a test compares them. */
export const FAULT_WORDS = ["fault", "fail", "abnormal", "error"];

/** A figure of the night, what it is counted in, and its share of the scale; null when nothing was read. */
export interface Reading {
  value: number;
  unit: string;
  share: number;
  /** What the figure holds beyond its name. */
  note?: string;
}

/** Physical ports when the night has them (LAN-242); older nights keep the count with logical ones. */
export function portsInUse(card: Pick<DeviceCard, "interfaces">): { up: number; total: number; logical?: true } | null {
  const ports = card.interfaces;
  if (typeof ports?.physical_up === "number" && typeof ports.physical_total === "number" && ports.physical_total > 0) {
    return { up: ports.physical_up, total: ports.physical_total };
  }
  return typeof ports?.up === "number" && typeof ports.total === "number" ? { up: ports.up, total: ports.total, logical: true } : null;
}

/** CPU, memory, highest temperature and ports in use. A night that was not collected shows no older value. */
export function readingsOf(row: Pick<FleetRow, "card" | "measured">): Record<"cpu" | "memory" | "temperature" | "ports", Reading | null> {
  const { card, measured } = row;
  const of = (value: number | null | undefined, unit: string): Reading | null =>
    measured && typeof value === "number" && Number.isFinite(value) ? { value: Math.round(value), unit, share: value / 100 } : null;
  const ports = measured ? portsInUse(card) : null;
  return {
    cpu: of(card.cpu, "%"),
    memory: of(card.memory, "%"),
    temperature: of(card.temperature?.max_c, "°C"),
    ports: ports && { value: ports.up, unit: `/${ports.total}`, share: ports.up / Math.max(1, ports.total), note: ports.logical && "含逻辑口" },
  };
}

/** What is worth a word beside the model: the configuration of the night, and parts that could not be read. */
export function remarksOf(row: FleetRow, word: string, warnings: readonly ParseWarning[]): string[] {
  const { card } = row;
  const missing = card.backup?.status === "missing_today" || card.backup?.collected === false || (!card.backup?.status && row.failed);
  const unread = warnings.some((item) => item.device_id === row.id && item.code === "environment_unparsed" && /^(电源|风扇)/.test(item.message ?? ""));
  return [
    card.backup?.status === "changed" ? "配置有变化" : missing ? `${word}没有配置备份` : "",
    // Not parsed is not normal.
    row.measured && unread ? "电源风扇未评估" : "",
  ].filter(Boolean);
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
