import type { AssistPayload } from "../api/types";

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

export function assistView(p: AssistPayload | null | undefined): AssistView {
  const hidden: AssistView = { show: false, tone: "muted", head: "", note: "" };
  if (!p) return hidden;
  const b = p.briefing;
  if (b.state === "done" && b.summary) {
    return {
      show: true,
      tone: "ai",
      head: b.model ? `${p.label} · ${b.model}` : p.label,
      note: "",
    };
  }
  // Assist not in use on this data root: show nothing rather than an empty slot.
  if (!p.configured && b.state === "none") return hidden;
  return {
    show: true,
    tone: b.state === "queued" ? "wait" : "muted",
    head: p.label,
    note: STATE_NOTE[b.state] ?? STATE_NOTE.none,
  };
}
