import { useEffect, useRef } from "react";
import { Link } from "react-router";
import type { ParseWarning } from "../../../api/types";
import { kindName, vendorName } from "../../lib/find";
import type { Night } from "../../lib/nights";
import { holdText, missedText, rank, valuesOf, type FleetRow, type Overview, type RiskLine } from "../../lib/overview";
import { HOME } from "../../lib/sections";
import type { HoldAsk } from "../../parts/HoldDialog";
import { Icon } from "../../parts/Icon";
import { Nights, NightsAxis } from "../../parts/Nights";
import { Severity } from "../../parts/Severity";
import { useNext } from "../../state";
import { Age } from "./FleetTable";

/** One device beside the table: its nights, every risk in full, six readings and the way on. */
export function Drawer({
  row,
  view,
  nights,
  dates,
  warnings,
  onHold,
  onClose,
}: {
  row: FleetRow;
  view: Overview;
  nights: readonly Night[] | undefined;
  dates: readonly string[];
  warnings: readonly ParseWarning[];
  /** Null for everyone who may not put a risk on hold. */
  onHold: ((ask: HoldAsk) => void) | null;
  onClose: () => void;
}) {
  const { end, link, word } = useNext();
  const { card } = row;
  const title = useRef<HTMLHeadingElement>(null);
  useEffect(() => title.current?.focus({ preventScroll: true }), [row.id]);

  const values = valuesOf(row, view, warnings);
  const readings: [string, string][] = [
    ["CPU", values.cpu.text],
    ["内存", values.memory.text],
    ["最高温度", values.temperature.text.replace("°", "°C")],
    ["在用端口", values.ports.text],
    ["配置备份", values.backup.text],
    ["采集", row.failed ? "失败" : row.measured ? "成功" : "—"],
  ];
  return (
    <aside className="drawer" aria-label={row.name}>
      <header>
        <div>
          <h2 ref={title} tabIndex={-1}>
            {row.name}
          </h2>
          <p>
            <span>{card.management_ip}</span>
            <span>{[vendorName(card.vendor), card.model].filter(Boolean).join(" ")}</span>
            <span>{kindName(card)}</span>
          </p>
        </div>
        <button type="button" className="btn small" aria-label="关闭" onClick={onClose}>
          <Icon name="close" />
        </button>
      </header>
      {nights && (
        <>
          <Nights nights={nights} dates={dates} end={end} held={row.group === "held"} />
          <NightsAxis dates={dates} end={end} />
        </>
      )}
      <div className="drawer-risks">
        {row.lines.map((line) => (
          <Risk key={line.key} line={line} row={row} word={word} onHold={onHold} />
        ))}
        {row.lines.length === 0 && (
          <p>
            {row.failed
              ? `${row.note}。${view.hasReport ? "" : "等级待简报评定。"}`
              : !row.measured
                ? missedText(row, view.hasReport)
                : view.hasReport
                  ? row.unparsed
                    ? ""
                    : `${word}无风险。`
                  : "没有简报，暂无风险评定。"}
          </p>
        )}
        {row.unparsed > 0 && <p>{row.unparsed} 项输出未解析，按「未评估」处理，不能当作正常。</p>}
        {row.recovered.length > 0 && <p>{`${word}恢复：${row.recovered.join("；")}。`}</p>}
      </div>
      <dl>
        {readings.map(([name, text]) => (
          <div key={name}>
            <dt>{name}</dt>
            <dd>{text}</dd>
          </div>
        ))}
      </dl>
      <footer>
        <Link className="btn main" to={link(`${HOME}/device/${encodeURIComponent(row.id)}`)}>
          设备详情
        </Link>
        <Link className="btn" to={link(`${HOME}/backups`)}>
          配置备份
        </Link>
      </footer>
    </aside>
  );
}

function Risk({ line, row, word, onHold }: { line: RiskLine; row: FleetRow; word: string; onHold: ((ask: HoldAsk) => void) | null }) {
  const { hold } = line;
  const active = hold?.state === "active";
  const ask = () =>
    onHold?.({
      device_id: row.id,
      code: line.row.code ?? "",
      level: line.level,
      title: `${row.name}（${row.card.management_ip ?? "—"}）${line.text}`,
      hold: active ? hold : null,
    });
  return (
    <section>
      <h3>
        {rank(line.level) < 4 && <Severity level={line.level} />}
        <span title={line.source}>{line.text}</span>
        <span className="drawer-age">
          <Age line={line} word={word} />
        </span>
      </h3>
      {hold && active && (
        <p>
          <b>已挂起：{holdText(hold)}</b>
        </p>
      )}
      {hold && line.due && (
        <p>
          <b>挂起已到期：{holdText(hold)}</b>
        </p>
      )}
      {line.row.impact && <p>影响：{line.row.impact}</p>}
      {line.row.recommendation && <p>建议：{line.row.recommendation}</p>}
      {onHold && line.row.code && rank(line.level) < 3 && (
        <button type="button" className="btn small" onClick={ask}>
          {active ? "修改挂起" : line.due ? "再次挂起" : "挂起"}
        </button>
      )}
    </section>
  );
}
