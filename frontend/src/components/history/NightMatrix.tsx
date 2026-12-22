import { useState } from "react";
import type { CSSProperties, MouseEvent } from "react";
import { Link } from "react-router";
import type { TimelinePoint } from "../../api/types";
import type { HistoryRow } from "../../lib/history";
import { splitHost } from "../../lib/ledger";
import { useMore } from "../More";

const SEVS = ["P0", "P1", "P2", "P3"] as const;

/** Every device over every night. A click anywhere picks the night under the pointer. */
export function NightMatrix({
  axis,
  points,
  rows,
  held,
  current,
  onNight,
  to,
}: {
  axis: string[];
  points: (TimelinePoint | undefined)[];
  rows: HistoryRow[];
  held: ReadonlySet<string>;
  current: string;
  onNight: (date: string) => void;
  to: (id: string) => string;
}) {
  const [hover, setHover] = useState<number | null>(null);
  const n = axis.length;
  const [show, more] = useMore(rows.length, 40, "台");
  const under = (e: MouseEvent<HTMLElement>) => {
    const r = e.currentTarget.getBoundingClientRect();
    return Math.max(0, Math.min(n - 1, Math.floor(((e.clientX - r.left) / r.width) * n)));
  };
  const on = {
    onMouseMove: (e: MouseEvent<HTMLElement>) => setHover(under(e)),
    onMouseLeave: () => setHover(null),
    onClick: (e: MouseEvent<HTMLElement>) => {
      const i = under(e);
      if (points[i]?.data_present || points[i]?.reports_present) onNight(axis[i]);
    },
  };
  const most = Math.max(1, ...points.map((p) => SEVS.reduce((a, s) => a + (p?.severity?.[s] ?? 0), 0)));
  const vars = { "--n": n, "--at": axis.indexOf(current) / (n - 1), "--over": hover === null ? -9 : hover / (n - 1) } as CSSProperties;
  return (
    <div className="yx-matrix" style={vars}>
      <div className="yx-mrow yx-mtotal">
        <span>
          每夜风险条数
          {points.some((p) => p?.has_analysis) && <small>最多 {most} 条</small>}
        </span>
        <div className="yx-mcells" {...on} aria-hidden="true">
          {points.map((p, i) => (
            <span key={axis[i]} style={{ gridColumnStart: i + 1 }}>
              {p?.has_analysis ? SEVS.map((s) => <i key={s} data-k={s} style={{ height: `${((p.severity?.[s] ?? 0) / most) * 100}%` }} />) : <i data-k="gap" />}
            </span>
          ))}
        </div>
        <span className="yx-n">{hover === null ? "" : axis[hover].slice(5)}</span>
      </div>
      <ul>
        {rows.slice(0, show).map((r) => {
          const { lead, tail } = splitHost(r.host);
          return (
            <li key={r.id} className="yx-mrow" data-held={held.has(r.id) || undefined} title={held.has(r.id) ? "问题都已挂起" : undefined}>
              <Link className="yx-host" to={to(r.id)}>
                <span>{lead}</span>
                <b>{tail}</b>
              </Link>
              <div className="yx-mcells" {...on} aria-hidden="true">
                {r.marks.map((m) => (
                  <i key={m.i} data-k={m.k} data-now={axis[m.i] === current || undefined} style={{ gridColumnStart: m.i + 1 }} />
                ))}
              </div>
              <span className="yx-n" data-zero={!r.bad || undefined}>
                {r.bad} 夜
              </span>
            </li>
          );
        })}
      </ul>
      {more}
    </div>
  );
}
