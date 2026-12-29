import { Link } from "react-router";
import { rank } from "../../lib/overview";
import { portNote, riskPath, type RiskBook, type RiskItem } from "../../lib/risks";
import { Severity } from "../../parts/Severity";
import { useNext } from "../../state";
import { Age } from "./RiskList";

/** What is new, what is gone and what goes on since the report of the night before. */
export function Changes({ book }: { book: RiskBook }) {
  const { word } = useNext();
  const known = book.items.filter((item) => item.line);
  if (!book.comparable) return <p className="pane risk-note">没有前一夜的简报，新增和恢复未比较。</p>;
  return (
    <div className="risk-changes">
      <div>
        <Part title="新增" kind="new" items={known.filter((item) => item.line?.fresh)} />
        <Part title="恢复" kind="back" items={book.items.filter((item) => !item.line)} />
        {book.unconfirmed.length > 0 && (
          <Part title="未确认" kind="unsure" note={`简报里没有了，但${word}没有采到，或者没有读出来，不能当作恢复。`} items={book.unconfirmed} />
        )}
      </div>
      <Part title="持续" kind="open" items={known.filter((item) => !item.line?.fresh)} />
    </div>
  );
}

function Part({ title, kind, note, items }: { title: string; kind: "new" | "back" | "unsure" | "open"; note?: string; items: RiskItem[] }) {
  return (
    <section className="pane risk-part" data-kind={kind} data-none={!items.length || undefined}>
      <h2>
        {title} <strong className="num">{items.length}</strong>
      </h2>
      {note && <p className="quiet">{note}</p>}
      {items.length > 0 && (
        <ul>
          {items.map((item) => (
            <Change key={item.id} item={item} kind={kind} />
          ))}
        </ul>
      )}
    </section>
  );
}

const SPAN = 30;

function Change({ item, kind }: { item: RiskItem; kind: string }) {
  const { link, word } = useNext();
  const { line } = item;
  const more = [line ? portNote(line, word) : "", line?.held ? "已挂起" : line?.due ? "挂起已到期" : ""].filter(Boolean);
  const [device, ...code] = item.id.split("/");
  const nights = Math.min(SPAN, line?.days ?? 0);
  return (
    <li>
      <Link to={link(riskPath(device, code.join("/")))} title={item.row.problem || undefined}>
        {rank(item.level) < 4 ? <Severity level={item.level} /> : <span />}
        <span className="change-what">
          <b>{item.text}</b>
          <span>
            {item.name}（{item.ip}）
          </span>
          {more.length > 0 && <span className="change-more">{more.join("，")}</span>}
        </span>
        {kind === "open" && (
          // The last nights in a row, the newest on the right.
          <span className="change-run" aria-hidden="true">
            {Array.from({ length: SPAN }, (_, i) => (
              <i key={i} data-on={i >= SPAN - nights || undefined} />
            ))}
          </span>
        )}
        {kind === "unsure" ? (
          <span className="risk-days">
            {item.row.reason_label || (item.row.reason === "not_evaluated" || item.row.night === "not_evaluated" ? "未评估" : "未采集")}
          </span>
        ) : (
          kind === "open" && <Age item={item} word={word} />
        )}
      </Link>
    </li>
  );
}
