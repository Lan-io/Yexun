import type { DevicePayload } from "../../../api/types";
import { isHot } from "../../lib/board";
import { monthDay } from "../../lib/dates";
import { otherWarnings, quietNote } from "../../lib/device";
import type { Night } from "../../lib/nights";
import { holdText, rank, replacedText, type FleetRow, type Overview, type RiskLine } from "../../lib/overview";
import { Missing } from "../../parts/Notes";
import { Nights } from "../../parts/Nights";
import { Severity } from "../../parts/Severity";
import { useNext } from "../../state";

/** Every risk of the night with its own 30 nights; the chosen one says what it means. Then what recovered and what could not be judged. */
export function Problems({
  device,
  row,
  view,
  bands,
  dates,
  active,
  onPick,
  error,
  onRetry,
}: {
  device: DevicePayload;
  row: FleetRow | undefined;
  view: Overview;
  /** Risk code → its nights. */
  bands: ReadonlyMap<string, Night[]>;
  dates: readonly string[];
  active: string | undefined;
  onPick: (key: string) => void;
  /** The nights of the risks could not be read. */
  error: Error | null;
  onRetry: () => void;
}) {
  const { word } = useNext();
  const warnings = otherWarnings(device.analysis.parse_warnings ?? []);
  const lines = row?.lines ?? [];
  const recovered = row?.recovered ?? [];
  const note = quietNote(row, view.hasReport, word, warnings.length > 0);
  return (
    <section className="pane problems" aria-label="当前问题">
      {lines.length > 0 && (
        <ul>
          {lines.map((line) => (
            <Problem key={line.key} line={line} open={line.key === active} alone={lines.length === 1} nights={bands.get(line.row.code ?? "")} dates={dates} word={word} onPick={onPick} />
          ))}
        </ul>
      )}
      {row?.failed && lines.length === 0 && (
        <p className="problems-failed">
          <b>{row.note}</b>
          {view.hasReport ? "简报没有给出等级。" : "等级待简报评定。"}
        </p>
      )}
      {note && <p className="problems-quiet">{note}</p>}
      {recovered.length > 0 && <p className="problems-back">{`${word}恢复：${recovered.join("；")}`}</p>}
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
      {error && lines.length > 0 && <Missing what="每条风险的 30 夜" error={error} onRetry={onRetry} />}
    </section>
  );
}

function Problem({
  line,
  open,
  alone,
  nights,
  dates,
  word,
  onPick,
}: {
  line: RiskLine;
  open: boolean;
  alone: boolean;
  nights: Night[] | undefined;
  dates: readonly string[];
  word: string;
  onPick: (key: string) => void;
}) {
  const { hold } = line;
  const age = line.fresh && !line.held ? `${word}新增` : line.days !== null ? `已持续 ${line.days} 夜` : "";
  const added = line.addedPorts > 0 ? `${word}新增 ${line.addedPorts} 个端口` : line.held ? "" : replacedText(line);
  const { impact, recommendation } = line.row;
  const head = (
    <>
      {rank(line.level) < 4 && <Severity level={line.level} />}
      <span title={line.source || undefined}>{line.text}</span>
    </>
  );
  return (
    <li data-open={open || undefined}>
      <h2>
        {alone ? (
          head
        ) : (
          <button type="button" aria-expanded={open} onClick={() => onPick(line.key)}>
            {head}
          </button>
        )}
      </h2>
      {nights && <Nights nights={nights} dates={dates} end={age || word} held={line.held} single />}
      <p className="problems-age">
        <span>{nights && dates.length ? monthDay(dates[0]) : ""}</span>
        <span data-hot={isHot(line) || undefined}>{[age, added].filter(Boolean).join("，")}</span>
      </p>
      {hold && (hold.state === "active" || line.due) && (
        <p className="problems-hold">
          {line.due ? "挂起已到期" : "已挂起"}：{holdText(hold)}
        </p>
      )}
      {open && (impact || recommendation) && (
        <dl>
          {impact && (
            <div>
              <dt>影响</dt>
              <dd>{impact}</dd>
            </div>
          )}
          {recommendation && (
            <div>
              <dt>建议</dt>
              <dd>{recommendation}</dd>
            </div>
          )}
        </dl>
      )}
    </li>
  );
}
