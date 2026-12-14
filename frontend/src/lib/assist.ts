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
  none: "尚未排队：当天简报生成后，白天任务会排队解读",
};

interface Section {
  state: AssistState;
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
    note: b.state === "none" ? none : (STATE_NOTE[b.state] ?? none),
  };
}

export function assistView(p: AssistPayload | null | undefined): AssistView {
  if (!p) return { show: false, tone: "muted", head: "", note: "" };
  return sectionView(p, p.briefing, Boolean(p.briefing.summary), STATE_NOTE.none);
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
