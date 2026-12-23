import { useMemo } from "react";
import { Link } from "react-router";
import { api, useResource } from "../../api/client";
import type { AssistPayload, FleetPayload, TimelinePayload } from "../../api/types";
import { pipelineSummary, stageDue } from "../../lib/pipeline";
import {
  beforeText,
  collectHead,
  commandsText,
  countsText,
  deviceRows,
  isTonight,
  ROUND_NAME,
  ROUNDS,
  roundTimes,
  stagesOf,
  stored,
  type DeviceRow,
  type Session,
} from "../lib/collect";
import { taipeiMinutes, taipeiToday } from "../lib/dates";
import { HOME } from "../lib/sections";
import { clock, durationText, sizeText } from "../lib/units";
import { Loading, Missing } from "../parts/Notes";
import { Table, type Column } from "../parts/Table";
import { useAssistRun } from "../parts/useAssistRun";
import { useNext } from "../state";

/** LAN-247: how the night was collected: the five stages with their real times, and every session. */
export function Collect() {
  const { fleet } = useNext();
  if (fleet.error) return <Missing what="采集记录" error={fleet.error} onRetry={fleet.retry} />;
  if (!fleet.data) return <Loading what="采集记录" />;
  return <Night fleet={fleet.data} />;
}

function Night({ fleet }: { fleet: FleetPayload }) {
  const { access, demo, lastNight, link, pipeline, word } = useNext();
  const date = fleet.date;
  const assist = useResource<AssistPayload>(api.assist(date));
  const timeline = useResource<TimelinePayload>(api.timeline(date, 30));
  const { run } = useAssistRun(access.admin && access.me !== null && lastNight);
  const rows = useMemo(() => deviceRows(fleet, pipeline), [fleet, pipeline]);
  const tonight = isTonight(pipeline, date);
  const answered = assist.data?.day === date ? assist.data : null;
  const stages = stagesOf(fleet, pipeline, {
    date,
    lastNight,
    hasReport: fleet.analysis !== null,
    assist: answered,
    run,
    today: taipeiToday(),
    minutes: taipeiMinutes(),
  });
  const first = tonight ? pipeline?.stages.find((row) => row.stage === "basic") : undefined;
  const notStarted = pipeline && first?.state === "pending" ? stageDue(pipeline, first) : "";
  const head = collectHead({ stages, rows, word, runs: fleet.runs, notStarted });
  const running = tonight && (pipeline?.stages.some((row) => row.state === "running") ?? false);
  const cells = useMemo(
    () => (timeline.data?.end === date ? new Map(timeline.data.matrix.devices.map((device) => [device.device_id, device.cells])) : null),
    [timeline.data, date],
  );
  const kept = stored(fleet);
  const ran = ROUNDS.some((round) => fleet.runs[round] || rows.some((row) => row.sessions[round].state !== "none"));
  // Only the newest night has a batch log; when it cannot be read, that is said once.
  const unread = lastNight && !demo && pipeline && !pipeline.available ? pipelineSummary(pipeline).headline.replace("无数据：", "") : "";
  return (
    <>
      <header className="page-head">
        <h1>{head.title}</h1>
        {head.text && <p>{head.text}</p>}
        {unread && <p className="quiet">没有日批日志（{unread}），下面只写当夜文件里有的内容。</p>}
        {tonight && stages.some((stage) => stage.fault) && access.admin && pipeline?.runbook && <p className="quiet">处理步骤见 {pipeline.runbook}。</p>}
      </header>
      <ol className="stages" aria-label="日批各段">
        {stages.map((stage) => (
          <li key={stage.name} data-dot={stage.dot}>
            <b>{stage.name}</b>
            <em>{stage.state}</em>
            {stage.lines.map((line) => (
              <span key={line}>{line}</span>
            ))}
          </li>
        ))}
      </ol>
      {ran ? (
        <div role="table" aria-label="每台设备的采集会话">
          <div className="session session-head" role="row">
            <span role="columnheader">设备</span>
            {ROUNDS.map((round) => {
              const times = roundTimes(fleet, round, pipeline);
              const start = clock(times.start);
              const end = clock(times.end);
              return [
                <span role="columnheader" key={round}>
                  {ROUND_NAME[round]}
                  {start && (end ? ` ${start} 至 ${end}` : ` ${start} 开始`)}
                </span>,
                <span role="columnheader" className="right" key={`${round}-time`}>
                  用时
                </span>,
              ];
            })}
          </div>
          {rows.map((row) => (
            <Device key={row.card.device_id} row={row} to={link(`${HOME}/device/${row.card.device_id}`)} running={running} before={cells ? beforeText(cells.get(row.card.device_id) ?? [], date) : ""} />
          ))}
        </div>
      ) : (
        <p className="note">{notStarted ? "还没有采集数据。" : `${word}没有采集数据。`}</p>
      )}
      <h2 className="section-title">存档</h2>
      <p className="quiet">
        {running ? "到现在为止" : word}原始输出 {sizeText(kept.raw)}，配置备份 {sizeText(kept.backup)}。
      </p>
      {ran && (
        <details className="collect-more">
          <summary>每台设备的命令数和输出大小</summary>
          <div>
            <p>
              {ROUNDS.map((round) => countsText(round, fleet.runs[round])).join("")}
              {commandsText(fleet)}
            </p>
            <Commands rows={rows} />
          </div>
        </details>
      )}
    </>
  );
}

const STATE: Record<Session["state"], string> = { ok: "", failed: "失败", skipped: "跳过", none: "未采集" };

function Device({ row, to, running, before }: { row: DeviceRow; to: string; running: boolean; before: string }) {
  return (
    <div className="session" role="row" data-bad={row.failed || undefined}>
      <span className="session-name" role="cell">
        <Link to={to} title={row.card.management_ip}>
          {row.name}
        </Link>
      </span>
      {ROUNDS.map((round) => {
        const { bar, seconds, state, why } = row.sessions[round];
        const text = state === "ok" ? (seconds === null ? "—" : durationText(seconds)) : state === "none" && running ? "" : STATE[state];
        const stats = row.card.collect[round];
        const title = [clock(stats?.started_at) && `${clock(stats?.started_at)} 至 ${clock(stats?.finished_at)}`, seconds !== null && durationText(seconds), why].filter(Boolean).join("，");
        return [
          <span role="cell" key={round} data-round={ROUND_NAME[round]}>
            {(bar || state === "ok") && (
              <span className="session-track" title={title || undefined}>
                {bar && <i data-bad={state === "failed" || undefined} style={{ left: `${bar.left}%`, width: `${bar.width}%` }} />}
              </span>
            )}
          </span>,
          <span role="cell" key={`${round}-time`} className="right">
            {text}
          </span>,
        ];
      })}
      {row.failed && (
        <span className="session-why" role="cell">
          {[row.card.management_ip, row.reason, before].filter(Boolean).join("，")}。
        </span>
      )}
    </div>
  );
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
