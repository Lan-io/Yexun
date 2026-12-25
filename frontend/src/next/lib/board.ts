/** LAN-256: the panels of the overview as data. Pure; every number is one the API gave. */
import type { FleetPayload, PipelinePayload } from "../../api/types";
import { axisOf, deviceRows, isTonight, ROUND_NAME, ROUNDS, roundTimes, stagesOf, type AiInput, type Round, type Stage } from "./collect.ts";
import type { HistoryNight } from "./history.ts";
import { GROUPS, holdText, rank, replacedText, type FleetRow, type Group, type RiskLine } from "./overview.ts";
import { clock, secondsBetween, stampSeconds } from "./units.ts";

// ------------------------------------------------------------------ load of every device

export type Metric = "cpu" | "memory" | "temperature";
export const METRICS: [Metric, string, string][] = [
  ["cpu", "CPU", "%"],
  ["memory", "内存", "%"],
  ["temperature", "温度", "°C"],
];

export interface Load {
  id: string;
  name: string;
  values: Record<Metric, number | null>;
  /** Metrics a risk of the night is about; a held one does not count. */
  hot: Record<Metric, boolean>;
  failed: boolean;
}

const CODE: Record<Metric, RegExp> = { cpu: /^cpu_/, memory: /^mem/, temperature: /^temp/ };
const number = (value: number | null | undefined): number | null => (typeof value === "number" && Number.isFinite(value) ? value : null);

/** By number, so a device keeps its column from night to night. */
export function loadsOf(rows: readonly FleetRow[]): Load[] {
  return rows
    .filter((row) => row.card.enabled !== false)
    .map((row): Load => {
      const hot = (metric: Metric) => row.lines.some((line) => isHot(line) && CODE[metric].test(line.row.code ?? ""));
      const read = (value: number | null | undefined) => (row.measured ? number(value) : null);
      return {
        id: row.id,
        name: row.name,
        values: { cpu: read(row.card.cpu), memory: read(row.card.memory), temperature: read(row.card.temperature?.max_c) },
        hot: { cpu: hot("cpu"), memory: hot("memory"), temperature: hot("temperature") },
        failed: row.failed,
      };
    })
    .sort((a, b) => a.id.localeCompare(b.id));
}

export function highest(loads: readonly Load[], metric: Metric): Load | null {
  return loads.reduce<Load | null>((top, load) => ((load.values[metric] ?? -1) > (top?.values[metric] ?? -1) ? load : top), null);
}

// ------------------------------------------------------------------ figures over the nights

/** 「+4 个百分点，较前一夜」. */
export function changeText(now: number | null | undefined, before: number | null | undefined, unit: string): string {
  if (typeof now !== "number" || typeof before !== "number") return "";
  const step = Math.round(now) - Math.round(before);
  return step ? `${step > 0 ? "+" : "−"}${Math.abs(step)}${unit}，较前一夜` : "与前一夜持平";
}

export const changedCount = (night: HistoryNight | undefined): number | null => (night?.hasReport ? number(night.point.counts?.backup_changed) : null);

/** Bottom and top of a small curve: its own range, with as much again below, so a small step does not look like a jump. */
export function curveRange(values: readonly (number | null)[]): [low: number, high: number] {
  const known = values.filter((value): value is number => value !== null);
  if (!known.length) return [0, 1];
  const [low, high] = [Math.min(...known), Math.max(...known)];
  const room = Math.max(high - low, high * 0.08, 1);
  return [Math.max(0, low - room), high + room * 0.2];
}

// ------------------------------------------------------------------ list of devices

/** A line of the list on the left: what is urgent about the device in one row. */
export const mainLine = (row: FleetRow): RiskLine | undefined => row.lines.find((line) => !line.held) ?? row.lines[0];

/** Orange: a risk of the night that is still to be handled. */
export const isHot = (line: Pick<RiskLine, "held" | "level">): boolean => !line.held && rank(line.level) < 3;

/** What is said once about how long a risk is there: on hold, new, or for how many nights. */
export function ageText(line: RiskLine, word: string): string {
  if (line.hold && (line.held || line.due)) return `${line.due ? "挂起已到期" : "已挂起"}：${holdText(line.hold)}`;
  if (line.fresh) return [`${word}新增`, replacedText(line)].filter(Boolean).join("，");
  const ports = line.addedPorts ? `${word}新增 ${line.addedPorts} 个端口` : "";
  return [line.days === null ? "" : `已持续 ${line.days} 夜`, ports].filter(Boolean).join("，");
}

/** The device shown first: the most urgent one there is something to see of, a failed one only when it is alone. */
export const firstRow = (rows: readonly FleetRow[]): FleetRow | undefined => rows.find((row) => row.group === rows[0]?.group && row.measured) ?? rows[0];

export const countsOf = (rows: readonly FleetRow[]): [Group, number][] => GROUPS.map((group) => [group, rows.filter((row) => row.group === group).length]);

// ------------------------------------------------------------------ the run of the night

export interface Bar {
  key: string;
  id: string;
  name: string;
  round: Round;
  seconds: number;
  /** End of the session since the start of the first round; null when it left no time. */
  end: number | null;
  failed: boolean;
  why: string;
}

export interface Run {
  bars: Bar[];
  /** Length of the longest session. */
  most: number;
  /** From the start of the first session to the end of the last one, with the pause between the rounds. */
  span: number | null;
  /** Clock time at which the last session ended. */
  last: string;
  /** Both rounds have an end: only then is it the end of the collection. */
  ended: boolean;
  slowest: Bar | null;
  failed: Bar[];
}

/** When a round ended, or in what state it was left: running, stopped, without a record. */
export function roundEnd(fleet: FleetPayload, pipeline: PipelinePayload | null, round: Round): { at: string; state: string } {
  const stage = batchStages(fleet, pipeline)[ROUNDS.indexOf(round)];
  const at = clock(roundTimes(fleet, round, pipeline).end);
  // A round that was stopped has an end too, and is not done.
  return { at: at && !stage.fault && (stage.dot === "done" || stage.dot === "part") ? at : "", state: stage.state };
}

/** What a round that did not finish leaves to say, for the first of them; empty when both did. */
export function openRound(fleet: FleetPayload, pipeline: PipelinePayload | null): string {
  const round = ROUNDS.find((item) => !roundEnd(fleet, pipeline, item).at);
  return round ? `${ROUND_NAME[round]}${roundEnd(fleet, pipeline, round).state}` : "";
}

/** Length of both rounds together. Of one alone it says so: the sum would look like a quick night. */
export function lengthOf(fleet: FleetPayload, pipeline: PipelinePayload | null): { seconds: number | null; both: boolean; note: string } {
  const known = ROUNDS.filter((round) => typeof fleet.runs[round]?.duration_s === "number" && roundEnd(fleet, pipeline, round).at);
  const seconds = known.length ? known.reduce((sum, round) => sum + (fleet.runs[round]?.duration_s ?? 0), 0) : null;
  const both = known.length === ROUNDS.length;
  const open = openRound(fleet, pipeline);
  return { seconds, both, note: both ? "" : seconds === null ? open || "没有用时记录" : [`只算${ROUND_NAME[known[0]]}`, open].filter(Boolean).join("，") };
}

/** Whether the last 30 nights are there; what is taken from them is said to be missing, not to be nothing. */
export type Trend = "ok" | "loading" | "missing";

/** 「最后一次会话 02:36:01」 as long as nobody can say that it was the last one. */
export const lastText = (run: Pick<Run, "last" | "ended">): string => (run.last ? (run.ended ? `${run.last} 采完` : `最后一次会话 ${run.last}`) : "");

/** Every session in the order it ran. */
export function runOf(fleet: FleetPayload, pipeline: PipelinePayload | null): Run {
  const rows = deviceRows(fleet, pipeline);
  const start = axisOf(fleet, "basic", pipeline)?.start ?? axisOf(fleet, "standard", pipeline)?.start ?? null;
  const bars = ROUNDS.flatMap((round) =>
    rows
      .filter((row) => row.sessions[round].seconds !== null)
      .map((row) => ({ row, from: stampSeconds(row.card.collect[round]?.started_at), to: stampSeconds(row.card.collect[round]?.finished_at) }))
      .sort((a, b) => (a.from ?? Infinity) - (b.from ?? Infinity) || a.row.card.device_id.localeCompare(b.row.card.device_id))
      .map(({ row, to }): Bar => ({
        key: `${round} ${row.card.device_id}`,
        id: row.card.device_id,
        name: row.name,
        round,
        seconds: row.sessions[round].seconds ?? 0,
        end: to !== null && start !== null ? Math.max(0, to - start) : null,
        failed: row.sessions[round].state === "failed",
        why: row.sessions[round].why,
      })),
  );
  const ends = fleet.devices.flatMap((card) => ROUNDS.map((round) => card.collect[round]?.finished_at ?? "")).filter(Boolean);
  const good = bars.filter((bar) => !bar.failed);
  return {
    bars,
    most: Math.max(1, ...bars.map((bar) => bar.seconds)),
    span: bars.reduce<number | null>((most, bar) => (bar.end === null ? most : Math.max(most ?? 0, bar.end)), null),
    last: clock(ends.sort().at(-1)),
    ended: ROUNDS.every((round) => roundEnd(fleet, pipeline, round).at),
    slowest: good.length > 1 ? good.reduce((most, bar) => (bar.seconds > most.seconds ? bar : most)) : null,
    failed: bars.filter((bar) => bar.failed),
  };
}

export interface Step {
  name: string;
  /** Length in seconds; without one the state is written. */
  seconds: number | null;
  state: string;
  /** 「02:30 至 02:34」 or another line of the stage. */
  when: string;
  fault: boolean;
}

/** The four stages of the batch under the chart; the state is the API's, as on the collection page. */
export function stepsOf(stages: readonly Stage[], fleet: FleetPayload, pipeline: PipelinePayload | null): Step[] {
  return stages.slice(0, 4).map((stage, i): Step => {
    const own = pipeline && isTonight(pipeline, fleet.date) ? pipeline.stages[i] : undefined;
    const run = i < 2 ? fleet.runs[ROUNDS[i]] : null;
    const good = stage.dot === "done" || stage.dot === "part";
    const seconds =
      i < 2 && run?.started_at && run?.finished_at
        ? typeof run.duration_s === "number"
          ? run.duration_s
          : secondsBetween(run.started_at, run.finished_at)
        : own
          ? secondsBetween(own.started_at, own.finished_at)
          : secondsBetween(run?.started_at, run?.finished_at);
    return {
      name: stage.name,
      seconds: good ? seconds : null,
      state: stage.state,
      // The length stands above it, so the clock times need no seconds.
      when: (stage.lines.find((line) => !line.startsWith("用时")) ?? "").replace(/^(\d\d:\d\d):\d\d 至 (\d\d:\d\d):\d\d$/, (_, from, to) => (from === to ? from : `${from} 至 ${to}`)),
      fault: stage.fault ?? false,
    };
  });
}

/** 「昨夜的巡检 02:41 完成，拂晓简报和登记表已生成。」 What is running or went wrong is said by `batchNotice`. */
export function leadText(fleet: FleetPayload, pipeline: PipelinePayload | null, word: string): string {
  const [basic, standard] = ROUNDS.map((round) => roundEnd(fleet, pipeline, round));
  const one = ({ at, state }: { at: string; state: string }) => (at ? ` ${at.slice(0, 5)} 完成` : state);
  const files: [string, boolean][] = [
    ["拂晓简报", fleet.analysis !== null],
    ["登记表", batchStages(fleet, pipeline)[3]?.dot === "done"],
  ];
  const made = files.filter(([, there]) => there).map(([name]) => name);
  const missing = files.filter(([, there]) => !there).map(([name]) => name);
  const parts = [
    basic.at && standard.at
      ? `${word}的巡检 ${standard.at.slice(0, 5)} 完成`
      : !basic.at && basic.state === standard.state
        ? `${word}的两次巡检${basic.state}`
        : `${word}的${ROUND_NAME.basic}${one(basic)}，${ROUND_NAME.standard}${one(standard)}`,
    made.length ? `${made.join("和")}已生成` : "",
    missing.length ? `${missing.join("和")}未生成` : "",
  ];
  return `${parts.filter(Boolean).join("，")}。`;
}

// ``stagesOf`` also words the AI pass, which has a panel of its own here.
const NO_AI: AiInput = { date: "", lastNight: false, hasReport: false, assist: null, run: null, today: "", minutes: 0 };
export const batchStages = (fleet: FleetPayload, pipeline: PipelinePayload | null): Stage[] => stagesOf(fleet, pipeline, NO_AI).slice(0, 4);

export const roundText = (bar: Bar): string => `${ROUND_NAME[bar.round]} ${Math.round(bar.seconds)} 秒${bar.failed ? `，${bar.why}` : ""}`;
