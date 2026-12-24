import { useMemo, useState } from "react";
import { Link } from "react-router";
import { api, useResource } from "../../../api/client";
import type { DevicePayload, ParseWarning } from "../../../api/types";
import { isHot, type Trend } from "../../lib/board";
import { frontOf, NOTED } from "../../lib/chassis";
import { monthDay } from "../../lib/dates";
import { panelNote, portFaults, portsCut } from "../../lib/device";
import { kindName, vendorName } from "../../lib/find";
import type { Night } from "../../lib/nights";
import { missedText, readingsOf, remarksOf, type FleetRow, type Overview, type Reading, type RiskLine } from "../../lib/overview";
import { buildPanel } from "../../lib/panel";
import { HOME } from "../../lib/sections";
import { Chassis } from "../../parts/Chassis";
import { HoldButton, type HoldAsk } from "../../parts/HoldDialog";
import { Missing } from "../../parts/Notes";
import { RiskLines } from "../../parts/RiskLines";
import { useNext } from "../../state";

const COLLECTED = new Set<Night>(["ok", "p0", "p1", "p2", "p3", "unrated"]);

/** One device in full: its front with the faults on it, four readings, what a risk means and what to do. */
export function Focus({
  row,
  view,
  nights,
  trend,
  running,
  dates,
  warnings,
  onHold,
}: {
  row: FleetRow;
  view: Overview;
  nights: readonly Night[] | undefined;
  trend: Trend;
  /** The batch of the night has not come to its end. */
  running: boolean;
  dates: readonly string[];
  warnings: readonly ParseWarning[];
  /** Null for everyone who may not put a risk on hold. */
  onHold: ((ask: HoldAsk) => void) | null;
}) {
  const { date, link, word } = useNext();
  const { card } = row;
  const [key, setKey] = useState("");
  const line = row.lines.find((item) => item.key === key) ?? row.lines[0];
  const hot = (match: RegExp) => row.lines.some((item) => isHot(item) && match.test(item.row.code ?? ""));
  const { cpu, memory, temperature, ports } = readingsOf(row);
  const specs: [name: string, reading: Reading | null, hot: boolean][] = [
    ["CPU", cpu, hot(/^cpu_/)],
    ["内存", memory, hot(/^mem/)],
    ["最高温度", temperature, hot(/^temp/)],
    // How many are in use is no fault; a port that is wrong is lit on the front.
    ["在用端口", ports, false],
  ];
  const facts = [[vendorName(card.vendor), card.model].filter(Boolean).join(" "), kindName(card), ...remarksOf(row, word, warnings)];
  return (
    <div className="focus" aria-label={row.name} role="region">
      <header>
        <div>
          <h2>
            {row.name} <span>({card.management_ip ?? "—"})</span>
          </h2>
          <p>{facts.filter(Boolean).join("，")}</p>
        </div>
        <div>
          {onHold && line && <HoldButton small line={line} place={`${row.name}（${card.management_ip ?? "—"}）`} onAsk={onHold} />}
          <Link className="btn small" to={link(`${HOME}/device/${encodeURIComponent(row.id)}`)}>
            设备详情
          </Link>
        </div>
      </header>
      {date && <Front key={row.id} row={row} date={date} word={word} nights={nights} trend={trend} dates={dates} active={line?.key} onPick={setKey} />}
      <dl className="specs">
        {specs.map(([name, reading, bad]) => (
          <div key={name}>
            <dt>{name}</dt>
            {reading ? (
              <dd className="num" title={reading.note}>
                {reading.value}
                <small>{reading.unit}</small>
              </dd>
            ) : (
              <dd>—</dd>
            )}
            <Ticks part={reading?.share ?? null} hot={bad} />
          </div>
        ))}
      </dl>
      <Advice row={row} view={view} running={running} line={line} word={word} />
    </div>
  );
}

const TICKS = 24;
function Ticks({ part, hot }: { part: number | null; hot: boolean }) {
  const lit = part === null ? 0 : Math.min(TICKS, Math.round(part * TICKS));
  return (
    <div className="ticks" aria-hidden="true" data-hot={hot || undefined}>
      {Array.from({ length: TICKS }, (_, i) => (
        <i key={i} data-on={i < lit || undefined} />
      ))}
    </div>
  );
}

function Advice({ row, view, running, line, word }: { row: FleetRow; view: Overview; running: boolean; line: RiskLine | undefined; word: string }) {
  if (!line) {
    const text = row.failed
      ? `${row.note}。${view.hasReport ? "" : "等级待简报评定。"}`
      : !row.measured
        ? missedText(row, view.hasReport, running)
        : !view.hasReport
          ? "没有简报，暂无风险评定。"
          : row.unparsed
            ? `${row.unparsed} 项输出未解析，按「未评估」处理，不能当作正常。`
            : `${word}无风险。`;
    return (
      <div className="advice">
        <p>{text}</p>
      </div>
    );
  }
  const { impact, recommendation } = line.row;
  return (
    <div className="advice" data-two={(impact && recommendation && true) || undefined}>
      {impact && (
        <div>
          <h3>影响</h3>
          <p>{impact}</p>
        </div>
      )}
      {recommendation && (
        <div>
          <h3>建议</h3>
          <p>{recommendation}</p>
        </div>
      )}
      {!impact && !recommendation && <p>简报没有写影响和建议。</p>}
    </div>
  );
}

/** The drawing, or why there is none. A night without data shows the outline of the last night that has some. */
function Front({
  row,
  date,
  word,
  nights,
  trend,
  dates,
  active,
  onPick,
}: {
  row: FleetRow;
  date: string;
  word: string;
  nights: readonly Night[] | undefined;
  trend: Trend;
  dates: readonly string[];
  active: string | undefined;
  onPick: (key: string) => void;
}) {
  const ghost = !row.measured;
  const last = useMemo<string | null>(() => {
    let day: string | null = null;
    nights?.slice(0, -1).forEach((night, i) => {
      if (COLLECTED.has(night)) day = dates[i];
    });
    return day;
  }, [nights, dates]);
  const own = useResource<DevicePayload>(ghost ? null : api.device(row.id, date));
  const before = useResource<DevicePayload>(ghost && last ? api.device(row.id, last) : null);
  const { data, error, loading, retry } = ghost ? before : own;
  const panel = useMemo(() => {
    if (!data || portsCut(data)) return null;
    const built = buildPanel(data, ghost ? new Map() : portFaults(row).text);
    return frontOf(built).length ? built : null;
  }, [data, ghost, row]);
  const waiting = loading || (ghost && trend === "loading");
  const why = ghost ? (trend === "missing" ? "近 30 夜未取到，没有可参照的面板。" : "没有可参照的面板。") : data ? noFront(data, word, last) : "";
  // What is wrong with the device is known without its drawing.
  const rest = panel ? row.lines.slice(NOTED) : row.lines;
  return (
    <div className="focus-front">
      {error ? (
        <Missing what={ghost && last ? `${monthDay(last)} 的面板` : "设备面板"} error={error} onRetry={retry} />
      ) : panel ? (
        <Chassis key={row.id} name={row.name} panel={panel} lines={row.lines} ghostOf={ghost && last ? monthDay(last) : undefined} word={word} active={active} onPick={onPick} />
      ) : (
        <div className="chassis" />
      )}
      {!panel && !waiting && !error && <p className="focus-note">{why}</p>}
      {!waiting && <RiskLines lines={rest} active={active} onPick={onPick} />}
    </div>
  );
}

function noFront(device: DevicePayload, word: string, last: string | null): string {
  return panelNote(device, word, last) || (portsCut(device) ? "这一夜只存了部分接口，面板画不全。" : "没有认出物理端口，画不出面板。");
}
