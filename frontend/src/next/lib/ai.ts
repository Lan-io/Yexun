/** LAN-244: what the 「AI 解读」 box of the overview says. Pure. The text of an answer is the model's, unchanged. */
import type { AssistBriefing, AssistPayload } from "../../api/types";
import { progressView, skipReason, type AssistRun, type ProgressView } from "../../lib/assistRun.ts";
import { monthDay } from "./dates.ts";

/** Daily start of AI-OM-assist (docs/assist.md); the longest pass takes about an hour. */
const START = 13 * 60;
const SETTLED = START + 60;

export interface AiView {
  /** AI 解读 is in use here, or has something to show. */
  show: boolean;
  answer: AssistBriefing | null;
  /** 「今日 13:06」 beside the title of an answer. */
  stamp: string;
  /** One sentence in place of an answer. */
  note: string;
  /** Live queue progress while an administrator watches a running pass (LAN-289). */
  progress: ProgressView | null;
  /** Administrators, on the newest night only. */
  canRun: boolean;
}

export interface AiInput {
  hasReport: boolean;
  /** The report may still come. */
  open: boolean;
  lastNight: boolean;
  word: string;
  admin: boolean;
  assist: AssistPayload | null;
  run: AssistRun | null;
  /** Taipei date and minutes since midnight. */
  today: string;
  minutes: number;
}

/** "2026-12-23T13:06:20" → 「今日 13:06」, or the date when it is another day. The server writes Taipei time. */
export function stampText(iso: string | null | undefined, today: string): string {
  const found = /^(\d{4}-\d{2}-\d{2})T(\d{2}:\d{2})/.exec(iso ?? "");
  if (!found) return "";
  return `${found[1] === today ? "今日" : monthDay(found[1])} ${found[2]}`;
}

function runNote(run: AssistRun, input: AiInput, briefing: AssistBriefing | undefined): string {
  if (run.state === "running") {
    const at = stampText(run.started_at, input.today).split(" ")[1];
    return at ? `运行中，${at} 开始。` : "运行中。";
  }
  const at = stampText(run.finished_at, input.today) || stampText(run.started_at, input.today);
  if (run.state === "finished" && at.startsWith("今日")) {
    if (run.result === "skipped") return `${at} 跳过，${skipReason(run.reason)}。`;
    if (run.result === "failed") return `${at} 失败，${run.reason === "interrupted" ? "运行中断" : "没有结果"}。`;
    if (briefing?.state === "failed") return `${at} 失败，回答未通过检查。`;
    return `${at} 已运行，没有${input.word}的解读。`;
  }
  return input.minutes < START + 10 ? "今日 13:00 运行，尚无结果。" : "今日 13:00 没有运行。";
}

export function aiView(input: AiInput): AiView {
  const { assist, run, admin } = input;
  const briefing = assist?.briefing;
  const answer = briefing?.state === "done" && briefing.summary ? briefing : null;
  const usable = admin && run !== null && run.enabled;
  const canRun = usable && input.lastNight && input.hasReport;
  const view: AiView = {
    show: Boolean(answer || assist?.configured || (briefing && briefing.state !== "none") || usable),
    answer,
    stamp: answer ? stampText(answer.finished_at, input.today) : "",
    note: "",
    progress: canRun ? progressView(run) : null,
    canRun,
  };
  if (answer) return view;
  if (!input.hasReport) view.note = input.open ? "日批进行中，没有解读。" : `${input.word}简报未生成，没有解读。`;
  else if (!input.lastNight) view.note = briefing?.state === "failed" ? "解读失败，没有结果。" : "没有解读。";
  else if (usable && run) view.note = runNote(run, input, briefing);
  else view.note = briefing?.state !== "failed" && input.minutes < SETTLED ? "今日 13:00 后显示。" : "今日没有解读。";
  return view;
}
