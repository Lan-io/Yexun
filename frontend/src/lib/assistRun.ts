/**
 * LAN-237: the 「AI 解读」 run bar on the overview. Pure, no React.
 * Only decides what is shown and when the button can be pressed; the server refuses what it must.
 */
import { TOO_MANY } from "./words.ts";

export type RunState = "idle" | "running" | "finished";
export type RunResult = "success" | "skipped" | "failed";
/** Status colour of the dot; the words say the same, colour is never the only signal. */
export type RunTone = "healthy" | "medium" | "critical" | "info" | "notrun";

export interface RunProgress {
  processed: number;
  total: number;
  done: number;
  failed: number;
  retried: number;
}

export interface ProgressView {
  processed: number;
  total: number;
  percent: number;
  /** Compact ratio shown next to the bar, e.g. "23 / 29". */
  ratio: string;
  /** Secondary breakdown words, e.g. "完成 18 · 重试 4 · 失败 1". */
  detail: string;
}

export interface AssistRun {
  state: RunState;
  started_at: string | null;
  finished_at: string | null;
  result: RunResult | null;
  reason: string | null;
  day: string | null;
  /** Queue progress reported while ``state === "running"`` (LAN-289). */
  progress?: RunProgress | null;
  /** AI 解读 is switched on and has a model host; without it there is no button. */
  enabled: boolean;
  can_start: boolean;
}

export interface RunView {
  label: string;
  tone: RunTone;
  /** When the last run ended (or started, while it runs), "12-21 13:05"; empty before the first run. */
  at: string;
}

/** The 5-second poll of a running pass, and for how long after a click the page keeps asking. */
export const POLL_MS = 5000;
export const AFTER_CLICK_MS = 90_000;

const SKIP_REASON: Record<string, string> = {
  offline: "模型机离线",
  batch_not_finished: "日批未结束",
  pipeline_busy: "日批或手动阶段占用",
  qa_busy: "问答占用模型机",
  budget: "本轮时间用完",
  disabled: "未启用",
};

/** Why a pass was skipped, in words. */
export function skipReason(reason: string | null): string {
  if (reason?.startsWith("stopped")) return "已停止";
  return SKIP_REASON[reason ?? ""] ?? "其他原因";
}

function skipText(reason: string | null): string {
  return reason ? `跳过（${skipReason(reason)}）` : "跳过";
}

/** "2026-12-21T13:05:09" → "12-21 13:05". The server writes its own clock; no zone is guessed. */
export function clockText(iso: string | null | undefined): string {
  const m = typeof iso === "string" ? /^\d{4}-(\d{2}-\d{2})T(\d{2}:\d{2})/.exec(iso) : null;
  return m ? `${m[1]} ${m[2]}` : "";
}

export function runView(run: AssistRun | null): RunView {
  if (!run || run.state === "idle") return { label: "尚未运行", tone: "notrun", at: "" };
  if (run.state === "running") return { label: "运行中", tone: "info", at: clockText(run.started_at) };
  const at = clockText(run.finished_at) || clockText(run.started_at);
  if (run.result === "success") {
    return { label: run.reason === "partial" ? "成功（部分）" : "成功", tone: "healthy", at };
  }
  if (run.result === "skipped") return { label: skipText(run.reason), tone: "medium", at };
  return { label: run.reason === "interrupted" ? "失败（运行中断）" : "失败", tone: "critical", at };
}

/** Queue progress view while a pass is running and has at least one queued item (LAN-289). */
export function progressView(run: AssistRun | null): ProgressView | null {
  if (!run || run.state !== "running" || !run.progress) return null;
  const { processed, total, done, failed, retried } = run.progress;
  if (!Number.isInteger(total) || total <= 0) return null;
  if (![processed, done, failed, retried].every((n) => Number.isInteger(n) && n >= 0)) return null;
  const clamped = Math.min(processed, total);
  const parts: string[] = [];
  if (clamped === 0) parts.push("逐条处理中");
  else {
    parts.push(`完成 ${done}`);
    if (retried > 0) parts.push(`重试 ${retried}`);
    if (failed > 0) parts.push(`失败 ${failed}`);
  }
  return {
    processed: clamped,
    total,
    percent: Math.round((clamped / total) * 100),
    ratio: `${clamped} / ${total}`,
    detail: parts.join(" · "),
  };
}

/** Only administrators with personal accounts see the bar; and not where AI 解读 is not switched on. */
export function barShown(admin: boolean, run: AssistRun | null): boolean {
  return admin && !(run !== null && !run.enabled);
}

/** The button: pressable only when the server says so, and not while a click is being answered. */
export function canPress(run: AssistRun | null, pending: boolean): boolean {
  return run !== null && run.can_start && !pending;
}

/** The button's words. */
export function buttonText(run: AssistRun | null, pending: boolean): string {
  if (pending) return "启动中…";
  return run?.state === "running" ? "运行中" : "立即执行";
}

/** Keep asking while the pass runs, or for a short while after a click until its start shows. */
export function shouldPoll(run: AssistRun | null, waitingForStart: boolean, visible: boolean): boolean {
  if (!visible) return false;
  return run?.state === "running" || waitingForStart;
}

/** After a click: has the new run shown up? A quick skip finishes before the next poll, so a new start time counts. */
export function startSeen(before: string | null, run: AssistRun): boolean {
  return run.state === "running" || (run.started_at !== null && run.started_at !== before);
}

const REFUSED: Record<string, string> = {
  busy: "已在运行，或刚刚触发过，请稍后再看结果。",
  offline: "模型机不在线，没有启动。",
  disabled: "AI 解读未启用，没有启动。",
  start_failed: "没有能启动计划任务，请联系管理员。",
  forbidden: "只有管理员能这样做。",
  network: "连不上登录服务，请稍后再试。",
  too_many: `${TOO_MANY}。`,
};

/** What to tell the person after a refused or failed click. */
export function startProblem(code: string): string {
  return REFUSED[code] ?? "没有成功，请刷新页面后重试。";
}

/** After these the state is stale or settled: ask once more instead of polling. */
export function refetchAfter(code: string): boolean {
  return code === "busy";
}
