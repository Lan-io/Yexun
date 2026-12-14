import type { PipelinePayload, PipelineStage, PipelineStageState } from "../api/types";

/** LAN-110: copy for the overview "今晚流水线" strip. Pure; the API decides every state. */

export const PIPELINE_STAGE_NAME: Record<PipelineStage["stage"], string> = {
  basic: "基础巡检",
  standard: "标准巡检",
  report: "拂晓简报",
  registration: "登记表 · 索引",
};

export const PIPELINE_STATE_LABEL: Record<PipelineStageState, string> = {
  complete: "完成",
  pending: "未到点",
  running: "运行中",
  skipped: "跳过",
  failed: "失败",
  blocked: "受阻",
  missing: "未运行",
  ambiguous: "含糊",
  waiting: "等锁中",
};

const REASON_LABEL: Record<string, string> = {
  pipeline_busy: "锁被占用",
  lock_error: "锁打不开",
  wait_timeout: "等锁超时",
  timeout: "已终止，锁已释放",
  wait_without_outcome: "等锁中断",
  acquired_without_start: "拿到锁后未启动",
  skip_lock: "锁被占用",
  start_without_exit: "有开始无结束",
  not_run: "过点未启动",
  log_unreadable: "日志读不出",
  exit_unreadable: "退出码读不出",
  collection_incomplete: "上游采集未完成",
  collection_ambiguous: "上游采集含糊",
  report_incomplete: "上游简报未完成",
  report_ambiguous: "上游简报含糊",
  meta_without_summary: "有 meta 无 summary",
  finished_without_summary: "结束但无 summary",
  duplicate_start: "重复启动",
  report_not_current: "简报不是最新",
  registration_not_current: "登记 / 索引不是最新",
  exit_summary_conflict: "退出码与 summary 不符",
  index_unreadable: "索引读不出",
};

export type PipelineTone = "ok" | "wait" | "bad" | "muted";

const STATE_TONE: Record<PipelineStageState, PipelineTone> = {
  complete: "ok",
  pending: "wait",
  running: "wait",
  skipped: "bad",
  failed: "bad",
  blocked: "bad",
  missing: "bad",
  ambiguous: "bad",
  waiting: "wait",
};

export function stageTone(row: PipelineStage): PipelineTone {
  return STATE_TONE[row.state] ?? "bad";
}

/** Whole minutes, rounded up, for a lock wait in seconds (LAN-186). */
export function waitMinutes(seconds: number): number {
  return Math.max(1, Math.ceil(seconds / 60));
}

/**
 * Time label for one stage. In sequential mode (LAN-196) only basic has a clock
 * time; the later stages start when the previous one ends.
 */
export function stageDue(p: PipelinePayload, row: PipelineStage): string {
  if (p.mode === "sequential" && row.stage !== "basic") return "随后";
  return row.due;
}

/** Short state word for one stage chip. */
export function stageLabel(row: PipelineStage): string {
  if (row.state === "pending" && row.reason === "starting") return "待启动";
  if (row.state === "pending" && row.reason === "queued") return "排队中";
  if (row.state === "running" && row.reason === "nightly_started") return "启动中";
  if (row.state === "complete" && row.lock_wait_s) return `完成 · 等锁 ${waitMinutes(row.lock_wait_s)} 分`;
  if (row.state === "failed" && row.reason === "timeout") return "超时";
  return PIPELINE_STATE_LABEL[row.state] ?? row.state;
}

/** Why a stage is not complete, in words; "" when complete or not yet due. */
export function stageReason(row: PipelineStage): string {
  if (row.state === "complete" || row.state === "pending" || row.state === "running" || row.state === "waiting") return "";
  const exit = /^exit_(\d+)$/.exec(row.reason);
  if (exit) return `退出码 ${exit[1]}`;
  return REASON_LABEL[row.reason] ?? row.reason;
}

export interface PipelineSummary {
  /** "4/4", or "—" when there is no pipeline record. */
  count: string;
  tone: PipelineTone;
  headline: string;
  /** Problem stages, one line each, only when level is alert. */
  problems: string[];
}

const UNAVAILABLE: Record<string, string> = {
  demo_root: "无数据：演示数据不含日批日志",
  no_logs: "无数据：数据根没有 logs/",
  logs_unreadable: "无数据：驾驶舱账户读不了 logs/",
};

export function pipelineSummary(p: PipelinePayload): PipelineSummary {
  if (!p.available) {
    return {
      count: "—",
      tone: p.reason === "logs_unreadable" ? "bad" : "muted",
      headline: UNAVAILABLE[p.reason ?? ""] ?? "无数据",
      problems: [],
    };
  }
  const count = `${p.complete_count ?? 0}/${p.total}`;
  if (p.level === "ok") {
    return { count, tone: "ok", headline: "四段均已完成", problems: [] };
  }
  if (p.level === "alert") {
    const problems = p.stages
      .filter((row) => stageTone(row) === "bad")
      .map((row) => {
        const why = stageReason(row);
        return `${stageDue(p, row)} ${PIPELINE_STAGE_NAME[row.stage]} ${stageLabel(row)}${why ? `（${why}）` : ""}`;
      });
    return { count, tone: "bad", headline: "有阶段未完成，需人工处置", problems };
  }
  const running = p.stages.find((row) => row.state === "running");
  if (running) {
    return { count, tone: "wait", headline: `${PIPELINE_STAGE_NAME[running.stage]}运行中`, problems: [] };
  }
  const waiting = p.stages.find((row) => row.state === "waiting");
  if (waiting) {
    return { count, tone: "wait", headline: `${PIPELINE_STAGE_NAME[waiting.stage]}等待上一段释放锁`, problems: [] };
  }
  const next = p.stages.find((row) => row.state === "pending");
  const nextText = next
    ? p.mode === "sequential" && next.stage !== "basic"
      ? `下一段 ${PIPELINE_STAGE_NAME[next.stage]}（顺序执行）`
      : `下一段 ${next.due} ${PIPELINE_STAGE_NAME[next.stage]}`
    : "进行中";
  return {
    count,
    tone: "wait",
    headline: nextText,
    problems: [],
  };
}
