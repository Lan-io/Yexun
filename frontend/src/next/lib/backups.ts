/** LAN-247: configuration backups of 30 nights and the baseline, one line per device. Pure. */
import type { AssistPayload, BackupCell, BackupDiffPayload, BackupsPayload, BaselineHit, BaselinePayload, BaselineRule } from "../../api/types";
import { baselineAssistView, configChangeView } from "../../lib/assist.ts";
import { diffEmptyText, parseDiffParam } from "../../lib/backups.ts";
import { monthDay } from "./dates.ts";
import { vendorName } from "./find.ts";

export type Square = "same" | "changed" | "changed-size" | "first" | "missing" | "none";

export const SQUARE_TEXT: Record<Square, string> = {
  same: "已备份",
  changed: "有变化",
  "changed-size": "有变化（按大小判断）",
  first: "首次备份",
  missing: "缺失",
  none: "当日未采集",
};

export const SQUARE_LEGEND: [Square, string][] = [
  ["same", "已备份"],
  ["changed", "有变化"],
  ["changed-size", "有变化（按大小判断）"],
  ["first", "首次备份"],
  ["missing", "缺失"],
  ["none", "未采集"],
];

export function squareOf(cell: Pick<BackupCell, "status" | "basis"> | undefined): Square {
  if (!cell || cell.status === "none") return "none";
  if (cell.status === "changed") return cell.basis === "bytes" ? "changed-size" : "changed";
  return cell.status === "unchanged" ? "same" : cell.status;
}

export const hasChange = (square: Square): boolean => square === "changed" || square === "changed-size";

export interface BackupLine {
  id: string;
  name: string;
  ip: string;
  squares: Square[];
  cells: (BackupCell | undefined)[];
  last: Square;
  /** Backup of the night on screen; undefined when there is none. */
  cell: BackupCell | undefined;
}

export type BackupFilter = "missing" | "none" | "changed" | "first" | "same";
export const FILTER_NAME: Record<BackupFilter, string> = { missing: "缺失", none: "未采集", changed: "有变化", first: "首次备份", same: "无变化" };
/** Also the order of the lines. */
export const FILTERS: BackupFilter[] = ["missing", "none", "changed", "first", "same"];

export const filterOf = (square: Square): BackupFilter => (square === "changed-size" ? "changed" : square);

/** ``unborn``: devices never collected up to that night. They are not missed there, as on the other pages. */
export function backupLines(months: readonly BackupsPayload[], dates: readonly string[], unborn: ReadonlySet<string> = new Set()): BackupLine[] {
  const newest = months[months.length - 1];
  return (newest?.devices ?? [])
    .map((device) => {
      const cells = new Map(months.flatMap((month) => month.devices.find((one) => one.device_id === device.device_id)?.days ?? []).map((cell) => [cell.date, cell]));
      const own = dates.map((day) => cells.get(day));
      const squares = own.map(squareOf);
      return {
        id: device.device_id,
        name: device.hostname ?? device.device_id,
        ip: device.management_ip ?? "",
        enabled: device.enabled !== false,
        cells: own,
        squares,
        last: squares[squares.length - 1],
        cell: own[own.length - 1],
      };
    })
    .filter((line) => (line.enabled && !unborn.has(line.id)) || line.last !== "none")
    .sort((a, b) => FILTERS.indexOf(filterOf(a.last)) - FILTERS.indexOf(filterOf(b.last)) || a.id.localeCompare(b.id));
}

export const countOf = (lines: readonly BackupLine[], filter: BackupFilter): number => lines.filter((line) => filterOf(line.last) === filter).length;

/** The headline and its figure. What changed or is missing stands on the filters, with the same counts. */
export function backupHead(lines: readonly BackupLine[], word: string): { title: string; figure: { done: number; total: number } | null } {
  const none = countOf(lines, "none");
  if (none === lines.length) return { title: lines.length ? `${word}没有采集` : "没有设备", figure: null };
  return { title: `${word}已备份`, figure: { done: lines.length - none - countOf(lines, "missing"), total: lines.length } };
}

/** The newest change of the 30 nights; of several in one night the first in the list. */
export function latestChange(lines: readonly BackupLine[]): { line: BackupLine; at: number } | null {
  let best: { line: BackupLine; at: number } | null = null;
  for (const line of lines) {
    const at = line.squares.map(hasChange).lastIndexOf(true);
    if (at >= 0 && (!best || at > best.at)) best = { line, at };
  }
  return best;
}

const NO_CHANGE: Record<Square, string> = { ...SQUARE_TEXT, same: "配置没有变化", missing: "备份缺失", first: "是首次备份，没有可比的" };

/**
 * The change an address asks for, ``null`` for none: where it is, or why it cannot be shown. Another change
 * is never put in its place, it may be of another device.
 */
export function askedChange(raw: string | null, lines: readonly BackupLine[], dates: readonly string[]): { line: BackupLine; at: number } | { why: string } | null {
  if (raw === null) return null;
  const asked = parseDiffParam(raw);
  if (!asked) return { why: "链接不完整，认不出是哪台设备、哪一夜。" };
  const line = lines.find((one) => one.id === asked.deviceId);
  if (!line) return { why: `备份清单里没有设备 ${asked.deviceId}。` };
  const at = dates.indexOf(asked.date);
  if (at < 0) return { why: `${line.name}：${asked.date} 不在这 ${dates.length} 夜里。` };
  if (hasChange(line.squares[at])) return { line, at };
  return { why: `${line.name}：${monthDay(asked.date)}${NO_CHANGE[line.squares[at]]}。` };
}

export function bandLabel(line: BackupLine, dates: readonly string[], end: string): string {
  const days = (test: (square: Square) => boolean) => dates.filter((_, i) => test(line.squares[i])).map(monthDay);
  const missing = days((square) => square === "missing");
  const changed = days(hasChange);
  return [
    `近 ${dates.length} 夜备份，${end}${SQUARE_TEXT[line.last]}`,
    changed.length ? `有变化：${changed.join("、")}` : "没有变化",
    missing.length ? `缺失：${missing.join("、")}` : "",
  ]
    .filter(Boolean)
    .join("；");
}

// ------------------------------------------------------------------ difference

export interface DiffLine {
  kind: "add" | "del" | "same" | "at" | "note";
  text: string;
}

export function diffLines(data: BackupDiffPayload): DiffLine[] {
  const diff = data.diff;
  if (!diff) return [];
  const lines = diff.hunks.flatMap<DiffLine>((hunk) => {
    const at = hunk.new_start ?? hunk.old_start;
    return [
      ...(at === null ? [] : [{ kind: "at" as const, text: `第 ${at} 行起` }]),
      ...hunk.lines.map<DiffLine>((line) => ({ kind: line.op === "+" ? "add" : line.op === "-" ? "del" : "same", text: line.text })),
    ];
  });
  if (diff.redacted_lines > 0) lines.push({ kind: "note", text: `敏感行已隐藏 ${diff.redacted_lines} 行` });
  if (diff.truncated) lines.push({ kind: "note", text: `内容较长，只显示前 ${diff.shown_lines} 行，共 ${diff.total_lines} 行` });
  return lines;
}

export function diffText(data: BackupDiffPayload, square: Square): string {
  const bySize = square === "changed-size" ? "当天没有简报，按文件大小判断有变化。" : "";
  if (!data.diff || !data.previous_date) return `${diffEmptyText(data.status)}${bySize}`;
  if (!data.diff.added && !data.diff.removed) return `与 ${monthDay(data.previous_date)} 相比，配置内容没有变化，只有时间戳、横幅或重新加密的密文不同。${bySize}`;
  const counts = [data.diff.added && `增加 ${data.diff.added} 行`, data.diff.removed && `删除 ${data.diff.removed} 行`].filter(Boolean).join("，");
  return `与 ${monthDay(data.previous_date)} 相比：${counts}${bySize ? `。${bySize}` : ""}`;
}

export interface Comment {
  text: string;
  items: string[];
}

/** What the model said about one change; null when nothing was asked of it (no host takes configurations). */
export function changeComment(p: AssistPayload | null, id: string): Comment | null {
  const view = configChangeView(p, id);
  const change = p?.config_changes?.[id];
  if (!view.show || !change) return null;
  if (view.note) return { text: `${view.note}。`, items: [] };
  return {
    text: change.summary ?? "",
    items: (change.changes ?? []).map(({ sections, what, impact }) => {
      const said = [what, impact].filter(Boolean).map((text) => `${String(text).replace(/[。.\s]+$/, "")}。`);
      return `${sections.length ? `${sections.join("、")}：` : ""}${said.join("")}`;
    }),
  };
}

// ------------------------------------------------------------------ baseline

export interface RuleHits {
  rule: BaselineRule;
  hits: { id: string; name: string; ip: string; day: string | null; hit: BaselineHit }[];
  /** The model's explanation of this rule. */
  comment: string;
}

export function ruleHits(data: BaselinePayload, assist: AssistPayload | null): RuleHits[] {
  const view = baselineAssistView(assist);
  const said = new Map((view.tone === "ai" ? (assist?.baseline?.rules ?? []) : []).map((row) => [row.rule_id, row.explanation]));
  return data.rules
    .map((rule) => ({
      rule,
      hits: data.devices.flatMap((device) =>
        device.hits
          .filter((hit) => hit.rule_id === rule.id)
          .map((hit) => ({ id: device.device_id, name: device.hostname, ip: device.management_ip, day: device.backup_date, hit })),
      ),
      comment: said.get(rule.id) ?? "",
    }))
    .sort((a, b) => b.hits.length - a.hits.length);
}

/** The model's summary of all hits, or why there is none; empty when it was not asked. */
export function baselineComment(assist: AssistPayload | null): string {
  const view = baselineAssistView(assist);
  if (!view.show) return "";
  return view.note ? `${view.note}。` : (assist?.baseline?.summary ?? "");
}

export function baselineText(data: BaselinePayload): string {
  const old = data.devices.filter((device) => device.status === "checked" && device.backup_date !== null && device.backup_date < data.date).length;
  const vendors = [...new Set(data.devices.filter((device) => device.status === "not_covered").map((device) => vendorName(device.vendor)))];
  const parts = [
    `已检查 ${data.summary.checked} 台`,
    old ? `其中 ${old} 台用旧备份` : "",
    data.summary.no_backup ? `${data.summary.no_backup} 台近 31 天没有备份` : "",
    data.summary.not_covered ? `暂不检查 ${data.summary.not_covered} 台（${vendors.join("、")}）` : "",
  ].filter(Boolean);
  return parts.join("，");
}
