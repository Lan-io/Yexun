import { useEffect, useMemo, useRef, useState } from "react";
import type { CSSProperties, KeyboardEvent, ReactNode, RefObject } from "react";
import type { MatrixCell, TimelinePayload } from "../../api/types";
import { evidence } from "../../lib/evidence";
import type { LedgerGroup, LedgerRow } from "../../lib/ledger";
import { splitHost } from "../../lib/ledger";
import { axisTicks, healthNights, nightAxis, nightMarks } from "../../lib/nights";
import { codeLabel } from "../../lib/status";
import { useMore } from "../More";

const at = (i: number): CSSProperties => ({ gridColumnStart: i + 1 });

/** Marks of one row. The words are in the button's label, so the drawing is hidden from readers. */
function Trace({ axis, item, cells }: { axis: string[]; item: LedgerRow; cells: MatrixCell[] | undefined }) {
  const marks = useMemo(() => nightMarks(axis, item.kind, item.days, cells), [axis, item.kind, item.days, cells]);
  return (
    <span className="yx-trace" aria-hidden="true" data-over={(item.days ?? 0) > axis.length || undefined}>
      {marks.map((m) => (
        <i key={m.i} data-k={m.kind} style={at(m.i)} />
      ))}
    </span>
  );
}

function ageText(item: LedgerRow): string {
  switch (item.kind) {
    case "new":
      return "新";
    case "resolved":
      return "恢复";
    case "unconfirmed":
      return "不明";
    default:
      return item.days === null ? "—" : String(item.days);
  }
}

function spoken(item: LedgerRow, host: string): string {
  const age =
    item.kind === "new"
      ? "新增"
      : item.kind === "resolved"
        ? "已恢复"
        : item.kind === "unconfirmed"
          ? "这一夜没采到，无法确认是否恢复"
          : item.days !== null
            ? `连续第 ${item.days} 夜`
            : "";
  const hold = item.kind === "held" ? `，已挂起，${item.hold?.reason ?? ""}` : "";
  return `${item.row.severity ?? ""} ${codeLabel(item.row.code)}，${evidence(item.row)}，${host}，${age}${hold}`;
}

function Row({
  item,
  axis,
  cells,
  selected,
  onSelect,
}: {
  item: LedgerRow;
  axis: string[];
  cells: MatrixCell[] | undefined;
  selected: boolean;
  onSelect: (id: string) => void;
}) {
  const ref = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    if (selected) ref.current?.scrollIntoView({ block: "nearest" });
  }, [selected]);
  const { row } = item;
  const host = row.hostname ?? row.device_id;
  const { lead, tail } = splitHost(host);
  const fact = evidence(row);
  return (
    <li className="yx-row" data-kind={item.kind} data-s={(row.severity ?? "").toUpperCase()}>
      <button
        type="button"
        ref={ref}
        data-row={item.id}
        aria-label={spoken(item, host)}
        aria-current={selected || undefined}
        onClick={() => onSelect(item.id)}
      >
        <span className="yx-sev">{row.severity ?? "—"}</span>
        <span className="yx-what" title={row.problem}>
          <b>{codeLabel(row.code)}</b>
          <span>{fact}</span>
          {item.addedPorts > 0 && <em data-hot="">新增 {item.addedPorts} 口</em>}
          {item.hold?.state === "expired" && <em>挂起到期</em>}
          {item.kind === "held" && <em>{item.hold?.reason}</em>}
        </span>
        <span className="yx-host" title={host}>
          <span>{lead}</span>
          <b>{tail}</b>
        </span>
        <Trace axis={axis} item={item} cells={cells} />
        <span className="yx-age">{ageText(item)}</span>
      </button>
    </li>
  );
}

function Rows({
  rows,
  axis,
  cells,
  selected,
  onSelect,
}: {
  rows: LedgerRow[];
  axis: string[];
  cells: ReadonlyMap<string, MatrixCell[]>;
  selected: string | null;
  onSelect: (id: string) => void;
}) {
  const [n, more] = useMore(rows.length, 20, "条", rows.findIndex((r) => r.id === selected));
  return (
    <>
      <ol>
        {rows.slice(0, n).map((item) => (
          <Row key={item.key} item={item} axis={axis} cells={cells.get(item.row.device_id)} selected={selected === item.id} onSelect={onSelect} />
        ))}
      </ol>
      {more}
    </>
  );
}

/** Which night the pointer is over. Sets a CSS variable on the list, so the rows are not drawn again. */
function useNightCursor(root: RefObject<HTMLElement>, axisRef: RefObject<HTMLElement>, count: number) {
  const [night, setNight] = useState<number | null>(null);
  useEffect(() => {
    const box = root.current;
    if (!box) return;
    const show = (i: number | null) => {
      if (i === null) box.style.removeProperty("--night");
      else box.style.setProperty("--night", String(i));
      setNight(i);
    };
    const move = (e: PointerEvent) => {
      const r = axisRef.current?.getBoundingClientRect();
      if (!r || e.clientX < r.left || e.clientX >= r.right) return show(null);
      show(Math.floor(((e.clientX - r.left) / r.width) * count));
    };
    const leave = () => show(null);
    box.addEventListener("pointermove", move);
    box.addEventListener("pointerleave", leave);
    return () => {
      box.removeEventListener("pointermove", move);
      box.removeEventListener("pointerleave", leave);
    };
  }, [root, axisRef, count]);
  return night;
}

export function NightList({
  date,
  timeline,
  groups,
  filtering,
  opened,
  onToggle,
  selected,
  onSelect,
  onNight,
  rate,
  tools,
}: {
  date: string;
  timeline: TimelinePayload | null;
  groups: LedgerGroup[];
  filtering: boolean;
  opened: ReadonlySet<string>;
  onToggle: (kind: string) => void;
  selected: string | null;
  onSelect: (id: string) => void;
  onNight: (date: string) => void;
  /** Healthy devices of the day as the report wrote them, e.g. "9/22". */
  rate: string;
  /** The filter, on the same line as the dates. */
  tools: ReactNode;
}) {
  const root = useRef<HTMLDivElement>(null);
  const axisRef = useRef<HTMLDivElement>(null);
  const axis = useMemo(() => nightAxis(date), [date]);
  const nights = useMemo(() => healthNights(axis, timeline?.series ?? []), [axis, timeline]);
  const cells = useMemo(() => new Map((timeline?.matrix.devices ?? []).map((d) => [d.device_id, d.cells])), [timeline]);
  const night = useNightCursor(root, axisRef, axis.length);
  const under = night === null ? null : nights[night];
  const [well, all] = (under ? (under.healthy === null ? "没有" : `${under.healthy}/${under.inspected}`) : rate).split("/");

  // One tab stop for 30 nights: the arrows move, Enter opens the night.
  const [focus, setFocus] = useState(axis.length - 1);
  useEffect(() => setFocus(axis.length - 1), [axis]);
  const onKey = (e: KeyboardEvent<HTMLDivElement>) => {
    const step = e.key === "ArrowLeft" ? -1 : e.key === "ArrowRight" ? 1 : 0;
    if (!step) return;
    e.preventDefault();
    const next = Math.max(0, Math.min(axis.length - 1, focus + step));
    setFocus(next);
    e.currentTarget.querySelectorAll("button")[next]?.focus();
  };

  return (
    <div className="yx-nights" ref={root}>
      <div className="yx-axis">
        {tools}
        <div className="yx-axis-days" ref={axisRef} aria-hidden="true">
          {axisTicks(axis).map((t) => (
            <span key={t.i} style={at(t.i)} data-on={t.i === axis.length - 1 || undefined}>
              {t.label}
            </span>
          ))}
          {under && night !== null && night < axis.length - 1 && (
            <span className="yx-axis-now" style={at(night)}>
              {under.date.slice(5)}
            </span>
          )}
        </div>
        <span className="yx-age">第几夜</span>
      </div>
      <div className="yx-health">
        <span className="yx-health-k">
          每夜健康设备
        </span>
        <div className="yx-health-bars" role="group" aria-label="近 30 夜健康设备，左右键移动，回车切到那一夜" onKeyDown={onKey}>
          {nights.map((n, i) => (
            <button
              key={n.date}
              type="button"
              tabIndex={i === focus ? 0 : -1}
              aria-disabled={!n.selectable || undefined}
              aria-current={n.date === date ? "date" : undefined}
              aria-label={`${n.date}，${n.healthy === null ? "没有简报" : `健康 ${n.healthy}/${n.inspected} 台`}`}
              onFocus={() => setFocus(i)}
              onClick={() => n.selectable && n.date !== date && onNight(n.date)}
            >
              {n.share === null ? <i data-gap="" /> : <i style={{ height: `${Math.max(4, n.share * 100)}%` }} />}
            </button>
          ))}
        </div>
        <span className="yx-age" data-long={all && all.length > 2 ? "" : undefined}>
          {well}
          {all && <span className="yx-of">/{all}</span>}
        </span>
      </div>
      {groups.map((g) => {
        const open = !g.folded || opened.has(g.kind);
        const reasons = g.kind === "held" ? [...new Set(g.rows.map((r) => r.hold?.reason).filter(Boolean))].join("、") : "";
        const until = g.kind === "held" ? g.rows.map((r) => r.hold?.until ?? "").sort()[0] : "";
        const note = g.note ?? (g.kind === "held" ? `${reasons}，最近 ${until?.slice(5)} 复核` : "");
        const title = (
          <>
            {g.title} <b>{g.rows.length}</b>
            {note && <small>{note}</small>}
          </>
        );
        return (
          <section key={g.kind} className="yx-group" data-kind={g.kind}>
            <h2>
              {g.folded ? (
                <button type="button" aria-expanded={open} onClick={() => onToggle(g.kind)}>
                  {title}
                  <svg viewBox="0 0 10 6" width="9" height="6" aria-hidden="true">
                    <path d="M1 1l4 4 4-4" fill="none" stroke="currentColor" strokeWidth="1.5" />
                  </svg>
                </button>
              ) : (
                title
              )}
            </h2>
            {open && (
              <Rows rows={g.rows} axis={axis} cells={cells} selected={selected} onSelect={onSelect} />
            )}
          </section>
        );
      })}
      {filtering && groups.length === 0 && <p className="yx-none">没有符合条件的条目。</p>}
      {groups.some((g) => !g.folded || opened.has(g.kind)) && (
        <p className="yx-legend">
          <span>
            <i data-k="now" /> 当夜
          </span>
          <span>
            <i data-k="run" /> 之前连续的每一夜
          </span>
          <span>
            <i data-k="other" /> 那夜这台设备也有问题，不一定是同一条
          </span>
          <span>
            <i data-k="gap" /> 那夜没采到
          </span>
        </p>
      )}
    </div>
  );
}
