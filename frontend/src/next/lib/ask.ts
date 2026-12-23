/** LAN-248: how one question reads in the new cockpit. Pure. The words of the states are those of LAN-209. */
import { turnBadge, type QaAnswer, type Turn } from "../../lib/ask.ts";

/** Faint: nothing went wrong, there is just no answer. Bad: it did not get as far as an answer. */
const TONE: Partial<Record<QaAnswer["status"], "bad" | "end">> = {
  refused: "end",
  no_data: "end",
  offline: "bad",
  unavailable: "bad",
};

export function turnState(turn: Turn): { text: string; tone?: "bad" | "end"; busy: boolean } {
  const { text, busy } = turnBadge(turn);
  if (turn.state === "lost") return { text, tone: "bad", busy };
  return { text, tone: turn.answer && TONE[turn.answer.status], busy };
}

/** 「拂晓简报、挂起清单」: each source once, with where it is on hover. */
export function sourcesOf(answer: QaAnswer): { title: string; refs: string }[] {
  const refs = new Map<string, Set<string>>();
  for (const { title, ref } of answer.sources) refs.set(title, (refs.get(title) ?? new Set()).add(ref));
  return [...refs].map(([title, set]) => ({ title, refs: [...set].filter(Boolean).join("，") }));
}

/** The state beside the question already says 「无数据」; the fixed texts of the service start with it again. */
export function textOf(answer: QaAnswer): string {
  return answer.status === "no_data" ? answer.text.replace(/^无数据[：:]\s*/, "") : answer.text;
}
