import { useEffect, useRef } from "react";
import { Link } from "react-router";
import { rank } from "../../lib/overview";
import { ageShort, codesOf, groupTitle, levelsOf, RISK_GROUPS, riskPath, type RiskBook, type RiskFilter, type RiskItem } from "../../lib/risks";
import { Severity } from "../../parts/Severity";
import { useNext } from "../../state";

/** Search, two filters and the four groups. Every line is a link to the risk. */
export function RiskList({
  book,
  shown,
  current,
  chosen,
  filter,
  onFilter,
}: {
  book: RiskBook;
  shown: readonly RiskItem[];
  current: string | null;
  /** The address names a risk. */
  chosen: boolean;
  filter: RiskFilter;
  onFilter: (next: RiskFilter) => void;
}) {
  const { word } = useNext();
  const box = useRef<HTMLDivElement>(null);
  const last = useRef(chosen ? current : null);
  const line = (id: string | null) => (id ? box.current?.querySelector<HTMLElement>(`[data-risk="${CSS.escape(id)}"]`) : null);
  useEffect(() => {
    // Opened by address: the line may be far down its list. Back from a risk on a phone: go on where it was.
    if (chosen) {
      const list = box.current;
      const at = line(current)?.getBoundingClientRect();
      if (list && at?.height) {
        const view = list.getBoundingClientRect();
        // The list alone moves; the risk beside it stays at its top.
        if (at.top < view.top || at.bottom > Math.min(view.bottom, window.innerHeight)) list.scrollTop += at.top - view.top - list.clientHeight / 3;
      }
      last.current = current;
    } else if (last.current && window.matchMedia("(max-width: 900px)").matches) {
      const from = line(last.current);
      from?.scrollIntoView({ block: "center" });
      from?.focus({ preventScroll: true });
      last.current = null;
    }
  }, [chosen, current]);

  const levels = levelsOf(book.items);
  const kinds = codesOf(book.items);
  const level = levels.includes(filter.level) ? filter.level : "";
  const code = kinds.some((kind) => kind.code === filter.code) ? filter.code : "";
  return (
    <div className="risk-list" ref={box}>
      <div className="risk-filters filters">
        <input
          type="search"
          placeholder="搜索设备、地址或问题"
          aria-label="搜索风险"
          value={filter.text}
          onChange={(event) => onFilter({ ...filter, text: event.target.value })}
        />
        <div className="segments" role="group" aria-label="按等级筛选">
          {["", ...levels].map((key) => (
            <button key={key} type="button" aria-pressed={level === key} onClick={() => onFilter({ ...filter, level: key })}>
              {key || "全部"}
            </button>
          ))}
        </div>
        <select aria-label="问题类型" value={code} onChange={(event) => onFilter({ ...filter, code: event.target.value })}>
          <option value="">全部类型</option>
          {kinds.map((kind) => (
            <option key={kind.code} value={kind.code}>
              {kind.name} {kind.count}
            </option>
          ))}
        </select>
      </div>
      {RISK_GROUPS.map((group) => {
        const items = shown.filter((item) => item.group === group);
        if (!items.length) return null;
        return (
          <section key={group} data-group={group}>
            <h2>
              {groupTitle(group, word, book.comparable)} {items.length}
            </h2>
            <ul>
              {items.map((item) => (
                <Line key={item.id} item={item} current={item.id === current} chosen={chosen} />
              ))}
            </ul>
          </section>
        );
      })}
      {shown.length === 0 && <p className="note">没有符合条件的风险。</p>}
    </div>
  );
}

function Line({ item, current, chosen }: { item: RiskItem; current: boolean; chosen: boolean }) {
  const { link, word } = useNext();
  const [device, ...code] = item.id.split("/");
  return (
    <li>
      <Link
        to={link(riskPath(device, code.join("/")))}
        className="risk-line"
        data-risk={item.id}
        aria-current={current ? (chosen ? "page" : "true") : undefined}
        title={item.row.problem || undefined}
      >
        {rank(item.level) < 4 ? <Severity level={item.level} /> : <span />}
        <b>{item.text.split("，")[0]}</b>
        <span>{ageShort(item, word)}</span>
        <span className="risk-where">
          {item.name}（{item.ip}）{item.line?.due && <b>挂起已到期</b>}
        </span>
      </Link>
    </li>
  );
}
