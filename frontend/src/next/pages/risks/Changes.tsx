import { Link } from "react-router";
import { rank } from "../../lib/overview";
import { ageShort, portNote, riskPath, type RiskBook, type RiskItem } from "../../lib/risks";
import { Severity } from "../../parts/Severity";
import { Table, type Column } from "../../parts/Table";
import { useNext } from "../../state";

/** What is new, what goes on and what is gone since the report of the night before. */
export function Changes({ book }: { book: RiskBook }) {
  const { word } = useNext();
  const known = book.items.filter((item) => item.line);
  if (!book.comparable) return <p className="note">没有前一夜的简报，新增和恢复未比较。</p>;
  const parts: [string, RiskItem[]][] = [
    ["新增", known.filter((item) => item.line?.fresh)],
    ["持续", known.filter((item) => !item.line?.fresh)],
    ["恢复", book.items.filter((item) => !item.line)],
  ];
  return (
    <div className="risk-tables">
      {parts.map(([title, items]) => (
        <Part key={title} title={title} items={items} />
      ))}
      {book.unconfirmed.length > 0 && (
        <Part title="未确认" note={`简报里没有了，但${word}没有采到，或者没有读出来，不能当作恢复。`} items={book.unconfirmed} />
      )}
    </div>
  );
}

function Part({ title, note, items }: { title: string; note?: string; items: RiskItem[] }) {
  const { link, word } = useNext();
  const unsure = title === "未确认";
  const columns: Column<RiskItem>[] = [
    { key: "level", head: "等级", cell: (item) => (rank(item.level) < 4 ? <Severity level={item.level} /> : "—") },
    {
      key: "risk",
      head: "风险",
      cell: (item) => {
        const { line } = item;
        const more = [line ? portNote(line, word) : "", line?.held ? "已挂起" : line?.due ? "挂起已到期" : ""].filter(Boolean);
        const [device, ...code] = item.id.split("/");
        return (
          <>
            <Link to={link(riskPath(device, code.join("/")))} title={item.row.problem || undefined}>
              {item.text}
            </Link>
            {more.map((text) => (
              <small key={text}>{text}</small>
            ))}
          </>
        );
      },
    },
    { key: "device", head: "设备", cell: (item) => `${item.name}（${item.ip}）` },
    { key: "days", head: "持续", right: true, cell: (item) => (unsure ? (item.row.night === "not_evaluated" ? "未评估" : "未采集") : ageShort(item, word)) },
  ];
  return (
    <section>
      <h2>
        {title} {items.length}
      </h2>
      {note && <p className="quiet">{note}</p>}
      {items.length ? <Table caption={title} columns={columns} rows={items} rowKey={(item) => item.id} /> : <p className="quiet">无</p>}
    </section>
  );
}
