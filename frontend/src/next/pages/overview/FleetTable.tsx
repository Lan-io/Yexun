import { memo } from "react";
import type { ParseWarning } from "../../../api/types";
import type { Night } from "../../lib/nights";
import { GROUPS, groupName, heldMark, replacedText, valuesOf, type FleetRow, type Group, type Overview, type RiskLine, type Value } from "../../lib/overview";
import { Nights, NightsAxis } from "../../parts/Nights";
import { Severity } from "../../parts/Severity";

const LINES = 3;
const REMARK: Partial<Record<Group, string>> = { held: "健康设备率照常计算", watch: "不影响健康设备率" };

/** 「昨夜新增」, 「30 夜」, or what else is new about a risk. */
export function Age({ line, word }: { line: RiskLine; word: string }) {
  if (line.fresh && !line.held) {
    return (
      <>
        <b>{word}新增</b>
        {line.replaced.length > 0 && <span>{replacedText(line)}</span>}
      </>
    );
  }
  return (
    <>
      {line.days !== null && <span title={`已持续 ${line.days} 夜`}>{line.days} 夜</span>}
      {line.addedPorts > 0 && (
        <b>
          {word}新增 {line.addedPorts} 个端口
        </b>
      )}
    </>
  );
}

/**
 * The one table of the overview: a device is in it once. Rows open the drawer. Memoized, so pointing
 * at a night does not draw it again.
 */
export const FleetTable = memo(function FleetTable({
  view,
  rows,
  nights,
  dates,
  end,
  word,
  warnings,
  opened,
  onOpen,
}: {
  view: Overview;
  rows: FleetRow[];
  nights: ReadonlyMap<string, Night[]>;
  dates: readonly string[];
  end: string;
  word: string;
  warnings: readonly ParseWarning[];
  /** The device in the drawer. */
  opened: string | null;
  onOpen: (id: string) => void;
}) {
  return (
    <div role="table" aria-label="设备">
      <div role="row" className="fleet-row fleet-head">
        <div role="columnheader">设备</div>
        <div role="columnheader">
          <NightsAxis dates={dates} end={end} />
        </div>
        <div role="columnheader">CPU</div>
        <div role="columnheader" className="extra">
          内存
        </div>
        <div role="columnheader" className="extra">
          温度
        </div>
        <div role="columnheader">电源风扇</div>
        <div role="columnheader">在用端口</div>
        <div role="columnheader" className="extra">
          配置
        </div>
      </div>
      {GROUPS.map((group) => {
        const own = rows.filter((row) => row.group === group);
        if (own.length === 0) return null;
        const name = group === "held" ? "已挂起" : groupName(group, view.hasReport);
        return (
          <div key={group} role="rowgroup" aria-label={name}>
            {group !== "hot" && (
              <div role="row" className="fleet-group">
                <div role="cell">
                  <b>
                    {name} {own.length} 台
                  </b>
                  {view.hasReport && <span>{REMARK[group]}</span>}
                </div>
              </div>
            )}
            {own.map((row) => {
              const band = nights.get(row.id);
              const values = valuesOf(row, view, warnings);
              return (
                <div key={row.id} role="row" className="fleet-row" data-group={group} data-opened={row.id === opened || undefined}>
                  <div role="cell" className="fleet-device">
                    {group === "hot" ? <Urgent row={row} word={word} onOpen={onOpen} opened={opened} /> : <Plain row={row} onOpen={onOpen} opened={opened} />}
                  </div>
                  <div role="cell">{band && <Nights nights={band} dates={dates} end={end} held={group === "held"} />}</div>
                  <Cell value={values.cpu} />
                  <Cell value={values.memory} extra />
                  <Cell value={values.temperature} extra />
                  <Cell value={values.hardware} />
                  <Cell value={values.ports} ports />
                  <Cell value={values.backup} extra />
                </div>
              );
            })}
          </div>
        );
      })}
    </div>
  );
});

interface RowProps {
  row: FleetRow;
  opened: string | null;
  onOpen: (id: string) => void;
}

function Name({ row, opened, onOpen }: RowProps) {
  return (
    <button type="button" className="fleet-open" data-device={row.id} aria-expanded={row.id === opened} onClick={() => onOpen(row.id)}>
      {row.name}
    </button>
  );
}

function Urgent({ row, word, ...open }: RowProps & { word: string }) {
  const more = row.lines.length - LINES;
  return (
    <>
      <div className="fleet-name">
        {row.level ? (
          <Severity level={row.level} />
        ) : (
          <span className="sev" data-level="none" title="等级待简报评定">
            —
          </span>
        )}
        <span className="fleet-who">
          <Name row={row} {...open} />
          <span>{row.card.management_ip}</span>
        </span>
      </div>
      {row.lines.length === 0 && <p className="fault">{row.note}</p>}
      {row.lines.slice(0, LINES).map((line) => (
        <p key={line.key} className="fault">
          {row.lines.length > 1 && <Dot level={line.level} />}
          <span className="fault-text">
            <span title={line.source}>{line.text}</span>
            {line.due && <b>挂起已到期</b>}
            <Age line={line} word={word} />
            {line.held && line.hold && <span>{heldMark(line.hold)}</span>}
          </span>
        </p>
      ))}
      {more > 0 && <p className="fault fault-more">另 {more} 项</p>}
    </>
  );
}

function Dot({ level }: { level: string }) {
  return (
    <span className="dot" data-level={level}>
      {level}
    </span>
  );
}

function Plain({ row, ...open }: RowProps) {
  return (
    <div className="fleet-plain">
      <Name row={row} {...open} />
      <span>{row.note}</span>
    </div>
  );
}

const GROUND: Record<string, string> = { P0: "p1", P1: "p1", P2: "p2", P3: "p3" };

function Cell({ value, extra = false, ports = false }: { value: Value | Value[]; extra?: boolean; ports?: boolean }) {
  return (
    <div role="cell" className={["value", extra && "extra", ports && "ports"].filter(Boolean).join(" ")}>
      {[value].flat().map((item) => (
        <span key={item.text} title={item.title} data-ground={item.level ? GROUND[item.level] : undefined}>
          {item.text}
        </span>
      ))}
    </div>
  );
}
