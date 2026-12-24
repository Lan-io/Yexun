/** LAN-230: words and checks for suspending a risk. The server decides; this only keeps the form honest. */
import { TOO_MANY } from "./words.ts";

export const HOLD_REASONS = ["等备件", "已报修", "接受风险", "其他"] as const;
export type HoldReason = (typeof HOLD_REASONS)[number];

export interface HoldRow {
  device_id: string;
  code: string;
  reason: string;
  note: string;
  since: string;
  until: string;
  by: string;
  hostname?: string;
  state?: "active" | "expired" | "ended";
}

export interface HoldsPayload {
  items: HoldRow[];
  errors: string[];
  damaged: boolean;
  /** Nothing of the file could be read: then there is no telling how many holds there are. */
  unread?: boolean;
  /** The new file exists and the old config/risk-holds.yaml is still on disk. */
  legacy_retired?: boolean;
}

/** What the card and the change row hand to the dialog. */
export interface HoldTarget {
  device_id: string;
  code: string;
  hostname: string;
  label: string;
}

const DAY = /^\d{4}-\d{2}-\d{2}$/;

export function localToday(now = new Date()): string {
  const p = (n: number) => String(n).padStart(2, "0");
  return `${now.getFullYear()}-${p(now.getMonth() + 1)}-${p(now.getDate())}`;
}

/** One calendar year later. February 29 lands on February 28. */
export function addYear(day: string): string {
  if (!DAY.test(day)) return "";
  const [year, month, date] = day.split("-").map(Number);
  const anniversary = new Date(year + 1, month - 1, date);
  if (anniversary.getMonth() !== month - 1) return localToday(new Date(year + 1, month, 0));
  return localToday(anniversary);
}

/** Review date limits. ``min`` is after today, and also after the registration day. */
export function reviewBounds(today: string, since = today): { min: string; max: string } {
  const tomorrow = dayAfter(today);
  const afterSince = dayAfter(since);
  return { min: afterSince > tomorrow ? afterSince : tomorrow, max: addYear(today) };
}

/** Empty when 挂起 may be saved. The server sets the registration day to today. */
export function suspendProblem(input: { reason: string; until: string; note: string }, today: string): string {
  if (!HOLD_REASONS.includes(input.reason as HoldReason)) return "请选择原因。";
  if (!DAY.test(input.until)) return "复核日期要选一天。";
  if (input.until <= today || input.until > addYear(today)) return "复核日期须晚于今天，且不超过一年。";
  if (input.note.length > 200) return "备注最多 200 字。";
  return "";
}

/** Empty when a change of the review date and the note may be saved. */
export function editProblem(since: string, until: string, note: string, today: string): string {
  if (!DAY.test(until)) return "复核日期要选一天。";
  if (until <= today || until > addYear(today)) return "复核日期须晚于今天，且不超过一年。";
  if (until <= since) return "复核日期须晚于登记日期。";
  if (note.length > 200) return "备注最多 200 字。";
  return "";
}

const HOLD_SEVERITY = new Set(["P0", "P1", "P2"]);

/** P0–P2 only. A row already in 已挂起, and a recovered row, have no second button. */
export function showHoldButton(admin: boolean, kind: string, severity: string | null | undefined): boolean {
  return admin && kind !== "held" && kind !== "resolved" && HOLD_SEVERITY.has(severity ?? "");
}

/** The day after ``day``. */
export function dayAfter(day: string): string {
  if (!DAY.test(day)) return "";
  const [year, month, date] = day.split("-").map(Number);
  return localToday(new Date(year, month - 1, date + 1));
}

export function holdFailureText(code: string, message?: string): string {
  if (message) return message;
  const known: Record<string, string> = {
    network: "连不上登录服务，请稍后再试。",
    too_many: `${TOO_MANY}。`,
    forbidden: "只有管理员能挂起风险。",
    bad_value: "填写的内容不能保存，请检查原因和复核日期。",
    unknown_device: "这台设备不在设备清单里。",
    unknown_hold: "这条挂起已经不在清单里，请刷新。",
    damaged: "挂起清单文件有问题，没有覆盖原文件。",
    unavailable: "挂起清单暂时不可用。",
    unauthorized: "登录已失效，请重新登录。",
  };
  return known[code] ?? "没有成功，请刷新页面后重试。";
}

/** The sentence to show, plus any file errors the server sent back. */
export function explained(code: string, message?: string, errors?: string[]): string {
  const text = holdFailureText(code, message);
  const extra = (errors ?? []).map((item) => item.trim()).filter(Boolean).join("；");
  return extra && !text.includes(extra) ? `${text} ${extra}` : text;
}
