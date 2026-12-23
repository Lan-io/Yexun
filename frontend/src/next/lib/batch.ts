/** LAN-244: tonight's batch as one line under the top bar, and which night the page opens on. Pure. */
import type { DayRow, PipelinePayload, PipelineStage } from "../../api/types";
import { stageLabel, stageReason, stageTone } from "../../lib/pipeline.ts";
import { monthDay } from "./dates.ts";

const STAGE: Record<PipelineStage["stage"], string> = {
  basic: "基础巡检",
  standard: "标准巡检",
  report: "拂晓简报",
  registration: "登记表与索引",
};

export interface BatchNotice {
  tone: "go" | "bad";
  text: string;
}

const clock = (stamp: string | null): string => /T?(\d{2}:\d{2}:\d{2})/.exec(stamp ?? "")?.[1] ?? "";

function problemText(row: PipelineStage): string {
  const why = stageReason(row);
  if (row.state === "missing") return `${STAGE[row.stage]}未运行，${why}${row.stage === "basic" ? `，应在 ${row.due} 启动` : ""}。`;
  const at = clock(row.finished_at ?? row.last_skip_at ?? row.started_at);
  return `${STAGE[row.stage]}${at ? ` ${at} ` : ""}${stageLabel(row)}${why ? `，${why}` : ""}。`;
}

/** Nothing on a quiet night, and nothing on an older night: the state is tonight's only. */
export function batchNotice(p: PipelinePayload | null, shown: string, latest: string | null): BatchNotice | null {
  if (!p?.available || (shown !== p.day && shown !== latest)) return null;
  const bad = p.stages.find((row) => stageTone(row) === "bad");
  if (bad) return { tone: "bad", text: problemText(bad) + (shown < p.day ? `当前显示 ${monthDay(shown)}。` : "") };
  const live = p.stages.find((row) => row.state === "running" || row.state === "waiting");
  if (!live && !p.nightly?.open) return null;
  const at = clock(live?.started_at ?? null);
  const what = live ? `：${STAGE[live.stage]}${stageLabel(live)}${at ? `，${at} 开始` : ""}` : "";
  return { tone: "go", text: `今夜日批进行中${what}。${shown < p.day ? `当前显示 ${monthDay(shown)}。` : ""}` };
}

/** Tonight's report will not come by itself any more: its stage failed, was skipped, blocked or never ran. */
export function reportOver(p: PipelinePayload | null, day: string): boolean {
  if (!p?.available || p.day !== day) return false;
  const report = p.stages.find((row) => row.stage === "report");
  return report !== undefined && stageTone(report) === "bad";
}

/** No report is to be waited for: it will not come, or the batch log cannot say (the night then speaks for itself). */
export function nothingToWaitFor(p: PipelinePayload | null, day: string): boolean {
  return !p?.available || reportOver(p, day);
}

/** Tonight's batch may still write the report of ``day``. */
export function batchOpen(p: PipelinePayload | null, day: string): boolean {
  return Boolean(p?.available && p.day === day && !reportOver(p, day) && p.stages.some((row) => row.stage === "report" && row.state !== "complete"));
}

type Day = Pick<DayRow, "date" | "data_present" | "has_analysis">;

/** Last night has data but no report yet: only the batch log can tell whether one is still coming. */
export function needsBatch(days: readonly Day[], today: string): boolean {
  return days.some((day) => day.date === today && day.data_present && !day.has_analysis);
}

/**
 * The night the page opens on: the newest one that is finished. A night without a report counts once
 * nothing more will come, so a failed report is seen in the morning; until then the last full night stays.
 */
export function newestNight(days: readonly Day[], today: string, over: boolean): string | null {
  let newest: string | null = null;
  for (const day of days) {
    const finished = day.has_analysis || (day.data_present && (day.date < today || (day.date === today && over)));
    if (finished && (newest === null || day.date > newest)) newest = day.date;
  }
  return newest;
}
