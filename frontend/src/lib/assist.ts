import type { AssistPayload, AssistState } from "../api/types";

/**
 * LAN-192: what the 「AI 解读」 block shows. Pure. The text is always rendered as
 * plain text (React text nodes), never as HTML or Markdown.
 */
export interface AssistView {
  show: boolean;
  /** "ai" for an answer, "wait" for queued, "muted" otherwise. */
  tone: "ai" | "wait" | "muted";
  head: string;
  note: string;
}

const STATE_NOTE: Record<string, string> = {
  queued: "排队中：模型机连上后自动解读",
  failed: "解读失败：回答未通过程序检查或多次请求失败，未保留回答",
  expired: "已过期：7 天内未能解读",
  none: "尚未排队：下次运行解读任务时会排队解读",
};

/** Queued again after a try: the model host was there, so "once it is there" would be wrong. */
const TRIED = "上次没有成功，下次运行时再解读";

interface Section {
  state: AssistState;
  last_error?: string | null;
  model?: string | null;
}

function sectionView(p: AssistPayload, b: Section | undefined, hasAnswer: boolean, none: string): AssistView {
  const hidden: AssistView = { show: false, tone: "muted", head: "", note: "" };
  if (!b) return hidden;
  if (b.state === "done" && hasAnswer) {
    return { show: true, tone: "ai", head: b.model ? `${p.label} · ${b.model}` : p.label, note: "" };
  }
  // Assist not in use on this data root: show nothing rather than an empty slot.
  if (!p.configured && b.state === "none") return hidden;
  return {
    show: true,
    tone: b.state === "queued" ? "wait" : "muted",
    head: p.label,
    note: b.state === "none" ? none : b.state === "queued" && b.last_error ? TRIED : (STATE_NOTE[b.state] ?? none),
  };
}

export function assistView(p: AssistPayload | null | undefined): AssistView {
  if (!p) return { show: false, tone: "muted", head: "", note: "" };
  return sectionView(p, p.briefing, Boolean(p.briefing.summary), STATE_NOTE.none);
}

/**
 * LAN-224: the first sentence is the conclusion and gets its own line. Only full-width
 * sentence ends and line breaks split, so "85.5%" or an address never does.
 */
export function splitLead(summary: string | undefined): { lead: string; rest: string } {
  const text = (summary ?? "").trim();
  const m = /^[^。！？\n]*(?:[。！？]+[”」』）]*|\n)/.exec(text);
  if (!m) return { lead: text, rest: "" };
  return { lead: m[0].trim(), rest: text.slice(m[0].length).trim() };
}

/** The brief's source line when no model commentary is shown (LAN-201). */
export const RULE_SOURCE = "规则引擎 · 不调用模型";

/**
 * LAN-201: source line under the brief. With a model answer shown above it, the line says the
 * rule engine judged and a local model explained; otherwise it stays the rule-engine line.
 * ``model`` is the host's display name from the server (never the model file name).
 */
export function briefSource(p: AssistPayload | null | undefined): string {
  if (!p || assistView(p).tone !== "ai") return RULE_SOURCE;
  return `规则研判 + ${p.briefing.model || "本地模型"}解读`;
}

/** LAN-193: the log triage panel on the risk ledger. Nothing queued that day → hidden. */
export function logsView(p: AssistPayload | null | undefined): AssistView {
  if (!p || !p.logs) return { show: false, tone: "muted", head: "", note: "" };
  const v = sectionView(p, p.logs, Boolean(p.logs.summary), "");
  // No unrecognised log lines that day means nothing was queued: no panel.
  return v.show && p.logs.state === "none" ? { ...v, show: false } : v;
}

/**
 * LAN-195: config-level commentary (config change, baseline). These run only on a model
 * host that accepts the config level; until then nothing is queued and nothing is shown.
 */
export function configChangeView(p: AssistPayload | null | undefined, deviceId: string): AssistView {
  const c = p?.config_changes?.[deviceId];
  if (!p || !c) return { show: false, tone: "muted", head: "", note: "" };
  const v = sectionView(p, c, Boolean(c.summary), "");
  return v.show && c.state === "none" ? { ...v, show: false } : v;
}

export function baselineAssistView(p: AssistPayload | null | undefined): AssistView {
  if (!p || !p.baseline) return { show: false, tone: "muted", head: "", note: "" };
  const v = sectionView(p, p.baseline, Boolean(p.baseline.summary), "");
  return v.show && p.baseline.state === "none" ? { ...v, show: false } : v;
}

/** LAN-199: key of a risk row in ``fault_guides`` (the server uses the same). */
export function faultGuideKey(deviceId: string, code: string | undefined): string {
  return `${deviceId}::${code ?? ""}`;
}

/**
 * LAN-199: the fault guidance card under one risk row. Never queued → hidden; queued,
 * failed or expired → a one-line note; an answer made on an earlier day says so.
 */
export function faultGuideView(
  p: AssistPayload | null | undefined,
  deviceId: string,
  code: string | undefined,
): AssistView & { since: string } {
  const hidden = { show: false, tone: "muted" as const, head: "", note: "", since: "" };
  const g = p?.fault_guides?.[faultGuideKey(deviceId, code)];
  if (!p || !g) return hidden;
  const v = sectionView(p, g, Boolean(g.causes?.length && g.steps?.length), "");
  if (!v.show || g.state === "none") return hidden;
  const since = v.tone === "ai" && g.from_day && g.from_day !== p.day ? `${g.from_day} 生成，风险未变` : "";
  return { ...v, since };
}
