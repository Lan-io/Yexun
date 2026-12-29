import { Link } from "react-router";
import { mainLine } from "../../lib/board";
import { holdText, inGroup, rank, type FleetRow, type Headline, type Overview } from "../../lib/overview";
import { HOME } from "../../lib/sections";
import { Roll } from "../../parts/Roll";
import { Severity } from "../../parts/Severity";
import { useNext } from "../../state";

/** The headline and the devices to look at, the most urgent first. Pressing one puts it on the stage. */
export function Todo({ view, head, chosen, onDevice }: { view: Overview; head: Headline; chosen: string | undefined; onDevice: (id: string) => void }) {
  const { link, word } = useNext();
  const hot = inGroup(view, "hot");
  const held = inGroup(view, "held");
  const watch = inGroup(view, "watch");
  const back = view.rows.filter((row) => row.recovered.length > 0);
  const counted = view.hasReport && hot.length > 0;
  const entry = (row: FleetRow, text: string, key = row.id) => (
    <li key={key}>
      <button type="button" aria-current={row.id === chosen || undefined} onClick={() => onDevice(row.id)}>
        <span className="todo-name">
          {row.name} <em>({row.card.management_ip ?? "—"})</em>
        </span>
        <span className="todo-text">{text}</span>
      </button>
    </li>
  );
  return (
    <div className="todo">
      <header>
        {counted && (
          <strong className="num" aria-hidden="true">
            <Roll value={hot.length} />
          </strong>
        )}
        <div>
          <h1>{counted ? <><span className="sr">{hot.length} </span>台设备待处理</> : head.title}</h1>
          <p>
            {view.hasReport ? (
              <>
                {view.fresh === null ? "没有前一夜的简报，新增和恢复未比较" : view.fresh ? <b>{`${word}新增 ${view.fresh} 项`}</b> : `${word}无新增`}
                {view.recovered ? <>，<Link to={link(`${HOME}/risks/change`)}>恢复 {view.recovered} 项</Link></> : ""}
                {view.unconfirmed ? <>，<Link to={link(`${HOME}/risks/change`)}>未确认 {view.unconfirmed} 项</Link></> : ""}
                {held.length ? `，挂起 ${held.length} 台` : ""}
                {view.due ? `，挂起到期 ${view.due} 台` : ""}
              </>
            ) : (
              head.text
            )}
          </p>
        </div>
      </header>
      <div className="todo-list" tabIndex={-1}>
        {hot.length > 0 && (
          <ul className="todo-hot" aria-label={view.hasReport ? "待处理" : "采集失败"}>
            {hot.map((row) => (
              <li key={row.id}>
                <button type="button" aria-current={row.id === chosen || undefined} onClick={() => onDevice(row.id)}>
                  <Urgent row={row} word={word} />
                </button>
              </li>
            ))}
          </ul>
        )}
        {held.length > 0 && (
          <section>
            <h2>已挂起</h2>
            <ul>{held.map((row) => entry(row, heldText(row)))}</ul>
          </section>
        )}
        {watch.length > 0 && (
          <section>
            <h2>{view.hasReport ? "关注，不影响健康设备率" : "未采集"}</h2>
            <ul>{watch.map((row) => entry(row, row.note))}</ul>
          </section>
        )}
        {back.length > 0 && (
          <section data-back>
            <h2>{word}恢复</h2>
            <ul>{back.map((row) => entry(row, row.recovered.join("；"), `back ${row.id}`))}</ul>
          </section>
        )}
      </div>
    </div>
  );
}

function heldText(row: FleetRow): string {
  const [first, ...more] = row.lines;
  return first?.hold ? `${first.text}，${holdText(first.hold)}${more.length ? `，另 ${more.length} 项` : ""}` : row.note;
}

function Urgent({ row, word }: { row: FleetRow; word: string }) {
  const line = mainLine(row);
  const more = row.lines.length - 1;
  const known = line && rank(line.level) < 4;
  return (
    <>
      <span className="todo-name">
        {row.name} <em>({row.card.management_ip ?? "—"})</em>
      </span>
      <span className="todo-text">
        {known ? (
          <Severity level={line.level} />
        ) : (
          <span className="sev" data-level="none" title="等级待简报评定">
            —
          </span>
        )}
        <span title={line?.source || undefined}>
          {line?.text ?? row.note}
          {more > 0 && `，另 ${more} 项`}
        </span>
      </span>
      {line && (
        <span className="todo-age">
          {line.due ? (
            <b>挂起到期</b>
          ) : line.fresh ? (
            <b>
              <span className="sr">{word}</span>新增
            </b>
          ) : (
            line.days !== null && (
              <>
                <span className="num">{line.days}</span>
                <small>夜</small>
              </>
            )
          )}
        </span>
      )}
    </>
  );
}
