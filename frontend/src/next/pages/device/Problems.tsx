import type { DevicePayload } from "../../../api/types";
import { otherWarnings } from "../../lib/device";
import type { Night } from "../../lib/nights";
import { holdText, rank, replacedText, type FleetRow, type Overview, type RiskLine } from "../../lib/overview";
import { Nights } from "../../parts/Nights";
import { monthDay } from "../../lib/dates";
import { Severity } from "../../parts/Severity";
import { useNext } from "../../state";

/** Every risk of the night with its own 30 nights, then what recovered and what could not be judged. */
export function Problems({
  device,
  row,
  view,
  bands,
  dates,
}: {
  device: DevicePayload;
  row: FleetRow | undefined;
  view: Overview;
  /** Risk code → its nights. */
  bands: ReadonlyMap<string, Night[]>;
  dates: readonly string[];
}) {
  const { word } = useNext();
  const warnings = otherWarnings(device.analysis.parse_warnings ?? []);
  const lines = row?.lines ?? [];
  const recovered = row?.recovered ?? [];
  const note = quietNote(row, view, word, warnings.length > 0);
  return (
    <div className="problems">
      {lines.map((line) => (
        <Problem key={line.key} line={line} nights={bands.get(line.row.code ?? "")} dates={dates} word={word} />
      ))}
      {row?.failed && lines.length === 0 && (
        <article className="problem" data-level="P1">
          <div>
            <h2>{row.note}</h2>
            <p>{view.hasReport ? "简报没有给出等级。" : "等级待简报评定。"}</p>
          </div>
        </article>
      )}
      {note && <p className="problems-note">{note}</p>}
      {recovered.length > 0 && <p className="problems-note">{`${word}恢复：${recovered.join("；")}。`}</p>}
      {warnings.length > 0 && (
        <div className="problems-warn">
          <p>
            <b>{warnings.length} 项输出未解析，按「未评估」处理，不能当作正常。</b>
          </p>
          {warnings.map((item, i) => (
            <p key={i}>{item.message}</p>
          ))}
        </div>
      )}
    </div>
  );
}

/** Said only when there is no box above it, so that an empty top is never read as normal by mistake. */
function quietNote(row: FleetRow | undefined, view: Overview, word: string, unparsed: boolean): string {
  if (!row || row.lines.length || row.failed) return "";
  if (!row.measured) return `${row.note}。`;
  if (!view.hasReport) return "没有简报，暂无风险评定。";
  if (unparsed) return "";
  if (row.unparsed) return `${word}没有风险条目，但有 ${row.unparsed} 项输出未解析，按「未评估」处理。`;
  return row.group === "ok" ? `${word}无风险。` : `${row.note}。`;
}

function Problem({ line, nights, dates, word }: { line: RiskLine; nights: Night[] | undefined; dates: readonly string[]; word: string }) {
  const { hold } = line;
  const age = line.fresh && !line.held ? `${word}新增` : line.days !== null ? `已持续 ${line.days} 夜` : "";
  const added = line.addedPorts > 0 ? `${word}新增 ${line.addedPorts} 个端口` : line.held ? "" : replacedText(line);
  return (
    <article className="problem" data-level={line.level}>
      <div>
        <h2>
          {rank(line.level) < 4 && <Severity level={line.level} />}
          <span title={line.source}>{line.text}</span>
        </h2>
        {line.row.impact && <p>影响：{line.row.impact}</p>}
        {line.row.recommendation && <p>建议：{line.row.recommendation}</p>}
        {hold && (hold.state === "active" || line.due) && (
          <p>
            <b>
              {line.due ? "挂起已到期" : "已挂起"}：{holdText(hold)}
            </b>
          </p>
        )}
      </div>
      <div>
        {nights && <Nights nights={nights} dates={dates} end={age || word} held={line.held} />}
        <p className="problem-cap">
          <span>{nights && dates.length ? monthDay(dates[0]) : ""}</span>
          <span>{[age, added].filter(Boolean).join("，")}</span>
        </p>
      </div>
    </article>
  );
}
