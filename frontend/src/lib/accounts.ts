/** LAN-217: words and small rules of the accounts page. Pure, no React. */
import { TOO_MANY } from "./words.ts";
import type { Role, Source } from "./access";

export interface AccountRow {
  username: string;
  display_name: string;
  role: Role;
  source: Source;
  can_ask: boolean;
  enabled: boolean;
  has_password: boolean;
  must_change: boolean;
  totp_on: boolean;
  created_at: number;
  last_login_at: number | null;
  locked_until: number | null;
  sessions: number;
}

export interface AccountsPayload {
  accounts: AccountRow[];
  radius: "none" | "off" | "on" | "damaged";
}

export interface AuditRow {
  id: number;
  at: number;
  kind: string;
  actor: string;
  target: string;
  ip: string;
  detail: Record<string, unknown>;
}

export interface AuditPayload {
  rows: AuditRow[];
  more: boolean;
}

export const ROLE_LABEL: Record<Role, string> = { viewer: "只读", admin: "管理员" };
export const SOURCE_LABEL: Record<Source, string> = { local: "本地密码", radius: "RADIUS" };

export const AUDIT_LABEL: Record<string, string> = {
  login_ok: "登录",
  login_fail: "登录失败",
  login_locked: "账号锁定",
  address_paused: "地址暂停",
  backup_password: "用备用密码登录",
  logout: "退出",
  kicked: "踢下线",
  account_created: "新建账号",
  account_updated: "修改账号",
  account_deleted: "删除账号",
  password_reset: "重置密码",
  password_changed: "本人改密码",
  totp_on: "开启双因素",
  totp_reset: "重置双因素",
  unlocked: "解锁",
  export: "下载",
  export_denied: "下载被拒",
  ask: "问答提问",
  hold_created: "挂起风险",
  hold_updated: "修改挂起",
  hold_restored: "提前恢复",
  assist_run: "手动运行 AI 解读",
};

/** Rows an administrator should notice. */
export const AUDIT_ALERT = new Set(["login_fail", "login_locked", "address_paused", "backup_password", "export_denied"]);

const PROBLEM: Record<string, string> = {
  network: "连不上登录服务，请稍后再试。",
  too_many: `${TOO_MANY}。`,
  forbidden: "只有管理员能做这件事。",
  own_account: "不能对自己的账号这样做，请让另一位管理员操作；改自己的密码用左下角的「改密码」。",
  last_admin: "至少要保留一个启用的、有本地密码的管理员。",
  exists: "这个用户名已经有了。",
  unknown_account: "这个账号已经不存在，请刷新。",
  bad_username: "用户名要 2–32 个字符，只能用字母、数字、点、横线、下划线，以字母或数字开头。",
  bad_display_name: "姓名要 1–32 个字符。",
  password_required: "本地密码登录的账号必须设密码。",
  password_short: "密码至少 12 个字符。",
  password_long: "密码最多 128 个字符。",
  password_simple: "密码里不同的字符太少。",
  password_username: "密码不能包含用户名。",
};

export function problemText(code: string): string {
  return PROBLEM[code] ?? "没有成功，请刷新页面后重试。";
}

/** "2026-12-18 14:05:09" in the viewer's time zone. */
export function when(at: number | null): string {
  if (at === null) return "从未";
  const d = new Date(at * 1000);
  const p = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}:${p(d.getSeconds())}`;
}

/** One state per account, the most pressing first; ``s`` is a status colour. */
export function accountState(a: AccountRow): { text: string; s: string } {
  if (!a.enabled) return { text: "已停用", s: "notrun" };
  if (a.locked_until !== null) return { text: "已锁定", s: "critical" };
  if (a.must_change && a.source === "local") return { text: "待改密码", s: "medium" };
  if (a.sessions > 0) return { text: "在线", s: "healthy" };
  return { text: "正常", s: "info" };
}

export function personText(name: string): string {
  if (name === "(command line)") return "本机命令行";
  if (name === "(unknown)") return "不存在的用户名";
  return name;
}

const RADIUS_WORD: Record<string, string> = {
  reject: "AAA 拒绝",
  down: "AAA 没有应答",
  error: "AAA 应答或设置有问题",
  off: "RADIUS 未开启",
};

const on = (value: unknown) => (value ? "开" : "关");

/** LAN-237: what became of one press of 「立即执行」; the row's kind already says what it was. */
const RUN_RESULT: Record<string, string> = {
  started: "已触发",
  busy: "已在运行，未启动",
  offline: "模型机离线，未启动",
  disabled: "未启用，未启动",
  start_failed: "计划任务没有启动",
  unavailable: "状态不可用，未启动",
  denied: "无权限，被拒绝",
  bad_request: "请求不合规，被拒绝",
};

/** The detail column: what changed or why it failed. Unknown keys are left out rather than shown raw. */
export function auditDetail(row: AuditRow): string {
  const d = row.detail;
  const parts: string[] = [];
  if (d.factor === "code") parts.push("验证码错误");
  if (typeof d.radius === "string") parts.push(RADIUS_WORD[d.radius.split(" ")[0]] ?? "AAA");
  else if (d.factor === "password") parts.push("密码错误或账号不可用");
  if (typeof d.seconds === "number") parts.push(`${Math.round(d.seconds / 60)} 分钟`);
  if (d.role === "viewer" || d.role === "admin") parts.push(`角色：${ROLE_LABEL[d.role]}`);
  if (d.source === "local" || d.source === "radius") parts.push(`登录方式：${SOURCE_LABEL[d.source]}`);
  if ("can_ask" in d) parts.push(`问答：${on(d.can_ask)}`);
  if ("enabled" in d) parts.push(d.enabled ? "启用" : "停用");
  if (typeof d.display_name === "string") parts.push(`姓名：${d.display_name}`);
  if (typeof d.sessions === "number") parts.push(`${d.sessions} 个登录`);
  if (row.kind === "assist_run" && typeof d.result === "string") parts.push(RUN_RESULT[d.result] ?? "结果未知");
  const before = holdText(d.before);
  const after = holdText(d.after);
  if (before && after && before !== after) parts.push(`${before} → ${after}`);
  else if (after) parts.push(after);
  else if (before) parts.push(before);
  return parts.join(" · ");
}

/** Reason, review date and note from one side of a hold audit. Other objects add nothing. */
function holdText(value: unknown): string {
  if (!value || typeof value !== "object") return "";
  const row = value as Record<string, unknown>;
  return [row.reason, row.until, row.note].filter((part) => typeof part === "string" && part).join(" ");
}

export type Draft = Pick<AccountRow, "display_name" | "role" | "source" | "can_ask" | "enabled">;

/** Only what differs from the stored account, so two administrators do not overwrite each other. */
export function changesOf(account: AccountRow, draft: Draft): Partial<Draft> {
  const keys: (keyof Draft)[] = ["display_name", "role", "source", "can_ask", "enabled"];
  return Object.fromEntries(keys.filter((k) => draft[k] !== account[k]).map((k) => [k, draft[k]]));
}

export function auditQuery(user: string, kind: string, before?: number): string {
  const q = new URLSearchParams();
  if (user) q.set("user", user);
  if (kind) q.set("kind", kind);
  if (before !== undefined) q.set("before", String(before));
  const text = q.toString();
  return text ? `audit?${text}` : "audit";
}
