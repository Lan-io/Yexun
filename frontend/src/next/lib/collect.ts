/**
 * LAN-247: the collection page. Pure. What state a stage is in is the API's word (`/api/pipeline`,
 * worded by `lib/pipeline.ts`); of an older night only what its files hold is said.
 */
import type { AssistPayload, DeviceCard, FleetPayload, MatrixCell, PipelinePayload, PipelineStage, RunSummary } from "../../api/types";
import { progressView, skipReason, type AssistRun } from "../../lib/assistRun.ts";
import { stageDue, stageLabel, stageReason, waitMinutes } from "../../lib/pipeline.ts";
import { monthDay } from "./dates.ts";
import { clock, durationText, secondsBetween, stampSeconds } from "./units.ts";
import { failReason } from "./wording.ts";

export type Round = "basic" | "standard";
export const ROUNDS: Round[] = ["basic", "standard"];
export const ROUND_NAME: Record<Round, string> = { basic: "基础巡检", standard: "标准巡检" };

const STAGE_NAME: Record<PipelineStage["stage"], string> = {
  ...ROUND_NAME,
  report: "拂晓简报",
  registration: "登记表与索引",
};

/** How the dot is drawn: docs/cockpit-content.md「历史、采集、备份」. */
export type Dot = "done" | "part" | "bad" | "blocked" | "go" | "wait";

export interface Stage {
  name: string;
  state: string;
  dot: Dot;
  /** Reason, times, length: one line each. */
  lines: string[];
  /** The API calls this stage a fault (only known for tonight). */
  fault?: boolean;
  /** Why, as in ``lines``. */
  why?: string;
  /** Waits for the step before it: nothing to say but that. */
  queued?: boolean;
  /** Neither a file nor, for now, the batch log says what became of it. */
  unknown?: boolean;
}

const span = (start: string | null | undefined, end: string | null | undefined, exactSeconds?: number | null): string[] => {
  const from = clock(start);
  const to = clock(end);
  if (from && to) {
    const seconds = typeof exactSeconds === "number" ? exactSeconds : secondsBetween(start, end);
    return [`${from} 至 ${to}`, ...(seconds === null ? [] : [`用时 ${durationText(seconds)}`])];
  }
  return from ? [`${from} 开始`] : to ? [`${to} 结束`] : [];
};

/** Prefer the round's own summary clock so Collect, Overview and History agree; fall back to wrapper timestamps. */
function roundSpan(run: RunSummary | null, row?: PipelineStage): { start: string | null | undefined; end: string | null | undefined; seconds: number | null } {
  if (run?.started_at && run?.finished_at) {
    return {
      start: run.started_at,
      end: run.finished_at,
      seconds: typeof run.duration_s === "number" ? run.duration_s : secondsBetween(run.started_at, run.finished_at),
    };
  }
  return { start: row?.started_at, end: row?.finished_at, seconds: secondsBetween(row?.started_at, row?.finished_at) };
}

/** What became of the devices of a round that did not all answer; nothing when all did, the figure of the page has that. */
function shortfall(run: RunSummary | null): string[] {
  const total = run?.eligible_count;
  const ok = run?.succeeded_count;
  if (typeof total !== "number" || typeof ok !== "number" || ok >= total) return [];
  const skipped = run?.skipped_count ?? 0;
  const left = run?.not_attempted_count ?? 0;
  return parts([
    ["失败", run?.failed_count ?? total - ok - skipped - left],
    ["跳过", skipped],
    ["未采集", left],
  ]);
}

const parts = (counts: [string, number][]): string[] => counts.filter(([, count]) => count > 0).map(([name, count]) => `${name} ${count} 台`);

/** A round that broke off wrote no summary: count its sessions. */
function sessionCounts(rows: readonly DeviceRow[], round: Round): string {
  const count = (...states: Session["state"][]) => rows.filter((row) => states.includes(row.sessions[round].state)).length;
  if (count("none") === rows.length) return "";
  return parts([["成功", count("ok")], ["失败", count("failed")], ["跳过", count("skipped")], ["未采集", count("none")]]).join("，");
}

const DOT: Record<PipelineStage["state"], Dot> = {
  complete: "done",
  pending: "wait",
  running: "go",
  waiting: "go",
  skipped: "bad",
  failed: "bad",
  blocked: "blocked",
  missing: "bad",
  ambiguous: "bad",
};

function tonightStage(p: PipelinePayload, row: PipelineStage, run: RunSummary | null, sessions: string): Stage {
  const name = STAGE_NAME[row.stage];
  const why = stageReason(row);
  if (row.state === "complete") {
    const short = shortfall(run);
    const time = row.stage === "basic" || row.stage === "standard" ? roundSpan(run, row) : { start: row.started_at, end: row.finished_at, seconds: null };
    return {
      name,
      state: ["完成", ...short].join("，"),
      dot: short.length ? "part" : "done",
      lines: [...span(time.start, time.end, time.seconds), ...(row.lock_wait_s ? [`等锁 ${waitMinutes(row.lock_wait_s)} 分`] : [])],
    };
  }
  const stage: Stage = { name, state: stageLabel(row), dot: DOT[row.state] ?? "bad", lines: [], why };
  if (row.state === "pending") {
    // Only the first one starts by the clock; the others follow it.
    const due = stageDue(p, row);
    stage.queued = !/^\d/.test(due);
    stage.lines = stage.queued ? [] : [due];
  } else if (row.state === "running") stage.lines = [...(clock(row.started_at) ? [`${clock(row.started_at)} 开始`] : [])];
  else if (row.state === "waiting") stage.lines = [...(clock(row.wait_started_at) ? [`${clock(row.wait_started_at)} 起等上一段释放锁`] : ["等上一段释放锁"])];
  else {
    stage.fault = true;
    const times = row.state === "skipped" && !row.finished_at && row.last_skip_at ? [`${clock(row.last_skip_at)} 跳过`] : span(row.started_at, row.finished_at);
    const due = row.state === "missing" && row.stage === "basic" ? [`应在 ${row.due} 启动`] : [];
    stage.lines = [...(sessions ? [sessions] : []), ...(why ? [why] : []), ...times, ...due];
  }
  return stage;
}

/** What is known of last night's batch log: still being read, not to be had, or, empty, whatever there is of it. */
export type BatchLog = "reading" | "lost" | "";

function pastRound(round: Round, run: RunSummary | null, log: BatchLog): Stage {
  const name = ROUND_NAME[round];
  // A round that is running or broke off has no file yet: only the batch log would tell.
  if (!run) return { name, state: log === "reading" ? "读取中" : log ? "未取到" : "没有记录", dot: "wait", lines: [], unknown: log !== "" };
  const short = shortfall(run);
  if (!run.finished_at) return { name, state: "没有结束记录", dot: "part", lines: span(run.started_at, null) };
  return { name, state: ["完成", ...short].join("，"), dot: short.length ? "part" : "done", lines: span(run.started_at, run.finished_at, run.duration_s) };
}

export interface AiInput {
  date: string;
  lastNight: boolean;
  hasReport: boolean;
  assist: AssistPayload | null;
  /** Administrators only. */
  run: AssistRun | null;
  today: string;
  /** Minutes since midnight in Taipei. */
  minutes: number;
}

/** Daily start of AI-OM-assist (docs/assist.md) and when its pass is over at the latest. */
const AI_START = 13 * 60;
const AI_SETTLED = AI_START + 60;

export function aiStage({ date, lastNight, hasReport, assist, run, today, minutes }: AiInput): Stage {
  const name = "AI 解读";
  const briefing = assist?.briefing;
  const at = (stamp: string | null | undefined) => {
    const day = (stamp ?? "").slice(0, 10);
    return clock(stamp) ? `${day && day !== date ? `${monthDay(day)} ` : ""}${clock(stamp)}` : "";
  };
  const off = assist !== null && !assist.configured && briefing?.state === "none" && !run?.enabled;
  if (off) return { name, state: "未启用", dot: "wait", lines: [] };
  if (lastNight && run?.enabled) {
    if (run.state === "running") {
      const progress = progressView(run);
      const lines = [clock(run.started_at) ? `${clock(run.started_at)} 开始` : "", progress ? `已处理 ${progress.ratio}` : ""].filter(Boolean);
      return { name, state: "运行中", dot: "go", lines };
    }
    const stamp = run.finished_at ?? run.started_at;
    if (run.state === "finished" && stamp?.startsWith(today)) {
      const times = span(run.started_at, run.finished_at);
      if (run.result === "skipped") return { name, state: "跳过", dot: "blocked", lines: [skipReason(run.reason), ...times.slice(0, 1)] };
      if (run.result === "failed") return { name, state: "失败", dot: "bad", lines: [run.reason === "interrupted" ? "运行中断" : "没有结果", ...times] };
      if (briefing?.state === "failed") return { name, state: "失败", dot: "bad", lines: ["回答未通过检查", ...times] };
      // The pass ran and found nothing: that is not an interpretation that is done.
      if (!hasReport) return { name, state: "没有内容可解读", dot: "wait", lines: [] };
      return { name, state: run.reason === "partial" ? "完成一部分" : "完成", dot: run.reason === "partial" ? "part" : "done", lines: times };
    }
    if (minutes < AI_START + 10) return { name, state: "未到点", dot: "wait", lines: ["13:00"] };
    return { name, state: "未运行", dot: "bad", lines: ["过点未启动", "应在 13:00 启动"] };
  }
  if (briefing?.state === "done") return { name, state: "完成", dot: "done", lines: at(briefing.finished_at) ? [at(briefing.finished_at)] : [] };
  if (briefing?.state === "failed") return { name, state: "失败", dot: "bad", lines: ["没有结果"] };
  if (assist === null) return { name, state: "未取到", dot: "wait", lines: [] };
  if (lastNight && minutes < AI_SETTLED) return { name, state: "未到点", dot: "wait", lines: ["13:00"] };
  return { name, state: "没有结果", dot: "wait", lines: [] };
}

/** The batch log covers this night. */
export const isTonight = (p: PipelinePayload | null, date: string): boolean => Boolean(p?.available && p.day === date);

/** While ``log`` is not there, a missing file of last night proves nothing. */
export function stagesOf(fleet: FleetPayload, p: PipelinePayload | null, ai: AiInput, log: BatchLog = ""): Stage[] {
  if (p && isTonight(p, fleet.date)) {
    const rows = deviceRows(fleet, p);
    const round = (stage: PipelineStage["stage"]): Round | null => (stage === "basic" || stage === "standard" ? stage : null);
    return [
      ...p.stages.map((row) => {
        const one = round(row.stage);
        return tonightStage(p, row, one && fleet.runs[one], one && !fleet.runs[one] ? sessionCounts(rows, one) : "");
      }),
      aiStage(ai),
    ];
  }
  const made = fleet.analysis?.generated_at;
  return [
    ...ROUNDS.map((round) => pastRound(round, fleet.runs[round], log)),
    { name: "拂晓简报", state: fleet.analysis ? "已生成" : "未生成", dot: fleet.analysis ? "done" : "wait", lines: clock(made) ? [clock(made)] : [] },
    { name: "登记表", state: fleet.day.exports?.registration_xlsx ? "已生成" : "未生成", dot: fleet.day.exports?.registration_xlsx ? "done" : "wait", lines: [] },
    aiStage(ai),
  ];
}

// ------------------------------------------------------------------ sessions

export interface Session {
  state: "ok" | "failed" | "skipped" | "none";
  /** Its files of that round. */
  stats: DeviceCard["collect"][Round];
  /** Place on the axis of the round, in percent; null when the session left no times. */
  bar: { left: number; width: number } | null;
  seconds: number | null;
  why: string;
}

export interface DeviceRow {
  card: DeviceCard;
  name: string;
  sessions: Record<Round, Session>;
  failed: boolean;
  /** Not one session, though a round ran. */
  missed: boolean;
  /** At least one session went well: this is what counts as collected, as on the overview and in the history. */
  collected: boolean;
  /** Under a device that failed. */
  reason: string;
}

export interface Axis {
  start: number;
  end: number;
}

/** Start and end of a round: from its run file, or from tonight's batch log when it did not get to write one. */
export function roundTimes(fleet: FleetPayload, round: Round, p: PipelinePayload | null): { start: string; end: string } {
  const run = fleet.runs[round];
  const row = p && isTonight(p, fleet.date) ? p.stages.find((stage) => stage.stage === round) : undefined;
  return { start: run?.started_at ?? row?.started_at ?? "", end: run?.finished_at ?? row?.finished_at ?? "" };
}

/** Tonight's log says that the round never started: whatever files there are come from somebody's hand. */
function notBegun(fleet: FleetPayload, round: Round, p: PipelinePayload | null): boolean {
  const row = p && isTonight(p, fleet.date) ? p.stages.find((stage) => stage.stage === round) : undefined;
  return row !== undefined && !row.started_at && ["pending", "waiting", "missing", "skipped"].includes(row.state);
}

/** The round's own times; while it runs, up to the last session so far. */
export function axisOf(fleet: FleetPayload, round: Round, p: PipelinePayload | null): Axis | null {
  const { start: from, end: to } = roundTimes(fleet, round, p);
  const own = [stampSeconds(from), stampSeconds(to)];
  const stamps = fleet.devices.flatMap((card) => [stampSeconds(card.collect[round]?.started_at), stampSeconds(card.collect[round]?.finished_at)]);
  const known = [...own, ...stamps].filter((value): value is number => value !== null);
  if (!known.length) return null;
  const start = own[0] ?? Math.min(...known);
  const end = own[1] ?? Math.max(...known);
  return { start, end: Math.max(end, start + 1) };
}

/**
 * The summary of a round says what became of each device in it, and its counts are made from the same rows. The
 * files of a device are written again when somebody collects it by hand later that day: those are not this night's.
 */
function sessionOf(card: DeviceCard, round: Round, fleet: FleetPayload, p: PipelinePayload | null, axis: Axis | null): Session {
  const run = fleet.runs[round];
  // A round that was stopped wrote no summary; the batch log has when that was. Without either the files are all there is.
  const over = stampSeconds(roundTimes(fleet, round, p).end);
  const began = stampSeconds(card.collect[round]?.started_at);
  const later = (over !== null && began !== null && began > over) || (!run && notBegun(fleet, round, p));
  const stats = later ? null : card.collect[round];
  const row = run?.devices.find((device) => device.device_id === card.device_id);
  const status = row?.status ?? (round === "basic" ? card.basic_status : card.standard_status);
  const failed = status ? status === "fail" : stats?.success === false;
  const state = failed ? "failed" : status === "ok" || (!status && stats) ? "ok" : status === "skipped" ? "skipped" : "none";
  const from = stampSeconds(stats?.started_at);
  const to = stampSeconds(stats?.finished_at);
  const share = (value: number) => (axis ? Math.min(100, Math.max(0, ((value - axis.start) / (axis.end - axis.start)) * 100)) : 0);
  const message = /^ok$/i.test(row?.message ?? "") ? "" : (row?.message ?? "");
  return {
    state,
    stats,
    bar: from !== null && to !== null && axis ? { left: Math.min(99.2, share(from)), width: Math.max(0.8, share(to) - share(from)) } : null,
    seconds: stats?.duration_s ?? secondsBetween(stats?.started_at, stats?.finished_at),
    why: failed ? message || stats?.error || "没有写明原因" : state === "skipped" ? message : "",
  };
}

function reasonText(sessions: Record<Round, Session>): string {
  const failed = ROUNDS.filter((round) => sessions[round].state === "failed");
  if (!failed.length) return "";
  if (failed.length === 2 && sessions.basic.why === sessions.standard.why) return `两次均为 ${sessions.basic.why}`;
  return failReason(failed.map((round) => `${round}：${sessions[round].why}`).join("；")) === sessions[failed[0]].why
    ? `${ROUND_NAME[failed[0]]} ${sessions[failed[0]].why}`
    : failed.map((round) => `${ROUND_NAME[round]} ${sessions[round].why}`).join("；");
}

/**
 * The order the devices were collected in: by the start of their session, of the second round when the first
 * has none. Those without a time come last. The numbers of the devices do not have to follow the inventory.
 */
export function byStart(rows: readonly DeviceRow[]): DeviceRow[] {
  const start = ({ sessions }: DeviceRow) => stampSeconds(sessions.basic.stats?.started_at) ?? stampSeconds(sessions.standard.stats?.started_at) ?? Infinity;
  return [...rows].sort((a, b) => {
    const [one, two] = [start(a), start(b)];
    return one === two ? a.card.device_id.localeCompare(b.card.device_id) : one - two;
  });
}

/** Failed first, then those not collected, then by number. */
export function deviceRows(fleet: FleetPayload, p: PipelinePayload | null): DeviceRow[] {
  const axes = { basic: axisOf(fleet, "basic", p), standard: axisOf(fleet, "standard", p) };
  const ran = ROUNDS.some((round) => fleet.runs[round] || fleet.devices.some((card) => card.collect[round]));
  const rank = (row: DeviceRow) => (row.failed ? 0 : row.missed ? 1 : 2);
  return fleet.devices
    .map((card) => {
      const sessions = {
        basic: sessionOf(card, "basic", fleet, p, axes.basic),
        standard: sessionOf(card, "standard", fleet, p, axes.standard),
      };
      const states = ROUNDS.map((round) => sessions[round].state);
      return {
        card,
        name: card.hostname ?? card.device_id,
        sessions,
        failed: states.includes("failed"),
        missed: ran && states.every((state) => state === "none"),
        collected: !states.includes("failed") && states.includes("ok"),
        reason: reasonText(sessions),
      };
    })
    .filter((row) => row.card.enabled !== false || !row.missed)
    .sort((a, b) => rank(a) - rank(b) || a.card.device_id.localeCompare(b.card.device_id));
}

/** Nights before the one on screen, newest last: how long the device had been fine, or failing. */
export function beforeText(cells: readonly MatrixCell[], date: string): string {
  const older = cells.filter((cell) => cell.date < date).reverse();
  const run = (test: (cell: MatrixCell) => boolean) => {
    const end = older.findIndex((cell) => !test(cell));
    return end < 0 ? older.length : end;
  };
  const failing = run((cell) => cell.status === "collect_failed");
  if (failing) return `已连续 ${failing + 1}${failing === older.length ? " 夜以上" : " 夜"}采集失败`;
  const fine = run((cell) => !["collect_failed", "no_data", "not_run"].includes(cell.status));
  return fine ? `前 ${fine} 夜采集正常` : "";
}

// ------------------------------------------------------------------ headline and sums

export function collectHead({
  stages,
  rows,
  word,
  runs,
  notStarted,
  log = "",
}: {
  stages: readonly Stage[];
  rows: readonly DeviceRow[];
  word: string;
  runs: FleetPayload["runs"];
  /** 「02:30」 while tonight's batch has not begun. */
  notStarted: string;
  log?: BatchLog;
}): { title: string; text: string } {
  const failed = rows.filter((row) => row.failed).length;
  const unknown = ROUNDS.filter((_, i) => stages[i]?.unknown);
  // Not in the one round there is a file of: the other may have had it.
  const missed = unknown.length ? 0 : rows.filter((row) => row.missed).length;
  const ran = ROUNDS.some((round) => runs[round]) || rows.some((row) => ROUNDS.some((round) => row.sessions[round].state !== "none"));
  const at = stages.findIndex((stage) => stage.fault);
  if (at >= 0) {
    const stage = stages[at];
    const blocked = stages.slice(at + 1).filter((next) => next.fault).length;
    const why = [stage.why, blocked ? `后面 ${blocked} 段${stages.slice(at + 1).some((next) => next.state === "受阻") ? "受阻" : "没有完成"}` : ""].filter(Boolean).join("，");
    const title = at === 0 && stage.state === "未运行" ? `${word}日批未运行` : stage.state === "含糊" ? `${stage.name}状态含糊` : `${stage.name}${stage.state}`;
    return { title, text: why ? `${why}。` : "" };
  }
  const live = stages.slice(0, 4).find((stage) => stage.dot === "go");
  if (live) return { title: `${live.name}${live.state}`, text: "" };
  const untold = unknown.length === 1 && ran ? `${word}的${ROUND_NAME[unknown[0]]}情况` : `${word}的采集情况`;
  if (!ran && log) return log === "reading" ? { title: `正在读取${untold}`, text: "" } : { title: `${untold}未取到`, text: "" };
  if (!ran) return notStarted ? { title: "今夜日批尚未开始", text: "" } : { title: `${word}没有采集记录`, text: "" };
  const lengths = ROUNDS.map((round) => runs[round]?.duration_s ?? null);
  const time =
    lengths[0] !== null && lengths[1] !== null
      ? `基础巡检和标准巡检共用时 ${durationText(lengths[0] + lengths[1])}。`
      : ROUNDS.filter((_, i) => lengths[i] === null && !stages[i]?.unknown && !stages[i]?.state.startsWith("完成"))
          .map((round) => `没有${ROUND_NAME[round]}的结束记录。`)
          .join("");
  // Skipped by both rounds, by a rule of the inventory: no fault, and not collected either.
  const skipped = unknown.length ? 0 : rows.filter((row) => !row.collected && !row.failed && !row.missed).length;
  const others = [missed ? `${missed} 台未采集` : "", skipped ? `${skipped} 台跳过` : ""].filter(Boolean).join("，");
  if (failed) return { title: `${failed} 台设备采集失败`, text: `${others ? `另有 ${others}。` : ""}${time}` };
  if (missed) return { title: `${missed} 台设备未采集`, text: `${skipped ? `另有 ${skipped} 台跳过。` : ""}${time}` };
  // One round went well and nobody knows of the other: that is not a good night yet.
  if (unknown.length) return { title: log === "reading" ? `正在读取${untold}` : `${untold}未取到`, text: time };
  return { title: skipped ? `${word}采集完成，${skipped} 台跳过` : `${word}全部采集成功`, text: time };
}

/**
 * The large figure: 「采集成功」 as the overview and the history have it for this night. Only a round that is
 * still running is counted by itself. ``label`` where the title does not say what is counted.
 */
export function collectFigure(stages: readonly Stage[], rows: readonly DeviceRow[]): { value: number; total: number; label: string } | null {
  if (!rows.some((row) => ROUNDS.some((round) => row.sessions[round].state !== "none"))) return null;
  const live = ROUNDS[stages.findIndex((stage) => stage.dot === "go")];
  if (live) return { value: rows.filter((row) => row.sessions[live].state === "ok").length, total: rows.length, label: `${ROUND_NAME[live]}成功` };
  // One round only is known: then it is that one that is counted.
  const known = ROUNDS.filter((_, i) => !stages[i]?.unknown);
  if (known.length === 1) return { value: rows.filter((row) => row.sessions[known[0]].state === "ok").length, total: rows.length, label: `${ROUND_NAME[known[0]]}成功` };
  const told = !stages.slice(0, 4).some((stage) => stage.fault || stage.unknown || stage.dot === "go");
  return { value: rows.filter((row) => row.collected).length, total: rows.length, label: told ? "" : "采集成功" };
}

const sum = (values: (number | null | undefined)[]): number | null => {
  const known = values.filter((value): value is number => typeof value === "number");
  return known.length ? known.reduce((total, value) => total + value, 0) : null;
};

/** Bytes this night left behind: command output of both rounds, and configuration files. */
export function stored(fleet: FleetPayload): { raw: number | null; backup: number | null } {
  return {
    raw: sum(fleet.devices.flatMap((card) => ROUNDS.map((round) => card.collect[round]?.bytes))),
    backup: sum(fleet.devices.map((card) => (card.backup?.collected === false ? null : card.backup?.bytes))),
  };
}

export function commandsText(fleet: FleetPayload): string {
  const all = fleet.devices.flatMap((card) => ROUNDS.map((round) => card.collect[round])).filter((stats) => stats !== null);
  const total = all.reduce((count, stats) => count + stats.commands_total, 0);
  const ok = all.reduce((count, stats) => count + stats.commands_ok, 0);
  return total ? `命令成功 ${ok}/${total}${total > ok ? `，失败 ${total - ok} 条，多为机型不支持的候选命令` : ""}。` : "";
}

const STEPS_S = [60, 120, 300, 600, 900, 1800, 3600];

/** Full minutes of a round, at most six of them, none so near an end that its name would leave the axis. */
export function ticksOf(axis: Axis | null): { at: number; text: string }[] {
  if (!axis) return [];
  const length = axis.end - axis.start;
  const step = STEPS_S.find((seconds) => length / seconds <= 6) ?? 7200;
  const ticks: { at: number; text: string }[] = [];
  for (let at = Math.ceil(axis.start / step) * step; at < axis.end; at += step) {
    const share = ((at - axis.start) / length) * 100;
    const minutes = Math.floor(at / 60) % 1440;
    if (share > 3 && share < 97) ticks.push({ at: share, text: `${String(Math.floor(minutes / 60)).padStart(2, "0")}:${String(minutes % 60).padStart(2, "0")}` });
  }
  return ticks;
}
