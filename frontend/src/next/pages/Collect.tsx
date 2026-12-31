import { useMemo, useRef, useState, type CSSProperties } from "react";
import { Link } from "react-router";
import { api, useResource } from "../../api/client";
import type { AssistPayload, FleetPayload, PipelinePayload, QualityPayload, TimelinePayload } from "../../api/types";
import { pipelineSummary, stageDue } from "../../lib/pipeline";
import type { StepKey } from "../lib/arch";
import {
  axisOf,
  beforeText,
  byStart,
  collectFigure,
  collectHead,
  commandsText,
  deviceRows,
  isTonight,
  ROUND_NAME,
  ROUNDS,
  stagesOf,
  stored,
  ticksOf,
  type Axis,
  type BatchLog,
  type DeviceRow,
  type Session,
} from "../lib/collect";
import { taipeiMinutes, taipeiToday } from "../lib/dates";
import { newcomers } from "../lib/nights";
import { HOME } from "../lib/sections";
import { clock, durationText, sizeText } from "../lib/units";
import { Loading, Missing, reasonOf } from "../parts/Notes";
import { QualityPanel } from "../parts/QualityPanel";
import { StepIcon } from "../parts/StepIcon";
import { Table, type Column } from "../parts/Table";
import { useAssistRun } from "../parts/useAssistRun";
import { useEdgeLight } from "../parts/useEdgeLight";
import { useNext } from "../state";

/** LAN-247: how the night was collected: the five stages with their real times, and every session. */
export function Collect() {
  const { fleet } = useNext();
  if (fleet.error) return <Missing what="采集记录" error={fleet.error} onRetry={fleet.retry} />;
  if (!fleet.data) return <Loading what="采集记录" />;
  return <Night fleet={fleet.data} />;
}

const headline = (pipeline: PipelinePayload) => pipelineSummary(pipeline).headline.replace("无数据：", "");

function Night({ fleet }: { fleet: FleetPayload }) {
  const { access, batchError, demo, immutableDate, lastNight, link, pipeline, retryBatch, word } = useNext();
  const date = fleet.date;
  const poll = { poll: !immutableDate };
  const assist = useResource<AssistPayload>(api.assist(date), poll);
  const timeline = useResource<TimelinePayload>(api.timeline(date, 30), poll);
  const quality = useResource<QualityPayload>(api.quality(date), poll);
  const { run } = useAssistRun(access.admin && access.me !== null && lastNight);
  const rows = useMemo(() => {
    const unborn = newcomers(timeline.data?.end === date ? timeline.data : null);
    return deviceRows(fleet, pipeline).filter((row) => !(row.missed && unborn.has(row.card.device_id)));
  }, [fleet, pipeline, timeline.data, date]);
  const tonight = isTonight(pipeline, date);
  const answered = assist.data?.day === date ? assist.data : null;
  // Only the newest night has a batch log. While it is not there, that is said once, and no round is said to have left nothing.
  const asked = lastNight && !demo;
  const lost = !asked ? "" : batchError ? reasonOf(batchError) : pipeline?.reason === "logs_unreadable" ? headline(pipeline) : "";
  const log: BatchLog = lost ? "lost" : asked && !pipeline ? "reading" : "";
  const [again, setAgain] = useState(false);
  const stages = stagesOf(fleet, pipeline, {
    date,
    lastNight,
    hasReport: fleet.analysis !== null,
    assist: answered,
    run,
    today: taipeiToday(),
    minutes: taipeiMinutes(),
  }, log);
  const first = tonight ? pipeline?.stages.find((row) => row.stage === "basic") : undefined;
  const notStarted = pipeline && first?.state === "pending" ? stageDue(pipeline, first) : "";
  const head = collectHead({ stages, rows, word, runs: fleet.runs, notStarted, log });
  const running = tonight && (pipeline?.stages.some((row) => row.state === "running") ?? false);
  const cells = useMemo(
    () => (timeline.data?.end === date ? new Map(timeline.data.matrix.devices.map((device) => [device.device_id, device.cells])) : null),
    [timeline.data, date],
  );
  const ran = ROUNDS.some((round) => fleet.runs[round] || rows.some((row) => row.sessions[round].state !== "none"));
  const unread = asked && !lost && pipeline && !pipeline.available ? headline(pipeline) : "";
  const failed = rows.filter((row) => row.failed);
  const figure = collectFigure(stages, rows);
  const { raw, backup } = stored(fleet);
  const page = useRef<HTMLDivElement>(null);
  useEdgeLight(page);
  return (
    <div className="board collect" ref={page}>
      <section className="pane collect-top">
        <header>
          <p className="collect-figure">
            <strong className="num">
              {figure ? figure.value : "—"}
              {figure && <small>/{figure.total}</small>}
            </strong>
            {figure?.label}
          </p>
          <h1 data-hot={failed.length > 0 || stages.some((stage) => stage.fault) || undefined}>{head.title}</h1>
          {head.text && <p>{head.text}</p>}
          {unread && <p>没有日批日志（{unread}）。</p>}
          {(lost || (again && log === "reading")) && (
            <p className="collect-lost" role="alert">
              {lost ? `日批日志未取到：${lost}` : "正在读取日批日志"}
              <button
                type="button"
                className="btn small"
                aria-disabled={!lost || undefined}
                onClick={() => {
                  if (!lost) return;
                  setAgain(true);
                  retryBatch();
                }}
              >
                重试
              </button>
            </p>
          )}
          {tonight && stages.some((stage) => stage.fault) && access.admin && pipeline?.runbook && <p>处理步骤见 {pipeline.runbook}。</p>}
        </header>
        <ol className="stages" aria-label="日批各段">
          {stages.map((stage, i) => (
            <li key={stage.name} data-dot={stage.dot}>
              <StepIcon step={STEP[i]} />
              <b>{stage.name}</b>
              {/* A row of steps that wait would say the same thing five times: they are dark, the heading says it once. */}
              <em className={stage.queued ? "sr" : undefined}>{stage.state}</em>
              {stage.lines.map((line) => (
                <span key={line}>{line}</span>
              ))}
            </li>
          ))}
        </ol>
      </section>
      {failed.length > 0 && (
        <ul className="pane collect-failed" aria-label="采集失败的设备">
          {failed.map((row) => (
            <li key={row.card.device_id}>
              <Link to={link(`${HOME}/device/${row.card.device_id}`)}>
                <b>{row.name}</b>
                {row.card.management_ip && <span> ({row.card.management_ip})</span>}
              </Link>
              <p>{[row.reason, cells ? beforeText(cells.get(row.card.device_id) ?? [], date) : ""].filter(Boolean).join("，")}</p>
            </li>
          ))}
        </ul>
      )}
      {ran && (
        <>
          <Sessions fleet={fleet} pipeline={pipeline} rows={rows} running={running} unknown={ROUNDS.map((_, i) => stages[i]?.unknown === true)} toOf={(row) => link(`${HOME}/device/${row.card.device_id}`)} />
          <details className="pane collect-more">
            <summary>
              每台设备的命令数和输出大小
              <span>
                {running && "到现在 "}原始输出 {sizeText(raw)}，配置备份 {sizeText(backup)}
              </span>
            </summary>
            <p>{commandsText(fleet)}</p>
            <Commands rows={rows} />
          </details>
        </>
      )}
      <QualityPanel
        quality={quality.data?.date === date ? quality.data : null}
        error={quality.error}
        loading={quality.loading}
        onRetry={quality.retry}
        fleet={fleet}
        mode="full"
      />
    </div>
  );
}

const STEP: StepKey[] = ["basic", "standard", "report", "registry", "assist"];

const STATE: Record<Session["state"], string> = { ok: "", failed: "失败", skipped: "跳过", none: "未采集" };

/** Every session on the time of its round, in the order the devices were collected: one after the other makes a staircase. */
function Sessions({ fleet, pipeline, rows, running, unknown, toOf }: {
  fleet: FleetPayload;
  pipeline: PipelinePayload | null;
  rows: readonly DeviceRow[];
  running: boolean;
  /** By round: nobody can say yet that a device was left out. */
  unknown: readonly boolean[];
  toOf: (row: DeviceRow) => string;
}) {
  const axes = ROUNDS.map((round) => axisOf(fleet, round, pipeline));
  const order = useMemo(() => byStart(rows), [rows]);
  // Each round as wide as it is long, within reason.
  const lengths = axes.map((axis) => (axis ? axis.end - axis.start : 0));
  const share = lengths[0] && lengths[1] ? Math.min(0.62, Math.max(0.38, lengths[0] / (lengths[0] + lengths[1]))) : 0.5;
  return (
    <section className="pane sessions" style={{ "--one": `${share}fr`, "--two": `${1 - share}fr` } as CSSProperties}>
      <div role="table" aria-label="每台设备的采集会话">
        <div className="session session-head" role="row">
          <span role="columnheader">设备</span>
          {ROUNDS.map((round, i) => (
            <span role="columnheader" key={round}>
              <b>{ROUND_NAME[round]}</b>
              <Ticks axis={axes[i]} named />
            </span>
          ))}
          {ROUNDS.map((round) => (
            <span role="columnheader" className="right" key={`${round}-time`}>
              {ROUND_NAME[round].slice(0, 2)}用时
            </span>
          ))}
        </div>
        {order.map((row) => (
          <div className="session" role="row" key={row.card.device_id} data-bad={row.failed || undefined}>
            <span className="session-name" role="cell">
              <Link to={toOf(row)} title={row.card.management_ip}>
                {row.name}
              </Link>
            </span>
            {ROUNDS.map((round, i) => {
              const { bar, seconds, state, stats, why } = row.sessions[round];
              const title = [clock(stats?.started_at) && `${clock(stats?.started_at)} 至 ${clock(stats?.finished_at)}`, seconds !== null && durationText(seconds), why].filter(Boolean).join("，");
              return (
                <span role="cell" key={round} className="session-track" title={title || undefined}>
                  <Ticks axis={axes[i]} />
                  {bar && <i data-bad={state === "failed" || undefined} style={{ left: `${bar.left}%`, width: `${bar.width}%` }} />}
                </span>
              );
            })}
            {ROUNDS.map((round, i) => {
              const { seconds, state } = row.sessions[round];
              return (
                <span role="cell" key={`${round}-time`} className="right" data-state={state}>
                  {state === "ok" ? (seconds === null ? "—" : durationText(seconds)) : state === "none" && running ? "" : state === "none" && unknown[i] ? "—" : STATE[state]}
                </span>
              );
            })}
          </div>
        ))}
      </div>
    </section>
  );
}

/** Full minutes of a round: lines behind the bars, and once their names. */
function Ticks({ axis, named }: { axis: Axis | null; named?: boolean }) {
  return ticksOf(axis).map(({ at, text }) => (
    <u key={text} aria-hidden="true" style={{ left: `${at}%` }}>
      {named && text}
    </u>
  ));
}

function Commands({ rows }: { rows: readonly DeviceRow[] }) {
  const columns: Column<DeviceRow>[] = [
    { key: "name", head: "设备", cell: (row) => row.name },
    ...ROUNDS.flatMap<Column<DeviceRow>>((round) => [
      {
        key: `${round}-commands`,
        head: `${ROUND_NAME[round]}命令成功`,
        label: `${ROUND_NAME[round]}命令`,
        right: true,
        cell: ({ card }) => (card.collect[round] ? `${card.collect[round]?.commands_ok}/${card.collect[round]?.commands_total}` : "—"),
      },
      { key: `${round}-size`, head: "输出", label: "输出", right: true, cell: ({ card }) => sizeText(card.collect[round]?.bytes) },
    ]),
  ];
  return <Table caption="每台设备的命令数和输出大小" columns={columns} rows={rows} rowKey={(row) => row.card.device_id} />;
}
