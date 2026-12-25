/** LAN-245: the words and figures of the device page. Pure; every value is the night's own, never an older one. */
import type { BackupCell, DevicePayload, MetaDetail, ParseWarning, TempItem, TrendPoint } from "../../api/types";
import { monthDay } from "./dates.ts";
import type { Night } from "./nights.ts";
import { missedText, rank, type FleetRow } from "./overview.ts";
import { buildPanel, comparePorts, isPhysicalPort, partState, portKey } from "./panel.ts";
import { words } from "../../lib/words.ts";

/** Newest night before the one on screen on which the device was collected; null within the 30 nights. */
export function lastCollected(points: readonly TrendPoint[], date: string): string | null {
  const done = points.filter((p) => p.date < date && p.present && p.status && !["collect_failed", "no_data", "not_run"].includes(p.status));
  return done.length ? done[done.length - 1].date : null;
}

export function lastBackup(points: readonly TrendPoint[], date: string): string | null {
  const done = points.filter((p) => p.date < date && (p.backup_bytes ?? 0) > 0);
  return done.length ? done[done.length - 1].date : null;
}

export const lastText = (day: string | null): string => (day ? `上次成功：${monthDay(day)}` : "近 30 夜没有成功过");

/** Which half of the panel this night has no data for. The two come from different runs. */
export function gapsOf(device: DevicePayload): { ports: boolean; parts: boolean } {
  return {
    ports: !device.interfaces || (!device.interfaces.totals?.total && device.interfaces.sample.length === 0),
    parts: !device.environment,
  };
}

/** One sentence in the panel for what it cannot show; empty when nothing is missing. */
export function panelNote(device: DevicePayload, word: string, last: string | null): string {
  const gaps = gapsOf(device);
  const failed = device.card.status === "collect_failed";
  const missing = [gaps.ports ? "端口" : "", gaps.parts ? "电源和风扇" : ""].filter(Boolean);
  if (missing.length) {
    const what = missing.length === 2 ? "端口、电源和风扇" : missing[0];
    if (failed) return `${word}采集失败，没有${what}数据。${lastText(last)}。`;
    if (missing.length === 2) return `${word}没有巡检这台设备，没有端口、电源和风扇数据。${lastText(last)}。`;
    return `${word}没有${what}数据。`;
  }
  return "";
}

/** Why the front cannot be drawn from what the night has. */
export const noFront = (device: DevicePayload, word: string, last: string | null): string =>
  panelNote(device, word, last) || (portsCut(device) ? "这一夜只存了部分接口，面板画不全。" : "没有认出物理端口，画不出面板。");

/** Nights before LAN-242 kept 50 rows; a panel of part of the ports would mislead. */
export function portsCut(device: DevicePayload): { kept: number; total: number } | null {
  const total = device.interfaces?.totals?.total ?? 0;
  const kept = device.interfaces?.sample.length ?? 0;
  return kept > 0 && kept < total ? { kept, total } : null;
}

export interface Fact {
  text: string;
  /** Something is wrong with it. */
  bad?: boolean;
  more?: string;
}
export const UNKNOWN: Fact = { text: "—" };

type Items = { state?: string | null; online?: string | null }[] | undefined;

function partsFact(items: Items, supply: boolean, unparsed: boolean): Fact {
  if (unparsed) return { text: "未评估", bad: true };
  if (!items) return UNKNOWN;
  const here = items.filter((item) => !`${item.state ?? ""}${item.online ?? ""}`.toLowerCase().includes("absent"));
  if (!here.length) return { text: supply ? "没有电源数据" : "没有风扇数据" };
  const states = here.map((item) => partState(item));
  const bad = states.filter((s) => s.state === "bad").length;
  if (bad) return { text: `${here.length} 个，故障 ${bad} 个`, bad: true };
  const feeding = states.filter((s) => s.text === "供电").length;
  if (feeding) return { text: feeding === here.length ? `${here.length} 个，全部供电` : `${here.length} 个，供电 ${feeding} 个` };
  return { text: states.every((s) => s.state === "ok") ? `${here.length} 个，全部正常` : `${here.length} 个，没有故障` };
}

/** 「4 年 73 天」, 「361 天」. */
export function uptimeText(minutes: number | null | undefined): string {
  if (typeof minutes !== "number") return "—";
  const days = Math.floor(minutes / 1440);
  if (days >= 365) return `${Math.floor(days / 365)} 年 ${days % 365} 天`;
  return days >= 1 ? `${days} 天` : `${Math.floor(minutes / 60)} 小时`;
}

export function backupFact(device: DevicePayload, word: string, points: readonly TrendPoint[]): Fact {
  const { backup } = device.card;
  const more = backup.change_summary || undefined;
  if (backup.status === "changed") return { text: `${word}已备份，有变化`, more };
  if (backup.status === "unchanged") return { text: `${word}已备份，无变化` };
  if (backup.status === "present") return { text: `${word}已备份，没有更早的备份可比` };
  if (backup.collected === true) return { text: `${word}已备份，未和上一次比较` };
  if (backup.status === "missing_today" || backup.collected === false || device.card.status === "collect_failed") {
    const last = lastBackup(points, device.date);
    return { text: `${word}缺失，${last ? `上次 ${monthDay(last)}` : "近 30 夜没有备份"}`, bad: true };
  }
  return UNKNOWN;
}

const says = (warnings: readonly ParseWarning[], start: RegExp): boolean => warnings.some((row) => start.test(row.message ?? ""));

export function facts(device: DevicePayload, word: string, points: readonly TrendPoint[]): [string, Fact][] {
  const { card, environment: env, clock, alarms, analysis } = device;
  const warnings = analysis.parse_warnings ?? [];
  const score = card.device_score;
  const last24 = says(warnings, /^近期日志/) ? null : alarms?.recent_log_last_24h_count;
  return [
    ["设备分", typeof score === "number" ? { text: String(score), more: score < 100 ? `扣 ${100 - score}` : undefined } : UNKNOWN],
    ["电源", partsFact(env?.power?.items, true, says(warnings, /^电源/))],
    ["风扇", partsFact(env?.fans?.items, false, says(warnings, /^风扇/))],
    [
      "时钟",
      clock?.ntp_synchronized === false ? { text: "未同步", bad: true } : clock?.ntp_synchronized ? { text: "已同步" } : clock ? { text: "未取到" } : UNKNOWN,
    ],
    ["运行时长", { text: uptimeText(card.uptime_minutes) }],
    ["新日志", typeof last24 === "number" ? { text: `近 24 小时 ${last24} 条` } : UNKNOWN],
    ["配置备份", backupFact(device, word, points)],
  ];
}

// ------------------------------------------------------------------ alarms

export interface AlarmView {
  /** The table was not read or not understood: never 「无」 and never 0. */
  unrated: boolean;
  /** This model has no command for active alarms. */
  none: boolean;
  summary: string;
  active: string;
  traps: string;
  logs: string;
  last24: string;
}

export function alarmView(device: DevicePayload): AlarmView | null {
  const { alarms } = device;
  if (!alarms) return null;
  const warnings = device.analysis.parse_warnings ?? [];
  const asked = alarms.inputs?.alarms;
  const none = Array.isArray(asked) && asked.length === 0;
  const unrated = !none && (alarms.outcome === "unevaluated" || typeof alarms.active_count !== "number" || says(warnings, /^活跃告警/));
  const count = (value: number | null | undefined, start: RegExp) => (typeof value !== "number" || says(warnings, start) ? "—" : String(value));
  const last24 = count(alarms.recent_log_last_24h_count, /^近期日志/);
  const active = unrated ? "未评估" : none ? "—" : String(alarms.active_count ?? 0);
  const first = unrated ? "活跃告警未评估" : none ? "" : alarms.active_count ? `活跃告警 ${alarms.active_count} 条` : "无活跃告警";
  return {
    unrated,
    none,
    active,
    traps: count(alarms.trap_count, /^Trap/),
    logs: count(alarms.log_count, /^近期日志/),
    last24,
    summary: [first, last24 === "—" ? "近期日志未取到" : `近 24 小时日志 ${last24} 条`].filter(Boolean).join("，"),
  };
}

/** Warnings with a place of their own (alarms, traps, logs) stay out of the list under the risks. */
export function otherWarnings(warnings: readonly ParseWarning[]): ParseWarning[] {
  return warnings.filter((row) => !/^(?:活跃告警|Trap|近期日志)/.test(row.message ?? ""));
}

export interface UnparsedView {
  total: number;
  shown: ParseWarning[];
  inAlarms: number;
  heading: string;
}

/** Keeps the total warning count aligned with the overview while explaining entries shown under Alarms & Logs. */
export function unparsedView(warnings: readonly ParseWarning[]): UnparsedView {
  const shown = otherWarnings(warnings);
  const total = warnings.length;
  const inAlarms = total - shown.length;
  const heading =
    shown.length === 0
      ? ""
      : inAlarms > 0
        ? `共 ${total} 项输出未解析，按「未评估」处理，不能当作正常（另 ${inAlarms} 项见下方「告警与日志」）。`
        : `${total} 项输出未解析，按「未评估」处理，不能当作正常。`;
  return { total, shown, inAlarms, heading };
}

// ------------------------------------------------------------------ tables

type QuietRow = Pick<FleetRow, "card" | "lines" | "failed" | "measured" | "note" | "unparsed" | "group">;

/** Said only when there is no box above it, so that an empty top is never read as normal by mistake. */
export function quietNote(row: QuietRow | undefined, hasReport: boolean, word: string, unparsed: boolean): string {
  if (!row || row.lines.length || row.failed) return "";
  if (!row.measured) return missedText(row, hasReport);
  if (!hasReport) return "没有简报，暂无风险评定。";
  if (unparsed) return "";
  if (row.unparsed) return `${word}没有风险条目，但有 ${row.unparsed} 项输出未解析，按「未评估」处理。`;
  return row.group === "ok" ? `${word}无风险。` : `${row.note}。`;
}

export interface PortRow {
  name: string;
  state: string;
  /** The collected line without the name in front. */
  line: string;
  level: string;
  physical: boolean;
}

const LOGICAL_INTERFACE_RE = /^(?:vlanif|vlan-if|eth-trunk|bagg|bond|loopback|inloop|null|tunnel|virtual-if|aux|cellular|ppp)\d/i;

/** True for physical or logical interface names, false for chassis/optical/fan/power labels. */
export const isInterfacePortName = (name: string): boolean => {
  const trimmed = name.trim();
  return Boolean(trimmed) && (isPhysicalPort(trimmed) || LOGICAL_INTERFACE_RE.test(trimmed));
};

/** Interface names referenced by risks that are missing from a truncated interface sample. */
export function missingRiskPorts(device: DevicePayload, ports: readonly string[]): string[] {
  if (!portsCut(device) || !device.interfaces) return [];
  const present = new Set(device.interfaces.sample.map((row) => portKey(row.name ?? "")));
  const missing: string[] = [];
  const seen = new Set<string>();
  for (const raw of ports) {
    const name = raw.trim();
    if (!isInterfacePortName(name)) continue;
    const key = portKey(name);
    if (present.has(key) || seen.has(key)) continue;
    seen.add(key);
    missing.push(name);
  }
  return missing;
}

/** Ports with a risk first, then by name. ``levels``: port key → level. */
export function portRows(device: DevicePayload, level: (name: string) => string): PortRow[] {
  return (device.interfaces?.sample ?? [])
    .map((row) => {
      const name = row.name ?? "";
      const line = (row.line ?? "").trim();
      return {
        name,
        state: row.state ?? "",
        line: name && line.startsWith(name) ? line.slice(name.length).trim() : line,
        level: level(name),
        physical: isPhysicalPort(name),
      };
    })
    .sort((a, b) => (a.level || "P9").localeCompare(b.level || "P9") || comparePorts(a.name, b.name));
}

/** Physical ports as on the panel. A night that kept only part of its rows gives the old count. */
export function portsSummary(device: DevicePayload): string {
  const totals = device.interfaces?.totals;
  if (!device.interfaces || !totals) return "—";
  const panel = buildPanel(device, new Map());
  const drawn = panel.up + panel.down + panel.off + panel.other;
  const cut = portsCut(device);
  const whole = !cut && drawn > 0;
  const [up, down, off, other] = whole
    ? [panel.up, panel.down, panel.off, panel.other]
    : [totals.up ?? 0, totals.down ?? 0, totals.admin_down ?? 0, totals.other ?? 0];
  const logical = device.interfaces.sample.length - drawn;
  return [
    `Up ${up}，Down ${down}`,
    off ? `管理关闭 ${off}` : "",
    other ? `状态未知 ${other}` : "",
    whole ? (logical ? `另有逻辑口 ${logical} 个` : "") : "含逻辑口",
    cut ? `仅存 ${cut.kept}/${cut.total} 行` : "",
    errorText(totals),
  ]
    .filter(Boolean)
    .join("，");
}

export function errorText(totals: { error_in_sum?: number | null; error_out_sum?: number | null } | null | undefined): string {
  const [into, out] = [totals?.error_in_sum, totals?.error_out_sum];
  if (typeof into !== "number" && typeof out !== "number") return "误码未上报";
  const say = (value: number | null | undefined) => (typeof value === "number" ? value.toLocaleString("zh-CN") : "未上报");
  return into === 0 && out === 0 ? "误码 0" : `误码 入 ${say(into)}，出 ${say(out)}`;
}

const STATUS = words({
  normal: "正常",
  ok: "正常",
  aboveupper: "超过上限",
  belowlower: "低于下限",
  abnormal: "异常",
  fault: "故障",
});
export const sensorStatus = (status: string | null | undefined): string => (status ? (STATUS[status.toLowerCase()] ?? status) : "—");

export function placeText(item: Pick<TempItem, "chassis" | "slot">): string {
  const chassis = item.chassis === null || item.chassis === undefined ? "" : `${item.chassis} 框 `;
  const slot = item.slot === null || item.slot === undefined || item.slot === "" ? "" : `${item.slot} 槽`;
  return `${chassis}${slot}`.trim() || "整机";
}

export function temperatureSummary(items: readonly TempItem[], max: number | null | undefined): string {
  if (!items.length) return typeof max === "number" ? `最高 ${Math.round(max)}°C` : "没有温度数据";
  const known = items.filter((item) => item.status);
  const odd = known.filter((item) => sensorStatus(item.status) !== "正常").length;
  const state = odd ? `${odd} 个不正常` : known.length === items.length ? "状态正常" : "";
  return [typeof max === "number" ? `最高 ${Math.round(max)}°C` : "", `传感器 ${items.length} 个`, state].filter(Boolean).join("，");
}

/** 「2470445056 bytes」, 「1118888 kbytes」, 「2097152 KB」 → MB. Anything else stays as written. */
export function amount(text: string | null | undefined): string {
  const found = /^(\d+)\s*(bytes|kbytes|kb)$/i.exec((text ?? "").trim());
  if (!found) return text?.trim() || "—";
  return megabytes(Number(found[1]) / (found[2].toLowerCase() === "bytes" ? 1024 : 1));
}
export const megabytes = (kb: number | null | undefined): string => (typeof kb === "number" ? `${Math.round(kb / 1024).toLocaleString("zh-CN")} MB` : "—");

const COMMAND = words({
  version: "版本",
  esn: "序列号",
  device_manuinfo: "序列号",
  cpu: "CPU",
  memory: "内存",
  interface_brief: "接口",
  interface_status: "接口状态",
  brief_interface: "接口",
  current_configuration: "配置",
  device: "板卡",
  stack: "堆叠",
  css_status: "集群",
  irf: "堆叠",
  irf_configuration: "堆叠配置",
  ha: "双机热备",
  ha_config: "双机配置",
  power: "电源",
  power_supply: "电源",
  fan: "风扇",
  environment: "环境",
  temperature: "温度",
  health: "健康",
  alarm: "告警",
  alarm_active: "告警",
  trapbuffer: "Trap",
  logbuffer: "日志",
  log: "日志",
  clock: "时钟",
  ntp: "NTP",
  ntp_service: "NTP",
});
export const commandName = (name: string | undefined): string => COMMAND[name ?? ""] ?? name ?? "—";

/** 「6/6」, 「失败」 or 「没有记录」. */
export function runText(meta: MetaDetail | null): string {
  if (!meta) return "没有记录";
  if (!meta.commands.length) return meta.success === false ? "失败" : "没有命令记录";
  return `${meta.commands.filter((row) => row.ok).length}/${meta.commands.length}`;
}

export function runsSummary(commands: DevicePayload["commands"]): string {
  const runs = [commands.basic, commands.standard];
  if (runs.every((meta) => meta && meta.success === false && !meta.commands.some((row) => row.ok))) return "两次巡检均未成功";
  return `基础巡检 ${runText(commands.basic)}，标准巡检 ${runText(commands.standard)}`;
}

const MEMBER = words({
  chassis_id: "成员",
  role: "角色",
  priority: "优先级",
  mac: "MAC",
  mac_address: "MAC",
  state: "状态",
  status: "状态",
  css_enable: "集群使能",
  css_mode: "集群模式",
  master_force: "强制主",
  irf_port1: "IRF 口 1",
  irf_port2: "IRF 口 2",
  mode: "模式",
  enabled: "启用",
  neighbor_priority: "对端优先级",
  heartbeat_if: "心跳口",
  sync_port: "同步口",
});
const ROLE = words({ master: "主", standby: "备", slave: "备", backup: "备" });

export interface Members {
  title: string;
  /** 「2 台堆叠」 for the line under the name; empty for a pair of which only this one is known. */
  badge: string;
  columns: { key: string; name: string }[];
  rows: Record<string, unknown>[];
}

/** Null for a device on its own. */
export function membersOf(device: Pick<DevicePayload, "stack">): Members | null {
  const rows = device.stack?.members ?? [];
  const type = (device.stack?.stack_type ?? "").toLowerCase();
  const pair = type === "hotbackup";
  if (rows.length < (pair ? 1 : 2)) return null;
  const kind = pair ? "双机热备" : type === "css" ? "集群" : "堆叠";
  const order = Object.keys(MEMBER);
  const at = (key: string) => (order.includes(key) ? order.indexOf(key) : order.length);
  const keys = [...new Set(rows.flatMap((row) => Object.keys(row)))].filter((key) => rows.some((row) => row[key] !== null && row[key] !== undefined && row[key] !== ""));
  return {
    title: pair ? kind : `${kind}成员`,
    badge: pair ? kind : `${rows.length} 台${kind}`,
    columns: keys.sort((a, b) => at(a) - at(b)).map((key) => ({ key, name: MEMBER[key] ?? key })),
    rows,
  };
}

export function memberValue(key: string, value: unknown): string {
  if (value === null || value === undefined || value === "") return "—";
  if (typeof value === "boolean") return value ? "是" : "否";
  const text = String(value);
  return key === "role" ? (ROLE[text.toLowerCase()] ?? text) : text;
}

// ------------------------------------------------------------------ 30 nights

/** Months that ``dates`` touch, for the backup calendar. */
export const monthsOf = (dates: readonly string[]): string[] => [...new Set(dates.map((day) => day.slice(0, 7)))].sort();

export type BackupMark = "changed" | "same" | "missing" | "none";
export const MARK_TEXT: Record<BackupMark, string> = { changed: "配置有变化", same: "无变化", missing: "没有备份", none: "没有数据" };

export function backupMarks(dates: readonly string[], cells: readonly BackupCell[]): BackupMark[] {
  const byDate = new Map(cells.map((cell) => [cell.date, cell.status]));
  return dates.map((day) => {
    const status = byDate.get(day);
    return status === "changed" ? "changed" : status === "unchanged" || status === "first" ? "same" : status === "missing" ? "missing" : "none";
  });
}

const RISKY = new Set<Night>(["p0", "p1", "p2", "p3", "failed", "failed-p0"]);
/** Nights with a risk of any level, out of those that were judged. One that could not be collected counts as risky. */
export function riskNights(nights: readonly Night[]): { risky: number; judged: number } {
  const risky = nights.filter((night) => RISKY.has(night)).length;
  return { risky, judged: risky + nights.filter((night) => night === "ok").length };
}

/** Top of a scale without a fixed one: the highest value fills four fifths of it. */
export const topOf = (values: readonly (number | null)[]): number => Math.max(1, ...values.filter((value): value is number => value !== null)) * 1.25;

/** Ports named by the risks of the night: what is wrong, and how badly. */
export function portFaults(row: FleetRow | undefined): { text: Map<string, string>; level: Map<string, string> } {
  const text = new Map<string, string>();
  const level = new Map<string, string>();
  for (const line of row?.lines ?? []) {
    const ports = line.row.ports?.length ? line.row.ports : line.row.port ? [line.row.port] : [];
    for (const port of ports) {
      text.set(port, text.has(port) ? `${text.get(port)}；${line.text}` : line.text);
      if (rank(line.level) < rank(level.get(port))) level.set(port, line.level);
    }
  }
  return { text, level };
}
