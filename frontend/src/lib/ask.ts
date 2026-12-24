/**
 * LAN-209: cockpit Q&A page logic. Pure, no React.
 * The service is a separate process (/api/qa/*); without it the page says so and the rest
 * of the cockpit is unaffected.
 */
import { TOO_MANY } from "./words.ts";

export interface QaStatus {
  enabled: boolean;
  /** LAN-218: the account decides, there is no passcode. */
  accounts?: boolean;
  passcode_required: boolean;
  passcode_set: boolean;
  signed_in: boolean;
  model_online: boolean | null;
}

export interface QaAnswer {
  status: "answered" | "refused" | "no_data" | "uncertain" | "offline" | "unavailable";
  code: string;
  text: string;
  sources: { title: string; kind: string; ref: string }[];
  commands: { device_id: string; hostname?: string; command: string }[];
  day: string | null;
}

export interface QaJob {
  id: string;
  state: "queued" | "thinking" | "done";
  answer?: QaAnswer;
}

/** A failed call: HTTP status (0 = no answer at all) and the service's error code. */
export interface QaFailure {
  status: number;
  code: string;
  remaining?: number;
  /** Server sentence, when it sent one. Hold writes use this. */
  message?: string;
  errors?: string[];
}

export interface Turn {
  key: number;
  question: string;
  /** "sending" until the service has taken the question. */
  state: "sending" | QaJob["state"] | "lost";
  id?: string;
  answer?: QaAnswer;
  /** Why the question was not taken or its answer was lost. */
  problem?: string;
}

export const MAX_QUESTION = 300;
export const AI_LABEL = "AI 解读 · 仅供参考 · 本地模型";

export const EXAMPLES = [
  "今天哪些设备有风险？",
  "CPU 使用率最高的是哪几台？",
  "风险等级 P1 和 P2 有什么区别？",
  "为什么采集只用只读账号？",
];

export type PageMode = "loading" | "off" | "no_passcode" | "login" | "not_allowed" | "ready";

export function pageMode(status: QaStatus | null, failed: boolean): PageMode {
  if (failed) return "off";
  if (!status) return "loading";
  if (!status.enabled) return "off";
  if (status.accounts && !status.signed_in) return "not_allowed";
  if (!status.passcode_set) return "no_passcode";
  return status.signed_in ? "ready" : "login";
}

export interface Badge {
  text: string;
  /** Status colour key for the pill. */
  tone: "healthy" | "info" | "medium" | "warning" | "not_run";
  busy: boolean;
}

const DONE: Record<QaAnswer["status"], Badge> = {
  answered: { text: "已回答", tone: "healthy", busy: false },
  refused: { text: "不回答", tone: "not_run", busy: false },
  no_data: { text: "无数据", tone: "not_run", busy: false },
  uncertain: { text: "答不准", tone: "medium", busy: false },
  offline: { text: "本地模型不在线", tone: "warning", busy: false },
  unavailable: { text: "暂不可用", tone: "warning", busy: false },
};

export function turnBadge(turn: Turn): Badge {
  if (turn.state === "lost") return { text: "未完成", tone: "warning", busy: false };
  if (turn.state === "done" && turn.answer) return DONE[turn.answer.status] ?? DONE.unavailable;
  if (turn.state === "thinking") return { text: "思考中", tone: "info", busy: true };
  return { text: "排队中", tone: "info", busy: true };
}

/** Only a model-written answer carries the AI label; refusals and 「无数据」 are fixed texts. */
export function isModelText(turn: Turn): boolean {
  return turn.answer?.status === "answered";
}

/** Why the state of the service could not be read. */
export function statusProblem(f: QaFailure): string {
  return f.status === 429 ? `${TOO_MANY}。` : "问答服务没有响应，其它页面不受影响。";
}

export function askProblem(f: QaFailure): string {
  if (f.code === "ask_off") return "您的账号现在不能使用问答，请找管理员开通。";
  if (f.status === 403) return "登录已过期，请重新输入问答口令。";
  if (f.code === "pending") return "还有问题没答完，等前面的答完再问。";
  if (f.code === "rate") return "问得太快了，请过几分钟再问。";
  if (f.status === 429) return `${TOO_MANY}。`;
  if (f.code === "unknown_id") return "问答服务重启过，这题没有答完，请再问一次。";
  return "问答服务没有响应，请稍后再试。";
}

export function loginProblem(f: QaFailure): string {
  if (f.code === "wrong") return f.remaining ? `口令不对，还可以试 ${f.remaining} 次。` : "口令不对。";
  if (f.code === "locked") return "输错次数太多，已锁定，请 1 小时后再试。";
  if (f.code === "paused") return "登录暂停，请稍后再试。";
  if (f.status === 429) return `${TOO_MANY}。`;
  return "问答服务没有响应，请稍后再试。";
}
